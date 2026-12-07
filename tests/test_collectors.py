"""Unit tests for InfraWatch Linux metric collectors, config, and Prometheus formatter."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from agent.collectors import InfraWatchCollectorManager
from agent.config import AgentConfig, load_config
from agent.prometheus_format import MetricsRegistry, escape_label_value


def _write_fake_proc(proc_dir: Path, cpu_user: int = 1000, cpu_idle: int = 9000) -> None:
    proc_dir.mkdir(parents=True, exist_ok=True)
    (proc_dir / "stat").write_text(
        f"cpu  {cpu_user} 0 500 {cpu_idle} 100 0 0 0 0 0\n"
        f"cpu0 {cpu_user // 2} 0 250 {cpu_idle // 2} 50 0 0 0 0 0\n"
        f"cpu1 {cpu_user // 2} 0 250 {cpu_idle // 2} 50 0 0 0 0 0\n"
        "btime 1700000000\n"
        "procs_running 3\n"
        "procs_blocked 1\n",
        encoding="utf-8",
    )
    (proc_dir / "meminfo").write_text(
        "MemTotal:        8000000 kB\n"
        "MemFree:         2000000 kB\n"
        "MemAvailable:    4000000 kB\n"
        "Buffers:          500000 kB\n"
        "Cached:          1500000 kB\n"
        "SReclaimable:     200000 kB\n"
        "SwapTotal:       2000000 kB\n"
        "SwapFree:        1500000 kB\n",
        encoding="utf-8",
    )
    (proc_dir / "mounts").write_text(
        "/dev/sda1 / ext4 rw,relatime 0 0\n"
        "tmpfs /tmp tmpfs rw,nosuid 0 0\n",
        encoding="utf-8",
    )
    (proc_dir / "diskstats").write_text(
        "   8       0 sda 100 0 2000 50 200 0 4000 100 0 120 150\n"
        "   7       0 loop0 10 0 20 1 0 0 0 0 0 1 1\n",
        encoding="utf-8",
    )
    (proc_dir / "net").mkdir(exist_ok=True)
    (proc_dir / "net" / "dev").write_text(
        "Inter-|   Receive                                                |  Transmit\n"
        " face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets errs drop fifo colls carrier compressed\n"
        "    lo: 1000 10 0 0 0 0 0 0 1000 10 0 0 0 0 0 0\n"
        "  eth0: 500000 500 1 2 0 0 0 0 250000 250 3 4 0 0 0 0\n",
        encoding="utf-8",
    )
    (proc_dir / "uptime").write_text("12345.67 45678.90\n", encoding="utf-8")
    (proc_dir / "loadavg").write_text("1.25 0.90 0.75 2/150 999\n", encoding="utf-8")

    # Processes: normal name + name containing spaces & nested parens
    for pid, name, state, utime, stime, threads, rss in (
        ("1", "systemd", "S", 100, 50, 1, 2048),
        ("42", "Web (Content) Helper", "R", 400, 100, 4, 8192),
        ("77", "defunct_worker", "Z", 5, 5, 1, 0),
    ):
        pdir = proc_dir / pid
        pdir.mkdir(exist_ok=True)
        fields = [
            state,
            "1",
            pid,
            pid,
            "0",
            "-1",
            "0",
            "0",
            "0",
            "0",
            "0",
            str(utime),
            str(stime),
            "0",
            "0",
            "20",
            "0",
            str(threads),
            "0",
            "100",
            "0",
            str(rss),
        ]
        (pdir / "stat").write_text(f"{pid} ({name}) " + " ".join(fields) + "\n", encoding="utf-8")


class TestPrometheusFormatter(unittest.TestCase):
    def test_label_escaping_and_render(self) -> None:
        self.assertEqual(escape_label_value('a"b\\c\nd'), 'a\\"b\\\\c\\nd')
        reg = MetricsRegistry()
        reg.add_sample("test_metric", "gauge", "Sample help", 42.5, {"host": 'node-"1"'})
        rendered = reg.render()
        self.assertIn("# HELP test_metric Sample help", rendered)
        self.assertIn("# TYPE test_metric gauge", rendered)
        self.assertIn('test_metric{host="node-\\"1\\""} 42.5', rendered)


class TestConfig(unittest.TestCase):
    def test_config_precedence_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "cfg.json"
            cfg_file.write_text(json.dumps({"port": 9200, "collection_interval": 10.0}), encoding="utf-8")
            with patch.dict(os.environ, {"INFRAWATCH_PORT": "9300"}, clear=False):
                cfg = load_config(["--config", str(cfg_file), "--interval", "2.5", "--hostname", "web-01"])
                self.assertEqual(cfg.port, 9300)
                self.assertEqual(cfg.collection_interval, 2.5)
                self.assertEqual(cfg.hostname, "web-01")

        bad = AgentConfig(collection_interval=0)
        with self.assertRaises(ValueError):
            bad.validate()


class TestCollectors(unittest.TestCase):
    def test_full_collection_and_deltas(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc_dir = Path(tmp) / "proc"
            _write_fake_proc(proc_dir, cpu_user=1000, cpu_idle=9000)

            cfg = AgentConfig(
                proc_path=str(proc_dir),
                sys_path=str(Path(tmp) / "sys"),
                root_path="/",
                hostname="test-host",
                top_processes=5,
            )
            cfg.validate()
            manager = InfraWatchCollectorManager(cfg)

            snap1 = manager.collect()
            self.assertEqual(snap1.summary["cpu_cores"], 2)
            self.assertEqual(snap1.summary["memory_utilization_percent"], 50.0)
            self.assertEqual(snap1.summary["uptime_seconds"], 12345.67)
            self.assertEqual(snap1.summary["processes_total"], 3)
            self.assertEqual(snap1.summary["processes_by_state"]["running"], 1)
            self.assertEqual(snap1.summary["processes_by_state"]["sleeping"], 1)
            self.assertEqual(snap1.summary["processes_by_state"]["zombie"], 1)
            self.assertEqual(snap1.summary["load_average"]["1m"], 1.25)

            # Verify nested-paren process name parsed properly
            names = [p["name"] for p in snap1.summary["top_processes"]]
            self.assertIn("Web (Content) Helper", names)
            self.assertIn('infrawatch_network_receive_bytes_total{host="test-host",interface="eth0"} 500000', snap1.metrics_text)
            self.assertIn('infrawatch_disk_io_reads_completed_total{device="sda",host="test-host"} 100', snap1.metrics_text)
            self.assertNotIn('device="loop0"', snap1.metrics_text)

            # Second collection with increased CPU busy ticks (500 user, 500 idle -> 50% busy)
            _write_fake_proc(proc_dir, cpu_user=1500, cpu_idle=9500)
            snap2 = manager.collect()
            self.assertAlmostEqual(snap2.summary["cpu_utilization_percent"], 50.0, places=1)

    def test_missing_files_and_permission_errors_are_isolated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc_dir = Path(tmp) / "proc"
            _write_fake_proc(proc_dir)
            # Remove meminfo and loadavg to simulate unavailable metrics
            (proc_dir / "meminfo").unlink()
            (proc_dir / "loadavg").unlink()

            cfg = AgentConfig(proc_path=str(proc_dir), hostname="fault-host")
            cfg.validate()
            manager = InfraWatchCollectorManager(cfg)

            with patch("os.statvfs", side_effect=PermissionError("denied")):
                snap = manager.collect()

            self.assertFalse(snap.collector_stats["memory"].available)
            self.assertEqual(snap.collector_stats["memory"].error_count, 1)
            self.assertFalse(snap.collector_stats["load_average"].available)
            self.assertGreaterEqual(snap.collector_stats["disk_usage"].error_count, 1)
            # Other collectors still succeed
            self.assertTrue(snap.collector_stats["cpu"].available)
            self.assertTrue(snap.collector_stats["network"].available)
            self.assertTrue(snap.collector_stats["uptime"].available)
            self.assertIn('infrawatch_collector_available{collector="memory",host="fault-host"} 0', snap.metrics_text)
            self.assertIn('infrawatch_collector_available{collector="cpu",host="fault-host"} 1', snap.metrics_text)


if __name__ == "__main__":
    unittest.main()
