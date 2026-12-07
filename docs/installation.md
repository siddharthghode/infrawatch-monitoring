# InfraWatch Installation & Deployment Guide

## Prerequisites

- **Operating System**: Linux host (Ubuntu, Debian, RHEL/Rocky, Arch Linux, etc.) with `/proc` and `/sys`
- **Docker Engine**: `24.0+` with **Docker Compose v2** (`docker compose version`)
- **Python**: `3.10+` (only required if running the agent natively outside Docker or running unit tests)
- **Utilities**: `bash`, `curl` (standard on Linux; used by automation scripts)

Check prerequisites:

```bash
docker --version
docker compose version
python3 --version
```

## Quick Start (Docker Compose Stack)

1. **Clone or enter the repository**:

   ```bash
   cd /home/archsid/git/infrawatch-monitoring
   ```

2. **Start the entire monitoring stack**:

   ```bash
   ./scripts/start.sh
   ```

   This builds the Python `infrawatch-agent` container, creates the `infrawatch-net` bridge network and persistent volumes, launches all 5 services (`infrawatch-agent`, `node-exporter`, `prometheus`, `alertmanager`, `grafana`), and waits until every healthcheck and Prometheus scrape target reports healthy.

3. **Verify service health**:

   ```bash
   ./scripts/healthcheck.sh
   ```

4. **Access the UIs & Endpoints**:

   | Service | URL | Credentials / Notes |
   |---|---|---|
   | **Grafana** | `http://localhost:3000` | Admin login: `admin` / `infrawatch` (override via `GF_ADMIN_USER` / `GF_ADMIN_PASSWORD`); Viewer anonymous mode enabled |
   | **Prometheus** | `http://localhost:9090` | Targets (`/targets`), Rules (`/rules`), Alerts (`/alerts`) |
   | **Alertmanager** | `http://localhost:9093` | Active alerts, silences, and routing status |
   | **InfraWatch Agent** | `http://localhost:9101` | `/metrics`, `/healthz`, `/readyz`, `/api/v1/summary`, `POST /webhook` |
   | **Node Exporter** | `http://localhost:9100/metrics` | Standard Prometheus Linux host exporter |

## Optional Environment Overrides

You can customize runtime parameters when running `./scripts/start.sh` or `docker compose up -d`:

| Variable | Default | Description |
|---|---|---|
| `INFRAWATCH_INTERVAL` | `5` | Agent collection interval in seconds |
| `INFRAWATCH_LOG_LEVEL` | `INFO` | Agent log verbosity (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |
| `INFRAWATCH_TOP_PROCESSES` | `10` | Number of top RSS processes exported |
| `PROMETHEUS_RETENTION` | `15d` | Prometheus TSDB data retention window |
| `GF_ADMIN_USER` | `admin` | Grafana administrator username |
| `GF_ADMIN_PASSWORD` | `infrawatch` | Grafana administrator password |

## Running the Python Agent Natively (Without Docker)

The agent uses Python standard library modules only (zero third-party runtime dependencies):

```bash
# One-shot metric collection to stdout
python3 -m agent.infrawatch_agent --once

# Run daemon with custom interval and local log files
python3 -m agent.infrawatch_agent \
  --port 9101 \
  --interval 5 \
  --log-file ./logs/agent.log \
  --alert-log-file ./logs/alerts.log
```

## Stopping & Cleanup

```bash
# Stop containers while preserving Prometheus/Grafana/Alertmanager data volumes
./scripts/stop.sh

# Stop containers AND delete all persistent volumes (destructive)
./scripts/stop.sh --volumes
```
