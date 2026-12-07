# InfraWatch — Linux Server Monitoring and Alerting System

InfraWatch is a containerized Linux server observability, metrics exposition, and alerting platform built with **Python**, **Bash**, **Prometheus**, **Node Exporter**, **Alertmanager**, **Grafana**, and **Docker Compose**.

It tracks real Linux kernel and filesystem telemetry directly from `/proc`, `/sys`, and `os.statvfs()`, exports Prometheus metrics over HTTP, pre-computes recording rules, evaluates threshold/availability alerts, and visualizes host health in provisioned Grafana dashboards.

## Architecture Overview

```mermaid
flowchart LR
    HOST["Linux Host Kernel\n(/proc, /sys, /)"] -->|ro / rslave bind| AGENT["InfraWatch Python Agent\n:9101"]
    HOST -->|ro / rslave bind| NE["Node Exporter\n:9100"]
    PROM["Prometheus\n:9090"] -->|Scrape 5s| AGENT
    PROM -->|Scrape 10s| NE
    PROM -->|Alert rules 15s| AM["Alertmanager\n:9093"]
    AM -->|POST /webhook| AGENT
    GRAF["Grafana\n:3000"] -->|PromQL| PROM
```

See [docs/architecture.md](docs/architecture.md) for the full architecture diagram, TSDB persistence details, and kernel metric internals.

## Project Structure

```text
infrawatch-monitoring/
├── agent/                  # Python 3 standard-library Linux monitoring agent & Dockerfile
│   ├── __init__.py
│   ├── collectors.py       # /proc, /sys, and statvfs collectors with fault isolation
│   ├── config.py           # Layered config loader (defaults -> JSON -> env -> CLI)
│   ├── config.json         # Container runtime defaults
│   ├── Dockerfile
│   ├── infrawatch_agent.py # CLI / daemon entrypoint
│   ├── prometheus_format.py# Prometheus 0.0.4 text exposition formatter
│   ├── requirements.txt
│   └── server.py           # ThreadingHTTPServer (/metrics, /healthz, /readyz, /api/v1/summary, /webhook)
├── prometheus/
│   ├── prometheus.yml      # Scrape jobs (agent, node_exporter, alertmanager, prometheus)
│   └── rules/
│       └── recording_rules.yml
├── grafana/
│   ├── dashboards/
│   │   └── infrawatch-overview.json
│   └── provisioning/
│       ├── dashboards/dashboards.yml
│       └── datasources/prometheus.yml
├── alerts/
│   ├── alert_rules.yml     # CPU, memory, disk, inode, load, network & availability alerts
│   └── alertmanager.yml    # Routing, inhibition rules & webhook receiver
├── scripts/
│   ├── common.sh           # Shared helpers & Compose detection
│   ├── start.sh            # Start stack & wait for service/target health
│   ├── stop.sh             # Stop stack (optional -v volume cleanup)
│   ├── healthcheck.sh      # Verify containers, HTTP probes & Prometheus targets
│   ├── diagnostics.sh      # Generate host + stack diagnostic bundle
│   └── clean_logs.sh       # Rotate/purge old local and container logs
├── docs/
│   ├── architecture.md
│   ├── installation.md
│   ├── dashboards.md
│   ├── alerting-guide.md
│   ├── troubleshooting.md
│   └── screenshots/
├── tests/
│   ├── test_collectors.py
│   └── test_server.py
├── docker-compose.yml
└── README.md
```

## Quick Start

```bash
# 1. Start the full monitoring stack (builds Python agent, creates network & volumes)
./scripts/start.sh

# 2. Verify all containers, HTTP endpoints, and Prometheus scrape targets
./scripts/healthcheck.sh

# 3. Generate a diagnostic report
./scripts/diagnostics.sh

# 4. Stop the monitoring stack (preserves persistent volumes)
./scripts/stop.sh
```

### Service Endpoints

| Service | URL | Purpose |
|---|---|---|
| **Grafana** | `http://localhost:3000` | Dashboards (`admin` / `infrawatch`, anonymous Viewer enabled) |
| **Prometheus** | `http://localhost:9090` | Metrics TSDB, PromQL explorer, rules & alert status |
| **Alertmanager** | `http://localhost:9093` | Active alerts, grouping, inhibition & silences |
| **InfraWatch Agent** | `http://localhost:9101` | `/metrics`, `/healthz`, `/readyz`, `/api/v1/summary`, `POST /webhook` |
| **Node Exporter** | `http://localhost:9100/metrics` | Standard Linux hardware and OS metrics |

## Linux Metrics & Prometheus Scraping Explained

### Collected System Metrics

1. **CPU Utilization (`/proc/stat`)**: Reads cumulative kernel ticks (`user`, `nice`, `system`, `idle`, `iowait`, `irq`, `softirq`, `steal`) and calculates per-interval utilization percentages plus per-core cumulative CPU seconds (`infrawatch_cpu_utilization_percent`, `infrawatch_cpu_seconds_total`, `infrawatch_cpu_cores`).
2. **Memory Utilization (`/proc/meminfo`)**: Calculates actual physical memory pressure as `(MemTotal - MemAvailable) / MemTotal * 100` along with detailed breakdowns (`total`, `used`, `available`, `buffers`, `cached`, `sreclaimable`, and swap metrics).
3. **Disk Usage & Inodes (`/proc/1/mounts` + `os.statvfs()`)**: Tracks capacity (`infrawatch_disk_bytes`), utilization percentage (`infrawatch_disk_utilization_percent`), and inode usage (`infrawatch_disk_inodes_utilization_percent`) across real filesystems while filtering virtual filesystems (`tmpfs`, `proc`, `sysfs`, `overlay`, `squashfs`, etc.).
4. **Disk I/O (`/proc/diskstats`)**: Tracks completed reads/writes, sectors converted to bytes (512B/sector), cumulative I/O time, and interval read/write throughput in bytes/sec.
5. **Network Traffic (`/proc/net/dev`)**: Reports per-interface RX/TX bytes, packets, errors, drops, and interval bandwidth gauges (`infrawatch_network_receive_bytes_per_second`, `infrawatch_network_transmit_bytes_per_second`).
6. **System Uptime (`/proc/uptime` + `/proc/stat`)**: Reports seconds since boot, cumulative idle time, and Unix boot timestamp (`btime`).
7. **Running Processes (`/proc/<pid>/stat` + `/proc/stat`)**: Counts processes by Linux task state (`running`, `sleeping`, `idle`, `disk_sleep`, `zombie`, `stopped`), total threads, kernel runnable/blocked queues, and top-N processes by RSS memory. Short-lived or permission-restricted PIDs are handled gracefully without interrupting collection.
8. **Load Average (`/proc/loadavg`)**: Exports 1m, 5m, and 15m load averages plus load normalized per logical CPU core (`infrawatch_load_per_core`).

### How Prometheus Scrapes and Evaluates

- **Pull Exposition**: Prometheus performs HTTP `GET /metrics` scrapes (`5s` for `infrawatch-agent`, `10s` for `node-exporter`) over the dedicated `infrawatch-net` bridge network and writes time-series samples to its persistent volume (`infrawatch_prometheus_data`).
- **Recording Rules**: `prometheus/rules/recording_rules.yml` pre-computes CPU, memory, filesystem, disk I/O, and network rates every `15s`.
- **Alerting Rules**: `alerts/alert_rules.yml` evaluates resource saturation and `up == 0` availability checks every `15s` and routes firing/resolved alerts to Alertmanager, which notifies `http://infrawatch-agent:9101/webhook`.

## Alert Threshold Summary

| Alert | Condition | Duration | Severity |
|---|---|---|---|
| `HighCPUUtilizationWarning` / `Critical` | `> 80%` (`2m`) / `> 95%` (`1m`) | `2m` / `1m` | `warning` / `critical` |
| `HighMemoryUsageWarning` / `Critical` | `> 80%` (`2m`) / `> 92%` (`1m`) | `2m` / `1m` | `warning` / `critical` |
| `LowDiskSpaceWarning` / `Critical` | `> 80%` (`2m`) / `> 90%` (`1m`) | `2m` / `1m` | `warning` / `critical` |
| `HighInodeUsage` | `> 85%` | `2m` | `warning` |
| `HighSystemLoad` | Load/core `1m > 2.0` | `5m` | `warning` |
| `HighNetworkErrorRate` | Interface errors `> 1/s` | `2m` | `warning` |
| `MonitoredTargetDown` | `up == 0` | `1m` | `critical` |
| `InfraWatchCollectorUnavailable` | `infrawatch_collector_available == 0` | `1m` | `warning` |

Full details and tuning steps are in [docs/alerting-guide.md](docs/alerting-guide.md).

## Grafana Dashboards

![InfraWatch Grafana Overview Dashboard](docs/screenshots/grafana-overview-top.png)

See [docs/dashboards.md](docs/dashboards.md) for the full dashboard walkthrough and additional screenshots.

## Documentation

- [Architecture & Metrics Pipeline](docs/architecture.md)
- [Installation & Deployment Guide](docs/installation.md)
- [Grafana Dashboards & Screenshots](docs/dashboards.md)
- [Alerting & Threshold Configuration Guide](docs/alerting-guide.md)
- [Troubleshooting Guide](docs/troubleshooting.md)

## Testing

```bash
# Run Python unit & integration tests
python3 -m unittest discover -s tests -v

# Validate Prometheus & Alertmanager configurations
docker run --rm --entrypoint promtool \
  -v "$(pwd)/prometheus/prometheus.yml:/etc/prometheus/prometheus.yml:ro" \
  -v "$(pwd)/prometheus/rules:/etc/prometheus/rules:ro" \
  -v "$(pwd)/alerts/alert_rules.yml:/etc/prometheus/alerts/alert_rules.yml:ro" \
  prom/prometheus:v2.55.1 check config /etc/prometheus/prometheus.yml

docker run --rm --entrypoint amtool \
  -v "$(pwd)/alerts/alertmanager.yml:/etc/alertmanager/alertmanager.yml:ro" \
  prom/alertmanager:v0.27.0 check-config /etc/alertmanager/alertmanager.yml
```
