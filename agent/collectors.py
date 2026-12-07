"""Linux /proc and filesystem metric collectors for InfraWatch."""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
import os
from pathlib import Path
import re
import time
from typing import Any

from agent import __version__
from agent.config import AgentConfig
from agent.prometheus_format import MetricsRegistry


LOGGER = logging.getLogger("infrawatch.collectors")

SECTOR_SIZE_BYTES = 512
DISK_DEVICE_PATTERN = re.compile(r"^(sd[a-z]+\d*|hd[a-z]+\d*|vd[a-z]+\d*|xvd[a-z]+\d*|nvme\d+n\d+(p\d+)?|mmcblk\d+(p\d+)?|dm-\d+|md\d+)$")
PROCESS_STATE_MAP = {
    "R": "running",
    "S": "sleeping",
    "I": "idle",
    "D": "disk_sleep",
    "Z": "zombie",
    "T": "stopped",
    "t": "stopped",
}


def _get_clk_tck() -> int:
    try:
        return int(os.sysconf("SC_CLK_TCK"))
    except (AttributeError, ValueError, OSError):
        return 100


def _get_page_size() -> int:
    try:
        return int(os.sysconf("SC_PAGESIZE"))
    except (AttributeError, ValueError, OSError):
        return 4096


def _unescape_mount_path(raw_path: str) -> str:
    """Decode octal escape sequences used in /proc/mounts (e.g. \\040)."""
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), raw_path)


def _resolve_namespaced_proc_file(proc_path: Path, relative_path: str) -> Path:
    """Prefer /host/proc/1/<rel> when reading host procfs from inside a container."""
    if str(proc_path) != "/proc":
        pid1_candidate = proc_path / "1" / relative_path
        if pid1_candidate.exists():
            return pid1_candidate
    return proc_path / relative_path


@dataclass
class CollectorStats:
    """Tracks availability and cumulative errors per collector."""

    name: str
    available: bool = True
    error_count: int = 0
    last_error: str = ""


@dataclass
class CollectionSnapshot:
    """Immutable snapshot produced by a collection cycle."""

    metrics_text: str
    summary: dict[str, Any]
    collected_at: float
    duration_seconds: float
    collector_stats: dict[str, CollectorStats] = field(default_factory=dict)


class InfraWatchCollectorManager:
    """Coordinates all Linux system metric collectors with fault isolation."""

    def __init__(self, config: AgentConfig) -> None:
        self.config = config
        self.proc_path = Path(config.proc_path)
        self.sys_path = Path(config.sys_path)
        self.root_path = Path(config.root_path)
        self.clk_tck = _get_clk_tck()
        self.page_size = _get_page_size()

        self._prev_cpu: dict[str, tuple[int, ...]] = {}
        self._prev_disk: dict[str, tuple[float, int, int]] = {}
        self._prev_net: dict[str, tuple[float, int, int]] = {}
        self._alerts_received_total = 0

        self._collector_names = (
            "cpu",
            "memory",
            "disk_usage",
            "disk_io",
            "network",
            "uptime",
            "processes",
            "load_average",
        )
        self._stats: dict[str, CollectorStats] = {
            name: CollectorStats(name=name) for name in self._collector_names
        }

    def increment_alerts_received(self, count: int = 1) -> None:
        """Track total Alertmanager webhook notifications received."""
        self._alerts_received_total += max(0, count)

    def _record_error(self, collector_name: str, exc: Exception, available: bool = False) -> None:
        stats = self._stats[collector_name]
        stats.error_count += 1
        stats.available = available
        stats.last_error = f"{type(exc).__name__}: {exc}"
        LOGGER.warning("Collector '%s' error: %s", collector_name, stats.last_error)

    def _mark_available(self, collector_name: str) -> None:
        stats = self._stats[collector_name]
        stats.available = True
        stats.last_error = ""

    def collect(self) -> CollectionSnapshot:
        """Run all collectors, returning a Prometheus text snapshot and summary."""
        start = time.monotonic()
        now = time.time()
        registry = MetricsRegistry()
        summary: dict[str, Any] = {
            "host": self.config.hostname,
            "collected_at": now,
            "collectors": {},
        }

        cpu_cores = self._collect_cpu(registry, summary)
        self._collect_memory(registry, summary)
        self._collect_disk_usage(registry, summary)
        self._collect_disk_io(registry, summary, now)
        self._collect_network(registry, summary, now)
        self._collect_uptime(registry, summary)
        self._collect_processes(registry, summary)
        self._collect_load_average(registry, summary, cpu_cores)

        duration = max(0.0, time.monotonic() - start)
        self._add_agent_metrics(registry, now, duration)

        for name, stats in self._stats.items():
            summary["collectors"][name] = {
                "available": stats.available,
                "error_count": stats.error_count,
                "last_error": stats.last_error,
            }

        return CollectionSnapshot(
            metrics_text=registry.render(),
            summary=summary,
            collected_at=now,
            duration_seconds=duration,
            collector_stats={
                k: CollectorStats(v.name, v.available, v.error_count, v.last_error)
                for k, v in self._stats.items()
            },
        )

    def _add_agent_metrics(self, registry: MetricsRegistry, now: float, duration: float) -> None:
        host_label = {"host": self.config.hostname}
        registry.add_sample("infrawatch_agent_up", "gauge", "Whether the InfraWatch agent is up (1 = up).", 1, host_label)
        registry.add_sample(
            "infrawatch_agent_info",
            "gauge",
            "Static metadata about the InfraWatch monitoring agent.",
            1,
            {"host": self.config.hostname, "version": __version__},
        )
        registry.add_sample(
            "infrawatch_collection_duration_seconds",
            "gauge",
            "Duration of the latest metric collection cycle in seconds.",
            round(duration, 6),
            host_label,
        )
        registry.add_sample(
            "infrawatch_collection_timestamp_seconds",
            "gauge",
            "Unix timestamp of the latest completed metric collection cycle.",
            round(now, 3),
            host_label,
        )
        registry.add_sample(
            "infrawatch_alerts_received_total",
            "counter",
            "Total alerts received on the Alertmanager webhook endpoint.",
            self._alerts_received_total,
            host_label,
        )
        for name, stats in self._stats.items():
            registry.add_sample(
                "infrawatch_collector_available",
                "gauge",
                "Whether a subsystem metric collector succeeded on the latest cycle (1 = available, 0 = unavailable).",
                1 if stats.available else 0,
                {"host": self.config.hostname, "collector": name},
            )
            registry.add_sample(
                "infrawatch_collection_errors_total",
                "counter",
                "Cumulative collection errors per collector.",
                stats.error_count,
                {"host": self.config.hostname, "collector": name},
            )

    def _collect_cpu(self, registry: MetricsRegistry, summary: dict[str, Any]) -> int:
        stat_file = self.proc_path / "stat"
        cores = 0
        try:
            content = stat_file.read_text(encoding="utf-8")
        except (PermissionError, FileNotFoundError, OSError) as exc:
            self._record_error("cpu", exc, available=False)
            return max(1, os.cpu_count() or 1)

        modes = ("user", "nice", "system", "idle", "iowait", "irq", "softirq", "steal")
        parsed_any = False
        for line in content.splitlines():
            parts = line.split()
            if not parts:
                continue
            label = parts[0]
            if label == "cpu" or (label.startswith("cpu") and label[3:].isdigit()):
                if len(parts) < 5:
                    continue
                parsed_any = True
                raw_vals = [int(x) for x in parts[1 : 1 + len(modes)]]
                while len(raw_vals) < len(modes):
                    raw_vals.append(0)
                vals = tuple(raw_vals)

                if label == "cpu":
                    prev = self._prev_cpu.get(label)
                    self._prev_cpu[label] = vals
                    deltas = tuple(max(0, c - p) for c, p in zip(vals, prev)) if prev else vals
                    total_delta = sum(deltas)
                    if total_delta > 0:
                        idle_delta = deltas[3] + deltas[4]  # idle + iowait
                        busy_pct = ((total_delta - idle_delta) / total_delta) * 100.0
                        user_pct = ((deltas[0] + deltas[1]) / total_delta) * 100.0
                        system_pct = ((deltas[2] + deltas[5] + deltas[6]) / total_delta) * 100.0
                        iowait_pct = (deltas[4] / total_delta) * 100.0
                        idle_pct = (deltas[3] / total_delta) * 100.0
                    else:
                        busy_pct = user_pct = system_pct = iowait_pct = 0.0
                        idle_pct = 100.0

                    for mode_name, pct in (
                        ("total", busy_pct),
                        ("user", user_pct),
                        ("system", system_pct),
                        ("iowait", iowait_pct),
                        ("idle", idle_pct),
                    ):
                        registry.add_sample(
                            "infrawatch_cpu_utilization_percent",
                            "gauge",
                            "Aggregate CPU utilization percentage over the collection interval by mode.",
                            round(pct, 2),
                            {"host": self.config.hostname, "mode": mode_name},
                        )
                    summary["cpu_utilization_percent"] = round(busy_pct, 2)
                else:
                    cores += 1
                    for mode_name, ticks in zip(modes, vals):
                        registry.add_sample(
                            "infrawatch_cpu_seconds_total",
                            "counter",
                            "Cumulative CPU time spent per core and execution mode in seconds.",
                            round(ticks / self.clk_tck, 3),
                            {"host": self.config.hostname, "cpu": label, "mode": mode_name},
                        )

        if not parsed_any:
            self._record_error("cpu", ValueError("No CPU lines found in /proc/stat"), available=False)
            return max(1, os.cpu_count() or 1)

        if cores == 0:
            cores = max(1, os.cpu_count() or 1)
        registry.add_sample(
            "infrawatch_cpu_cores",
            "gauge",
            "Number of logical CPU cores detected on the host.",
            cores,
            {"host": self.config.hostname},
        )
        summary["cpu_cores"] = cores
        self._mark_available("cpu")
        return cores

    def _collect_memory(self, registry: MetricsRegistry, summary: dict[str, Any]) -> None:
        meminfo_file = self.proc_path / "meminfo"
        try:
            content = meminfo_file.read_text(encoding="utf-8")
        except (PermissionError, FileNotFoundError, OSError) as exc:
            self._record_error("memory", exc, available=False)
            return

        values_bytes: dict[str, int] = {}
        for line in content.splitlines():
            if ":" not in line:
                continue
            key, rest = line.split(":", 1)
            tokens = rest.strip().split()
            if not tokens:
                continue
            try:
                num = int(tokens[0])
            except ValueError:
                continue
            unit = tokens[1].lower() if len(tokens) > 1 else "kb"
            multiplier = 1024 if unit == "kb" else 1
            values_bytes[key.strip()] = num * multiplier

        mem_total = values_bytes.get("MemTotal")
        if not mem_total or mem_total <= 0:
            self._record_error("memory", ValueError("MemTotal missing or zero in /proc/meminfo"), available=False)
            return

        mem_free = values_bytes.get("MemFree", 0)
        buffers = values_bytes.get("Buffers", 0)
        cached = values_bytes.get("Cached", 0)
        sreclaimable = values_bytes.get("SReclaimable", 0)
        mem_available = values_bytes.get("MemAvailable", mem_free + buffers + cached + sreclaimable)
        mem_used = max(0, mem_total - mem_available)
        mem_pct = (mem_used / mem_total) * 100.0

        swap_total = values_bytes.get("SwapTotal", 0)
        swap_free = values_bytes.get("SwapFree", 0)
        swap_used = max(0, swap_total - swap_free)
        swap_pct = (swap_used / swap_total) * 100.0 if swap_total > 0 else 0.0

        for mem_type, byte_val in (
            ("total", mem_total),
            ("available", mem_available),
            ("free", mem_free),
            ("used", mem_used),
            ("buffers", buffers),
            ("cached", cached),
            ("sreclaimable", sreclaimable),
            ("swap_total", swap_total),
            ("swap_free", swap_free),
            ("swap_used", swap_used),
        ):
            registry.add_sample(
                "infrawatch_memory_bytes",
                "gauge",
                "System memory and swap breakdown in bytes.",
                byte_val,
                {"host": self.config.hostname, "type": mem_type},
            )

        registry.add_sample(
            "infrawatch_memory_utilization_percent",
            "gauge",
            "Percentage of physical RAM currently in use ((MemTotal - MemAvailable) / MemTotal * 100).",
            round(mem_pct, 2),
            {"host": self.config.hostname},
        )
        registry.add_sample(
            "infrawatch_swap_utilization_percent",
            "gauge",
            "Percentage of swap space currently in use.",
            round(swap_pct, 2),
            {"host": self.config.hostname},
        )
        summary["memory_utilization_percent"] = round(mem_pct, 2)
        summary["memory_total_bytes"] = mem_total
        summary["memory_used_bytes"] = mem_used
        self._mark_available("memory")

    def _translate_mountpoint(self, mountpoint: str) -> Path:
        if str(self.root_path) == "/":
            return Path(mountpoint)
        rel = mountpoint.lstrip("/")
        return self.root_path / rel if rel else self.root_path

    def _collect_disk_usage(self, registry: MetricsRegistry, summary: dict[str, Any]) -> None:
        mounts_file = _resolve_namespaced_proc_file(self.proc_path, "mounts")
        try:
            content = mounts_file.read_text(encoding="utf-8")
        except (PermissionError, FileNotFoundError, OSError) as exc:
            self._record_error("disk_usage", exc, available=False)
            return

        seen_mounts: set[str] = set()
        seen_devices: set[str] = set()
        disks_summary: list[dict[str, Any]] = []
        collected_count = 0
        had_mount_error = False

        for line in content.splitlines():
            parts = line.split()
            if len(parts) < 3:
                continue
            device, raw_mountpoint, fstype = parts[0], parts[1], parts[2]
            if fstype in self.config.excluded_fs_types:
                continue
            if not device.startswith("/") and ":" not in device:
                continue
            mountpoint = _unescape_mount_path(raw_mountpoint)
            if mountpoint in seen_mounts:
                continue
            # Avoid duplicate bind mounts of the same block device unless it's root.
            if device.startswith("/dev/") and device in seen_devices and mountpoint != "/":
                continue

            seen_mounts.add(mountpoint)
            seen_devices.add(device)
            stat_target = self._translate_mountpoint(mountpoint)

            try:
                vfs = os.statvfs(stat_target)
            except (PermissionError, FileNotFoundError, OSError) as exc:
                had_mount_error = True
                self._record_error("disk_usage", OSError(f"{stat_target}: {exc}"), available=True)
                continue

            total_bytes = vfs.f_blocks * vfs.f_frsize
            if total_bytes <= 0:
                continue
            free_bytes = vfs.f_bfree * vfs.f_frsize
            avail_bytes = vfs.f_bavail * vfs.f_frsize
            used_bytes = max(0, total_bytes - free_bytes)
            non_root_total = used_bytes + avail_bytes
            util_pct = (used_bytes / non_root_total) * 100.0 if non_root_total > 0 else 0.0

            inodes_total = vfs.f_files
            inodes_free = vfs.f_ffree
            inodes_used = max(0, inodes_total - inodes_free)
            inodes_pct = (inodes_used / inodes_total) * 100.0 if inodes_total > 0 else 0.0

            labels = {
                "host": self.config.hostname,
                "device": device,
                "mountpoint": mountpoint,
                "fstype": fstype,
            }
            for stat_type, val in (
                ("total", total_bytes),
                ("free", free_bytes),
                ("available", avail_bytes),
                ("used", used_bytes),
            ):
                registry.add_sample(
                    "infrawatch_disk_bytes",
                    "gauge",
                    "Filesystem space in bytes by mountpoint.",
                    val,
                    {**labels, "type": stat_type},
                )
            registry.add_sample(
                "infrawatch_disk_utilization_percent",
                "gauge",
                "Filesystem disk space utilization percentage (used / (used + available) * 100).",
                round(util_pct, 2),
                labels,
            )
            registry.add_sample(
                "infrawatch_disk_inodes_total",
                "gauge",
                "Total filesystem inodes.",
                inodes_total,
                labels,
            )
            registry.add_sample(
                "infrawatch_disk_inodes_free",
                "gauge",
                "Free filesystem inodes.",
                inodes_free,
                labels,
            )
            registry.add_sample(
                "infrawatch_disk_inodes_utilization_percent",
                "gauge",
                "Filesystem inode utilization percentage.",
                round(inodes_pct, 2),
                labels,
            )

            collected_count += 1
            disks_summary.append(
                {
                    "mountpoint": mountpoint,
                    "device": device,
                    "fstype": fstype,
                    "utilization_percent": round(util_pct, 2),
                    "total_bytes": total_bytes,
                    "available_bytes": avail_bytes,
                }
            )

        summary["disks"] = disks_summary
        if collected_count > 0:
            self._mark_available("disk_usage")
        elif not had_mount_error:
            self._record_error("disk_usage", ValueError("No monitored filesystems found"), available=False)

    def _collect_disk_io(self, registry: MetricsRegistry, summary: dict[str, Any], now: float) -> None:
        diskstats_file = self.proc_path / "diskstats"
        try:
            content = diskstats_file.read_text(encoding="utf-8")
        except (PermissionError, FileNotFoundError, OSError) as exc:
            self._record_error("disk_io", exc, available=False)
            return

        total_read_bps = 0.0
        total_write_bps = 0.0
        device_count = 0

        for line in content.splitlines():
            parts = line.split()
            if len(parts) < 14:
                continue
            dev_name = parts[2]
            if not DISK_DEVICE_PATTERN.match(dev_name):
                continue

            try:
                reads_completed = int(parts[3])
                sectors_read = int(parts[5])
                writes_completed = int(parts[7])
                sectors_written = int(parts[9])
                io_ticks_ms = int(parts[12])
            except ValueError:
                continue

            read_bytes = sectors_read * SECTOR_SIZE_BYTES
            write_bytes = sectors_written * SECTOR_SIZE_BYTES
            io_time_seconds = io_ticks_ms / 1000.0
            labels = {"host": self.config.hostname, "device": dev_name}

            registry.add_sample(
                "infrawatch_disk_io_reads_completed_total",
                "counter",
                "Total completed disk read operations.",
                reads_completed,
                labels,
            )
            registry.add_sample(
                "infrawatch_disk_io_writes_completed_total",
                "counter",
                "Total completed disk write operations.",
                writes_completed,
                labels,
            )
            registry.add_sample(
                "infrawatch_disk_io_read_bytes_total",
                "counter",
                "Total bytes read from block device.",
                read_bytes,
                labels,
            )
            registry.add_sample(
                "infrawatch_disk_io_write_bytes_total",
                "counter",
                "Total bytes written to block device.",
                write_bytes,
                labels,
            )
            registry.add_sample(
                "infrawatch_disk_io_time_seconds_total",
                "counter",
                "Cumulative seconds spent doing I/O on the block device.",
                round(io_time_seconds, 3),
                labels,
            )

            prev = self._prev_disk.get(dev_name)
            self._prev_disk[dev_name] = (now, read_bytes, write_bytes)
            read_bps = 0.0
            write_bps = 0.0
            if prev is not None and now > prev[0]:
                dt = now - prev[0]
                read_bps = max(0, read_bytes - prev[1]) / dt
                write_bps = max(0, write_bytes - prev[2]) / dt

            registry.add_sample(
                "infrawatch_disk_io_read_bytes_per_second",
                "gauge",
                "Disk read throughput in bytes/second over the latest collection interval.",
                round(read_bps, 2),
                labels,
            )
            registry.add_sample(
                "infrawatch_disk_io_write_bytes_per_second",
                "gauge",
                "Disk write throughput in bytes/second over the latest collection interval.",
                round(write_bps, 2),
                labels,
            )

            # Avoid double counting partitions + parent whole-disk in aggregate summary
            if not re.search(r"(\d+|p\d+)$", dev_name) or dev_name.startswith(("dm-", "md")):
                total_read_bps += read_bps
                total_write_bps += write_bps
            device_count += 1

        summary["disk_io_devices"] = device_count
        summary["disk_io_read_bytes_per_second"] = round(total_read_bps, 2)
        summary["disk_io_write_bytes_per_second"] = round(total_write_bps, 2)
        self._mark_available("disk_io")

    def _collect_network(self, registry: MetricsRegistry, summary: dict[str, Any], now: float) -> None:
        net_file = _resolve_namespaced_proc_file(self.proc_path, "net/dev")
        try:
            content = net_file.read_text(encoding="utf-8")
        except (PermissionError, FileNotFoundError, OSError) as exc:
            self._record_error("network", exc, available=False)
            return

        total_rx_bps = 0.0
        total_tx_bps = 0.0
        interfaces = 0

        for line in content.splitlines()[2:]:
            if ":" not in line:
                continue
            iface, rest = line.split(":", 1)
            iface = iface.strip()
            fields = rest.split()
            if len(fields) < 16:
                continue
            try:
                rx_bytes = int(fields[0])
                rx_packets = int(fields[1])
                rx_errs = int(fields[2])
                rx_drop = int(fields[3])
                tx_bytes = int(fields[8])
                tx_packets = int(fields[9])
                tx_errs = int(fields[10])
                tx_drop = int(fields[11])
            except ValueError:
                continue

            labels = {"host": self.config.hostname, "interface": iface}
            registry.add_sample(
                "infrawatch_network_receive_bytes_total",
                "counter",
                "Total bytes received per network interface.",
                rx_bytes,
                labels,
            )
            registry.add_sample(
                "infrawatch_network_transmit_bytes_total",
                "counter",
                "Total bytes transmitted per network interface.",
                tx_bytes,
                labels,
            )
            registry.add_sample(
                "infrawatch_network_receive_packets_total",
                "counter",
                "Total packets received per network interface.",
                rx_packets,
                labels,
            )
            registry.add_sample(
                "infrawatch_network_transmit_packets_total",
                "counter",
                "Total packets transmitted per network interface.",
                tx_packets,
                labels,
            )
            registry.add_sample(
                "infrawatch_network_receive_errors_total",
                "counter",
                "Total receive errors detected per network interface.",
                rx_errs,
                labels,
            )
            registry.add_sample(
                "infrawatch_network_transmit_errors_total",
                "counter",
                "Total transmit errors detected per network interface.",
                tx_errs,
                labels,
            )
            registry.add_sample(
                "infrawatch_network_receive_drops_total",
                "counter",
                "Total received packets dropped per network interface.",
                rx_drop,
                labels,
            )
            registry.add_sample(
                "infrawatch_network_transmit_drops_total",
                "counter",
                "Total transmitted packets dropped per network interface.",
                tx_drop,
                labels,
            )

            prev = self._prev_net.get(iface)
            self._prev_net[iface] = (now, rx_bytes, tx_bytes)
            rx_bps = 0.0
            tx_bps = 0.0
            if prev is not None and now > prev[0]:
                dt = now - prev[0]
                rx_bps = max(0, rx_bytes - prev[1]) / dt
                tx_bps = max(0, tx_bytes - prev[2]) / dt

            registry.add_sample(
                "infrawatch_network_receive_bytes_per_second",
                "gauge",
                "Network receive throughput in bytes/second over the latest interval.",
                round(rx_bps, 2),
                labels,
            )
            registry.add_sample(
                "infrawatch_network_transmit_bytes_per_second",
                "gauge",
                "Network transmit throughput in bytes/second over the latest interval.",
                round(tx_bps, 2),
                labels,
            )

            if iface != "lo":
                total_rx_bps += rx_bps
                total_tx_bps += tx_bps
            interfaces += 1

        summary["network_interfaces"] = interfaces
        summary["network_receive_bytes_per_second"] = round(total_rx_bps, 2)
        summary["network_transmit_bytes_per_second"] = round(total_tx_bps, 2)
        self._mark_available("network")

    def _collect_uptime(self, registry: MetricsRegistry, summary: dict[str, Any]) -> None:
        uptime_file = self.proc_path / "uptime"
        try:
            parts = uptime_file.read_text(encoding="utf-8").split()
            uptime_seconds = float(parts[0])
            idle_seconds = float(parts[1]) if len(parts) > 1 else 0.0
        except (PermissionError, FileNotFoundError, OSError, ValueError, IndexError) as exc:
            self._record_error("uptime", exc, available=False)
            return

        labels = {"host": self.config.hostname}
        registry.add_sample(
            "infrawatch_system_uptime_seconds",
            "gauge",
            "Total seconds since system boot.",
            round(uptime_seconds, 2),
            labels,
        )
        registry.add_sample(
            "infrawatch_system_idle_seconds_total",
            "counter",
            "Cumulative CPU idle time summed across all cores since boot.",
            round(idle_seconds, 2),
            labels,
        )

        # Optional boot time from /proc/stat
        stat_file = self.proc_path / "stat"
        try:
            for line in stat_file.read_text(encoding="utf-8").splitlines():
                if line.startswith("btime "):
                    btime = int(line.split()[1])
                    registry.add_sample(
                        "infrawatch_system_boot_timestamp_seconds",
                        "gauge",
                        "Unix timestamp when the system booted.",
                        btime,
                        labels,
                    )
                    break
        except (OSError, ValueError, IndexError):
            pass

        summary["uptime_seconds"] = round(uptime_seconds, 2)
        self._mark_available("uptime")

    def _collect_processes(self, registry: MetricsRegistry, summary: dict[str, Any]) -> None:
        if not self.proc_path.exists():
            self._record_error("processes", FileNotFoundError(str(self.proc_path)), available=False)
            return

        state_counts: dict[str, int] = {
            "running": 0,
            "sleeping": 0,
            "idle": 0,
            "disk_sleep": 0,
            "zombie": 0,
            "stopped": 0,
            "other": 0,
        }
        total_processes = 0
        total_threads = 0
        top_list: list[tuple[int, float, str, str]] = []
        permission_denied_count = 0

        try:
            entries = list(os.scandir(self.proc_path))
        except (PermissionError, OSError) as exc:
            self._record_error("processes", exc, available=False)
            return

        for entry in entries:
            if not entry.name.isdigit():
                continue
            stat_path = Path(entry.path) / "stat"
            try:
                raw = stat_path.read_text(encoding="utf-8")
            except FileNotFoundError:
                # Process exited between scandir and open; normal on Linux.
                continue
            except PermissionError:
                permission_denied_count += 1
                continue
            except OSError:
                continue

            lp = raw.find("(")
            rp = raw.rfind(")")
            if lp == -1 or rp == -1 or rp <= lp:
                continue
            comm = raw[lp + 1 : rp]
            rest = raw[rp + 2 :].split()
            if len(rest) < 22:
                continue

            state_char = rest[0]
            mapped_state = PROCESS_STATE_MAP.get(state_char, "other")
            state_counts[mapped_state] += 1
            total_processes += 1

            try:
                utime = int(rest[11])
                stime = int(rest[12])
                num_threads = int(rest[17])
                rss_pages = int(rest[21])
            except ValueError:
                continue

            total_threads += max(0, num_threads)
            rss_bytes = max(0, rss_pages) * self.page_size
            cpu_seconds = max(0, utime + stime) / self.clk_tck
            top_list.append((rss_bytes, cpu_seconds, entry.name, comm))

        if total_processes == 0 and permission_denied_count > 0:
            self._record_error(
                "processes",
                PermissionError(f"Permission denied reading {permission_denied_count} /proc/<pid>/stat files"),
                available=False,
            )
            return

        labels = {"host": self.config.hostname}
        registry.add_sample(
            "infrawatch_processes_total",
            "gauge",
            "Total number of running/visible processes.",
            total_processes,
            labels,
        )
        registry.add_sample(
            "infrawatch_threads_total",
            "gauge",
            "Total number of threads across all visible processes.",
            total_threads,
            labels,
        )
        for state_name, count in state_counts.items():
            registry.add_sample(
                "infrawatch_processes_by_state",
                "gauge",
                "Number of processes grouped by Linux kernel task state.",
                count,
                {"host": self.config.hostname, "state": state_name},
            )

        # Kernel-reported running & blocked counts from /proc/stat
        try:
            for line in (self.proc_path / "stat").read_text(encoding="utf-8").splitlines():
                if line.startswith("procs_running "):
                    registry.add_sample(
                        "infrawatch_processes_running_kernel",
                        "gauge",
                        "Number of runnable processes reported by kernel /proc/stat.",
                        int(line.split()[1]),
                        labels,
                    )
                elif line.startswith("procs_blocked "):
                    registry.add_sample(
                        "infrawatch_processes_blocked_kernel",
                        "gauge",
                        "Number of processes blocked waiting for I/O reported by kernel /proc/stat.",
                        int(line.split()[1]),
                        labels,
                    )
        except (OSError, ValueError, IndexError):
            pass

        top_list.sort(key=lambda item: item[0], reverse=True)
        top_n = top_list[: self.config.top_processes]
        top_summary = []
        for rss_bytes, cpu_seconds, pid, comm in top_n:
            proc_labels = {"host": self.config.hostname, "pid": pid, "name": comm}
            registry.add_sample(
                "infrawatch_process_memory_rss_bytes",
                "gauge",
                "Resident set size (RSS) in bytes for top memory-consuming processes.",
                rss_bytes,
                proc_labels,
            )
            registry.add_sample(
                "infrawatch_process_cpu_seconds_total",
                "gauge",
                "Cumulative CPU time (user + system) in seconds for top memory-consuming processes.",
                round(cpu_seconds, 2),
                proc_labels,
            )
            top_summary.append(
                {
                    "pid": pid,
                    "name": comm,
                    "rss_bytes": rss_bytes,
                    "cpu_seconds": round(cpu_seconds, 2),
                }
            )

        summary["processes_total"] = total_processes
        summary["threads_total"] = total_threads
        summary["processes_by_state"] = state_counts
        summary["top_processes"] = top_summary
        self._mark_available("processes")

    def _collect_load_average(self, registry: MetricsRegistry, summary: dict[str, Any], cpu_cores: int) -> None:
        loadavg_file = self.proc_path / "loadavg"
        try:
            parts = loadavg_file.read_text(encoding="utf-8").split()
            load1, load5, load15 = float(parts[0]), float(parts[1]), float(parts[2])
        except (PermissionError, FileNotFoundError, OSError, ValueError, IndexError) as exc:
            self._record_error("load_average", exc, available=False)
            return

        effective_cores = max(1, cpu_cores)
        for period, val in (("1m", load1), ("5m", load5), ("15m", load15)):
            registry.add_sample(
                "infrawatch_load_average",
                "gauge",
                "System load average over 1m, 5m, and 15m windows.",
                round(val, 2),
                {"host": self.config.hostname, "period": period},
            )
            registry.add_sample(
                "infrawatch_load_per_core",
                "gauge",
                "System load average normalized by logical CPU core count.",
                round(val / effective_cores, 4),
                {"host": self.config.hostname, "period": period},
            )

        summary["load_average"] = {"1m": round(load1, 2), "5m": round(load5, 2), "15m": round(load15, 2)}
        self._mark_available("load_average")
