# InfraWatch Troubleshooting Guide

## Quick Triage Workflow

Run the built-in healthcheck and diagnostic scripts first:

```bash
./scripts/healthcheck.sh
./scripts/diagnostics.sh --stdout
```

Diagnostic reports are saved under `logs/diagnostics/infrawatch-diag-<timestamp>.txt`.

## Common Issues & Resolutions

### 1. Prometheus Target Shows `DOWN` (`up == 0`)

- **Check container status and network**:
  ```bash
  docker compose ps
  docker network inspect infrawatch-net
  ```
- **Verify endpoint directly from host or Prometheus container**:
  ```bash
  curl -i http://localhost:9101/metrics
  curl -i http://localhost:9100/metrics
  docker exec infrawatch-prometheus wget -qO- http://infrawatch-agent:9101/healthz
  ```
- **Fix**: Ensure all services belong to `infrawatch-net` and service names match `prometheus/prometheus.yml` (`infrawatch-agent:9101`, `node-exporter:9100`, `alertmanager:9093`).

### 2. `InfraWatchCollectorUnavailable` Alert Firing or Partial Metrics Missing

- **Inspect `/healthz` and `/api/v1/summary`**:
  ```bash
  curl -s http://localhost:9101/healthz | jq .
  curl -s http://localhost:9101/api/v1/summary | jq .collectors
  ```
- **Inspect agent logs**:
  ```bash
  docker compose logs --tail=100 infrawatch-agent
  ```
- **Common causes**:
  - `INFRAWATCH_PROC_PATH` or `INFRAWATCH_ROOT_PATH` misconfigured inside Docker.
  - Host mount propagation issue when mounting `/` into `/host/root:ro,rslave` (verify `findmnt -o TARGET,PROPAGATION /` shows `shared`).
  - Restricted permissions on specific `/proc/<pid>/stat` files when running unprivileged on hardened kernels (`hidepid=2`): the agent isolates per-PID `PermissionError`s, logs them, and continues reporting aggregate host metrics.

### 3. Grafana Shows "No Data" on Panels

1. Verify Prometheus has active samples:
   ```bash
   curl -s 'http://localhost:9090/api/v1/query?query=infrawatch_agent_up' | jq .
   ```
2. Check Grafana datasource provisioning:
   - Datasource UID in `grafana/provisioning/datasources/prometheus.yml` must be `prometheus` (matching `uid: "prometheus"` in `grafana/dashboards/infrawatch-overview.json`).
   - Verify container DNS resolution from Grafana:
     ```bash
     docker exec infrawatch-grafana wget -qO- http://prometheus:9090/-/ready
     ```
3. Check browser time range (default `Last 15 minutes`); wait 15–30 seconds after startup for rate/recording rules (`[1m]`) to accumulate two scrape points.

### 4. Alertmanager Webhook Not Reaching InfraWatch Agent

- Test the webhook manually:
  ```bash
  curl -X POST http://localhost:9101/webhook \
    -H 'Content-Type: application/json' \
    -d '{"status":"firing","alerts":[{"status":"firing","labels":{"alertname":"TestAlert","severity":"warning","instance":"manual"},"annotations":{"summary":"Manual webhook test"}}]}'
  ```
- Check `infrawatch_alerts_received_total`:
  ```bash
  curl -s http://localhost:9101/metrics | grep infrawatch_alerts_received_total
  ```
- Check `/var/log/infrawatch/alerts.log` inside the container:
  ```bash
  docker exec infrawatch-agent cat /var/log/infrawatch/alerts.log
  ```

### 5. Disk Filling Up From Logs or TSDB

- Run log cleanup for old diagnostic reports and rotated agent logs:
  ```bash
  ./scripts/clean_logs.sh --days 7 --dry-run
  ./scripts/clean_logs.sh --days 7
  ```
- Adjust `PROMETHEUS_RETENTION` (e.g., `7d`) in `.env` or environment variables and restart with `./scripts/start.sh`.
