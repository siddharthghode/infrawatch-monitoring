#!/usr/bin/env bash
# Start the InfraWatch monitoring stack and wait for service health.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/common.sh
source "${SCRIPT_DIR}/common.sh"

BUILD_FLAG="--build"
WAIT_TIMEOUT=90
RUN_WAIT=true

usage() {
    cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Start the InfraWatch monitoring stack via Docker Compose.

Options:
  --no-build          Skip rebuilding the Python agent image
  --no-wait           Return immediately without waiting for healthchecks
  --timeout SECONDS   Max seconds to wait for services (default: ${WAIT_TIMEOUT})
  -h, --help          Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --no-build)
            BUILD_FLAG=""
            shift
            ;;
        --no-wait)
            RUN_WAIT=false
            shift
            ;;
        --timeout)
            WAIT_TIMEOUT="${2:?Missing value for --timeout}"
            shift 2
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

if [[ ! -f "${COMPOSE_FILE}" ]]; then
    log_error "Compose file not found at ${COMPOSE_FILE}"
    exit 1
fi

mkdir -p "${LOG_DIR}" "${DIAG_DIR}"

log_info "Starting InfraWatch monitoring stack..."
if [[ -n "${BUILD_FLAG}" ]]; then
    compose_cmd up -d --build
else
    compose_cmd up -d
fi

if [[ "${RUN_WAIT}" == "true" ]]; then
    log_info "Waiting up to ${WAIT_TIMEOUT}s for services to become healthy..."
    deadline=$(( $(date +%s) + WAIT_TIMEOUT ))
    while true; do
        if "${SCRIPT_DIR}/healthcheck.sh" --quiet; then
            break
        fi
        if [[ $(date +%s) -ge ${deadline} ]]; then
            log_warn "Timed out waiting for all services to become healthy. Current status:"
            compose_cmd ps
            exit 1
        fi
        sleep 3
    done
fi

log_ok "InfraWatch monitoring stack is up and running."
cat <<EOF

Service Endpoints:
  - InfraWatch Agent : http://localhost:9101  (/metrics, /healthz, /api/v1/summary)
  - Node Exporter    : http://localhost:9100/metrics
  - Prometheus       : http://localhost:9090
  - Alertmanager     : http://localhost:9093
  - Grafana          : http://localhost:3000  (admin / infrawatch)
EOF
