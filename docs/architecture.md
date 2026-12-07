# InfraWatch Architecture & Metrics Pipeline

## System Architecture Diagram

```mermaid
flowchart LR
    subgraph Host["Linux Host Kernel & Filesystem"]
        PROC["/proc\n(stat, meminfo, diskstats,\nnet/dev, uptime, loadavg, PIDs)"]
        SYS["/sys\n(block, net, devices)"]
        ROOTFS["/ (Host RootFS)\nstatvfs() mountpoints"]
    end

    subgraph Net["Dedicated Docker Bridge Network (infrawatch-net)"]
        AGENT["InfraWatch Python Agent\n(:9101)\n/metrics, /healthz, /readyz,\n/api/v1/summary, /webhook"]
        NE["Prometheus Node Exporter\n(:9100)\n/metrics"]
        PROM["Prometheus Server\n(:9090)\nTSDB + Recording & Alert Rules"]
        AM["Alertmanager\n(:9093)\nGrouping, Inhibition, Routing"]
        GRAF["Grafana\n(:3000)\nProvisioned Dashboards"]
    end

    VOL_PROM[("prometheus_data")]
    VOL_AM[("alertmanager_data")]
    VOL_GRAF[("grafana_data")]
    VOL_LOGS[("infrawatch_logs\n(agent.log, alerts.log)")]

    PROC -->|ro bind| AGENT
    SYS -->|ro bind| AGENT
    ROOTFS -->|ro,rslave bind| AGENT

    PROC -->|ro bind| NE
    SYS -->|ro bind| NE
    ROOTFS -->|ro,rslave bind| NE

    PROM -->|Scrape 5s GET /metrics| AGENT
    PROM -->|Scrape 10s GET /metrics| NE
    PROM -->|Scrape 15s GET /metrics| AM
    PROM -->|Self-scrape 15s| PROM

    PROM -->|Push firing/resolved alerts| AM
    AM -->|POST /webhook| AGENT
    GRAF -->|PromQL HTTP POST| PROM

    PROM --- VOL_PROM
    AM --- VOL_AM
    GRAF --- VOL_GRAF
    AGENT --- VOL_LOGS
```

## Linux Metrics Explained

InfraWatch collects real kernel telemetry directly from Linux virtual filesystems (`procfs`, `sysfs`) and POSIX filesystem syscalls (`os.statvfs`) without relying on external CLI scraping or fabricated numbers:

| Subsystem | Kernel / OS Source | What Is Measured & How |
|---|---|---|
| **CPU Utilization** | `/proc/stat` | Reads cumulative jiffies (`user`, `nice`, `system`, `idle`, `iowait`, `irq`, `softirq`, `steal`) for aggregate `cpu` and per-core `cpuN`. Computes interval utilization deltas: `(total_delta - idle_delta - iowait_delta) / total_delta * 100`. Per-core cumulative counters are converted to seconds via `sysconf(SC_CLK_TCK)`. |
| **Memory & Swap** | `/proc/meminfo` | Parses `MemTotal`, `MemFree`, `MemAvailable`, `Buffers`, `Cached`, `SReclaimable`, `SwapTotal`, and `SwapFree` (converted from KiB to bytes). Physical RAM utilization uses `(MemTotal - MemAvailable) / MemTotal * 100`, reflecting reclaimable page cache accurately. |
| **Disk Space & Inodes** | `/proc/1/mounts` + `os.statvfs()` | Enumerates non-virtual filesystems (excluding `tmpfs`, `proc`, `sysfs`, `overlay`, `squashfs`, etc.), translates host mountpoints when containerized (`/host/root/...`), and computes used/available/total bytes plus inode utilization (`f_files`, `f_ffree`). |
| **Disk I/O** | `/proc/diskstats` | Matches physical/virtual block devices (`sd*`, `nvme*`, `vd*`, `xvd*`, `mmcblk*`, `dm-*`, `md*`) and reads sectors read/written (multiplied by 512 bytes), completed read/write IOPS counters, cumulative I/O milliseconds, and interval byte/sec throughput. |
| **Network Traffic** | `/proc/net/dev` | Reads per-interface RX/TX bytes, packets, errors, and drops, exposing monotonic Prometheus counters plus interval RX/TX throughput gauges (excluding `lo` from host aggregate throughput). |
| **System Uptime** | `/proc/uptime` + `/proc/stat` | Exposes seconds since boot, cumulative idle CPU seconds across all cores, and `btime` (boot Unix epoch timestamp). |
| **Running Processes** | `/proc/<pid>/stat` + `/proc/stat` | Iterates numeric PID directories, safely handles short-lived processes (`FileNotFoundError`) and restricted entries (`PermissionError`), parses `comm` even when containing spaces or nested parentheses, aggregates process states (`R`, `S`, `I`, `D`, `Z`, `T`) and thread counts, reads kernel `procs_running`/`procs_blocked`, and ranks top-N processes by Resident Set Size (`RSS`). |
| **Load Average** | `/proc/loadavg` | Reads 1-minute, 5-minute, and 15-minute exponentially damped runnable+uninterruptible task averages, and computes load normalized per logical CPU core (`load / cpu_cores`). |

## How Prometheus Scraping & Rule Evaluation Work

1. **Pull-Based Exposition (`0.0.4` Text Format)**:
   - Every collection cycle (default `5s`, configurable via `INFRAWATCH_INTERVAL` or `--interval`), the Python agent refreshes an immutable `CollectionSnapshot` in memory.
   - Prometheus pulls `GET http://infrawatch-agent:9101/metrics` every `5s` and `GET http://node-exporter:9100/metrics` every `10s`.
   - Each scrape records `up{job="..."}` (`1` on success, `0` on timeout/connection failure) and `scrape_duration_seconds`.
2. **Time-Series Persistence (TSDB)**:
   - Prometheus stores samples in its local TSDB under `/prometheus` backed by the named Docker volume `infrawatch_prometheus_data` with configurable retention (`PROMETHEUS_RETENTION`, default `15d`).
3. **Recording Rules (`prometheus/rules/recording_rules.yml`)**:
   - Every `15s`, Prometheus pre-computes expensive aggregations such as `instance:node_cpu_utilization:percent`, `instance:node_memory_utilization:percent`, `instance:node_disk_io_read_bytes:rate1m`, and `host:infrawatch_cpu_utilization:avg1m` so dashboards and alerts query quickly.
4. **Alert Evaluation & Routing (`alerts/alert_rules.yml`, `alerts/alertmanager.yml`)**:
   - Alert expressions are evaluated every `15s`. When an expression stays true for its `for:` duration, Prometheus transitions the alert from `pending` to `firing` and dispatches it to `alertmanager:9093`.
   - Alertmanager groups alerts by `alertname` and `severity`, applies inhibition rules (critical suppresses warning for the same `category` + `instance`), and delivers webhook notifications to `http://infrawatch-agent:9101/webhook`, which logs them to `/var/log/infrawatch/alerts.log` and increments `infrawatch_alerts_received_total`.
