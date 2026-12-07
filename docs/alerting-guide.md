# InfraWatch Alerting & Threshold Configuration Guide

InfraWatch separates **metric recording rules** (`prometheus/rules/recording_rules.yml`), **alerting rules** (`alerts/alert_rules.yml`), and **notification routing** (`alerts/alertmanager.yml`).

## Documented Alert Thresholds

### System Resource Alerts (`infrawatch_system_alerts`)

| Alert Name | PromQL Condition | `for` Duration | Severity | Rationale |
|---|---|---|---|---|
| `HighCPUUtilizationWarning` | `instance:node_cpu_utilization:percent > 80` | `2m` | `warning` | Sustained CPU saturation above 80% reduces headroom for burst traffic. |
| `HighCPUUtilizationCritical` | `instance:node_cpu_utilization:percent > 95` | `1m` | `critical` | Severe CPU exhaustion causing request queuing and latency spikes. |
| `HighMemoryUsageWarning` | `instance:node_memory_utilization:percent > 80` | `2m` | `warning` | RAM utilization above 80% (excluding reclaimable page cache) risks swap activity. |
| `HighMemoryUsageCritical` | `instance:node_memory_utilization:percent > 92` | `1m` | `critical` | Imminent OOM-killer risk if memory growth continues. |
| `LowDiskSpaceWarning` | `infrawatch_disk_utilization_percent > 80` | `2m` | `warning` | Filesystem capacity > 80%; schedule log/artifact cleanup or volume expansion. |
| `LowDiskSpaceCritical` | `infrawatch_disk_utilization_percent > 90` | `1m` | `critical` | Filesystem nearing full capacity; database writes and logging may fail. |
| `HighInodeUsage` | `infrawatch_disk_inodes_utilization_percent > 85` | `2m` | `warning` | Prevents file creation failures caused by many small files exhausting inodes. |
| `HighSystemLoad` | `infrawatch_load_per_core{period="1m"} > 2.0` | `5m` | `warning` | More than 2 runnable/blocked tasks per logical CPU core for 5 minutes. |
| `HighNetworkErrorRate` | `sum by (host, interface) (rate(infrawatch_network_receive_errors_total[5m]) + rate(infrawatch_network_transmit_errors_total[5m])) > 1` | `2m` | `warning` | Sustained NIC RX/TX errors indicating link, driver, or duplex problems. |

### Service & Collector Availability Alerts (`infrawatch_availability_alerts`)

| Alert Name | PromQL Condition | `for` Duration | Severity | Rationale |
|---|---|---|---|---|
| `MonitoredTargetDown` | `up == 0` | `1m` | `critical` | Prometheus cannot scrape `node_exporter`, `infrawatch_agent`, or `alertmanager`. |
| `InfraWatchCollectorUnavailable` | `infrawatch_collector_available == 0` | `1m` | `warning` | An internal agent collector failed (e.g., missing `/proc` file or permission denied). |

## Alertmanager Routing & Inhibition

Configured in `alerts/alertmanager.yml`:

- **Grouping**: Alerts are grouped by `alertname` and `severity` (`group_wait: 15s`, `group_interval: 1m`).
- **Repeat Interval**: `1h` for warnings, shortened to `15m` for `severity = "critical"`.
- **Inhibition**: When a `critical` alert is firing for a given `(category, instance)`, any matching `warning` alert for the same `(category, instance)` is suppressed to avoid alert fatigue.
- **Webhook Delivery**: Sends firing and resolved notifications (`send_resolved: true`) to `http://infrawatch-agent:9101/webhook`, which logs structured alerts to `/var/log/infrawatch/alerts.log` and increments `infrawatch_alerts_received_total`.

## Adding Custom Notification Receivers (Slack / Email / PagerDuty)

Edit `alerts/alertmanager.yml` under `receivers:` and reload Alertmanager without restarting Prometheus:

```bash
curl -X POST http://localhost:9093/-/reload
```

If you modify `alerts/alert_rules.yml` or `prometheus/rules/recording_rules.yml`, validate syntax with `promtool` and reload Prometheus:

```bash
docker run --rm --entrypoint promtool \
  -v "$(pwd)/prometheus/prometheus.yml:/etc/prometheus/prometheus.yml:ro" \
  -v "$(pwd)/prometheus/rules:/etc/prometheus/rules:ro" \
  -v "$(pwd)/alerts/alert_rules.yml:/etc/prometheus/alerts/alert_rules.yml:ro" \
  prom/prometheus:v2.55.1 check config /etc/prometheus/prometheus.yml

curl -X POST http://localhost:9090/-/reload
```
