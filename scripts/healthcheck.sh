#!/usr/bin/env bash
# Verify container status, HTTP endpoints, and Prometheus scrape targets.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/common.sh
source "${SCRIPT_DIR}/common.sh"

QUIET=false

usage() {
    cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Check health of all InfraWatch services and Prometheus scrape targets.

Options:
  -q, --quiet    Suppress stdout; exit 0 if healthy, 1 otherwise
  -h, --help     Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        -q|--quiet)
            QUIET=true
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            log_error "Unknown option: $1"
            usage
            exit 1
            ;;
    esac
done

require_cmd docker
require_cmd curl

failures=0

log_if_verbose() {
    local fn="$1"
    shift
    if [[ "${QUIET}" == "false" ]]; then
        "${fn}" "$@"
    fi
}

check_container() {
    local service="$1"
    local cid
    cid="$(compose_cmd ps -q "${service}" 2>/dev/null || true)"
    if [[ -z "${cid}" ]]; then
        log_if_verbose log_error "Container '${service}' is not running."
        failures=$((failures + 1))
        return
    fi

    local state health
    state="$(docker inspect -f '{{.State.Status}}' "${cid}" 2>/dev/null || echo "unknown")"
    health="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "${cid}" 2>/dev/null || echo "unknown")"

    if [[ "${state}" != "running" ]]; then
        log_if_verbose log_error "Container '${service}' state=${state} (expected running)"
        failures=$((failures + 1))
    elif [[ "${health}" != "healthy" && "${health}" != "none" ]]; then
        log_if_verbose log_warn "Container '${service}' state=${state}, health=${health}"
        failures=$((failures + 1))
    else
        log_if_verbose log_ok "Container '${service}' state=${state}, health=${health}"
    fi
}

check_http() {
    local name="$1"
    local url="$2"
    if curl -fsS --max-time 5 "${url}" >/dev/null 2>&1; then
        log_if_verbose log_ok "HTTP check '${name}' (${url})"
    else
        log_if_verbose log_error "HTTP check failed '${name}' (${url})"
        failures=$((failures + 1))
    fi
}

check_targets() {
    local targets_json
    if ! targets_json="$(curl -fsS --max-time 5 "http://localhost:9090/api/v1/targets" 2>/dev/null)"; then
        log_if_verbose log_error "Unable to query Prometheus targets API."
        failures=$((failures + 1))
        return
    fi

    if command -v python3 >/dev/null 2>&1; then
        local summary
        if ! summary="$(python3 -c '
import json, sys
data = json.loads(sys.stdin.read())
targets = data.get("data", {}).get("activeTargets", [])
if not targets:
    print("NO_TARGETS")
    sys.exit(1)
bad = []
for t in targets:
    job = t.get("labels", {}).get("job", "unknown")
    health = t.get("health", "unknown")
    if health != "up":
        bad.append(f"{job}={health}")
print(f"total={len(targets)} down={len(bad)} " + ",".join(bad))
sys.exit(1 if bad else 0)
' <<< "${targets_json}")"; then
            log_if_verbose log_warn "Prometheus targets unhealthy: ${summary}"
            failures=$((failures + 1))
        else
            log_if_verbose log_ok "Prometheus scrape targets healthy (${summary})"
        fi
    fi
}

for svc in infrawatch-agent node-exporter prometheus alertmanager grafana; do
    check_container "${svc}"
done

check_http "InfraWatch Agent /healthz" "http://localhost:9101/healthz"
check_http "InfraWatch Agent /readyz" "http://localhost:9101/readyz"
check_http "Node Exporter /metrics" "http://localhost:9100/metrics"
check_http "Prometheus /-/ready" "http://localhost:9090/-/ready"
check_http "Alertmanager /-/ready" "http://localhost:9093/-/ready"
check_http "Grafana /api/health" "http://localhost:3000/api/health"
check_targets

if [[ ${failures} -gt 0 ]]; then
    log_if_verbose log_error "Healthcheck finished with ${failures} failure(s)."
    exit 1
fi

log_if_verbose log_ok "All InfraWatch services and scrape targets are healthy."
exit 0
