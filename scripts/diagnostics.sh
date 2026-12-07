#!/usr/bin/env bash
# Generate a comprehensive diagnostic report for the InfraWatch stack and host.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/common.sh
source "${SCRIPT_DIR}/common.sh"

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUTPUT_FILE="${DIAG_DIR}/infrawatch-diag-${TIMESTAMP}.txt"
PRINT_STDOUT=false

usage() {
    cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Generate a diagnostic report covering host state, containers, targets, alerts, and logs.

Options:
  -o, --output FILE   Write report to FILE (default: ${OUTPUT_FILE})
  --stdout            Also print the generated report to stdout
  -h, --help          Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        -o|--output)
            OUTPUT_FILE="${2:?Missing value for --output}"
            shift 2
            ;;
        --stdout)
            PRINT_STDOUT=true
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

mkdir -p "$(dirname "${OUTPUT_FILE}")"

write_section() {
    printf "\n================================================================================\n"
    printf "%s\n" "$1"
    printf "================================================================================\n"
}

{
    echo "InfraWatch Diagnostic Report"
    echo "Generated UTC : $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "Hostname      : $(uname -n)"
    echo "Kernel        : $(uname -a)"

    write_section "HOST SYSTEM SNAPSHOT"
    uptime || true
    echo ""
    free -h || true
    echo ""
    df -h -x tmpfs -x devtmpfs -x overlay || true

    write_section "DOCKER & COMPOSE STATUS"
    docker --version || true
    docker compose version || true
    echo ""
    compose_cmd ps || true
    echo ""
    docker stats --no-stream 2>/dev/null || true

    write_section "INFRAWATCH AGENT HEALTH & SUMMARY"
    curl -fsS --max-time 5 http://localhost:9101/healthz 2>&1 || echo "Agent /healthz unreachable"
    echo ""
    curl -fsS --max-time 5 http://localhost:9101/api/v1/summary 2>&1 || echo "Agent /api/v1/summary unreachable"

    write_section "PROMETHEUS TARGETS & ALERTS"
    curl -fsS --max-time 5 http://localhost:9090/api/v1/targets 2>&1 || echo "Prometheus targets unreachable"
    echo ""
    curl -fsS --max-time 5 http://localhost:9090/api/v1/alerts 2>&1 || echo "Prometheus alerts unreachable"

    write_section "ALERTMANAGER STATUS & ALERTS"
    curl -fsS --max-time 5 http://localhost:9093/api/v2/status 2>&1 || echo "Alertmanager status unreachable"
    echo ""
    curl -fsS --max-time 5 http://localhost:9093/api/v2/alerts 2>&1 || echo "Alertmanager alerts unreachable"

    write_section "GRAFANA HEALTH"
    curl -fsS --max-time 5 http://localhost:3000/api/health 2>&1 || echo "Grafana unreachable"

    write_section "RECENT CONTAINER LOGS (LAST 60 LINES PER SERVICE)"
    compose_cmd logs --tail=60 --no-color 2>&1 || true
} > "${OUTPUT_FILE}"

log_ok "Diagnostic report written to: ${OUTPUT_FILE}"
if [[ "${PRINT_STDOUT}" == "true" ]]; then
    cat "${OUTPUT_FILE}"
fi
