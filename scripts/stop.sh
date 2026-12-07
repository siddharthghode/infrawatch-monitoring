#!/usr/bin/env bash
# Stop the InfraWatch monitoring stack cleanly.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/common.sh
source "${SCRIPT_DIR}/common.sh"

REMOVE_VOLUMES=false

usage() {
    cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Stop the InfraWatch monitoring stack cleanly.

Options:
  -v, --volumes    Also remove persistent Docker volumes (Prometheus/Grafana/Alertmanager/logs)
  -h, --help       Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        -v|--volumes)
            REMOVE_VOLUMES=true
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

log_info "Stopping InfraWatch monitoring stack..."
if [[ "${REMOVE_VOLUMES}" == "true" ]]; then
    log_warn "Removing persistent volumes as requested..."
    compose_cmd down --volumes --remove-orphans
else
    compose_cmd down --remove-orphans
fi

log_ok "InfraWatch monitoring stack stopped."
