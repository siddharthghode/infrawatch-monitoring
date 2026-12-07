# InfraWatch Grafana Dashboards

Grafana is automatically provisioned via `grafana/provisioning/datasources/prometheus.yml` and `grafana/provisioning/dashboards/dashboards.yml` with the **InfraWatch - Linux Server Health & Monitoring** dashboard (`uid: infrawatch-overview`).

## Dashboard Panels

1. **Executive Health Row**: Server Uptime, CPU Usage (%), RAM Usage (%), Max Disk Usage (%), Load Average (1m), Processes / Threads count, and Prometheus Scrape Targets Up.
2. **CPU & System Load**: CPU utilization breakdown (`total`, `user`, `system`, `iowait`, plus Node Exporter recording rule comparison) and 1m/5m/15m Load Average + Load per Core.
3. **Memory & Swap**: Agent vs. Node Exporter RAM utilization (%), Swap utilization (%), and physical memory breakdown (`total`, `used`, `available`, `cached`, `buffers`, `swap_used`).
4. **Disk Utilization & Disk I/O**: Per-mountpoint disk space utilization gauges and block device read/write throughput (`bytes/s`).
5. **Network Traffic**: Per-interface RX/TX bandwidth (`bytes/s`), packet rates (`pps`), and interface error rates.
6. **Processes & Availability**: Process count by Linux kernel task state (`running`, `sleeping`, `idle`, `disk_sleep`, `zombie`, `stopped`), kernel runnable/blocked queues, Top 10 processes by RSS memory, Prometheus `up` target status, and InfraWatch collector health (`infrawatch_collector_available`).

## Screenshots

### Overview Panels
![Grafana Overview Top](screenshots/grafana-overview-top.png)

### Full Dashboard Layout
![Grafana Full Dashboard](screenshots/grafana-dashboard-full.png)

### Prometheus Scrape Targets & Alert Rules
![Prometheus Targets](screenshots/prometheus-targets.png)
![Prometheus Alerts](screenshots/prometheus-alerts.png)
