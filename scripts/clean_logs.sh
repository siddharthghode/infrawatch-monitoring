#!/usr/bin/env bash
# Clean old InfraWatch diagnostic reports and rotated log files.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/common.sh
source "${SCRIPT_DIR}/common.sh"

RETENTION_DAYS=7
DRY_RUN=false

usage() {
    cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Remove old InfraWatch log files and diagnostic reports older than N days.

Options:
  -d, --days N     Retention window in days (default: ${RETENTION_DAYS})
  -n, --dry-run    Show what would be deleted without deleting anything
  -h, --help       Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        -d|--days)
            RETENTION_DAYS="${2:?Missing value for --days}"
            shift 2
            ;;
        -n|--dry-run)
            DRY_RUN=true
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

if ! [[ "${RETENTION_DAYS}" =~ ^[0-9]+$ ]]; then
    log_error "--days must be a non-negative integer, got '${RETENTION_DAYS}'"
    exit 1
fi

removed_count=0

if [[ -d "${LOG_DIR}" ]]; then
    log_info "Scanning local logs in ${LOG_DIR} (older than ${RETENTION_DAYS} days)..."
    while IFS= read -r -d '' file; do
        if [[ "${DRY_RUN}" == "true" ]]; then
            log_info "[DRY-RUN] Would remove local file: ${file}"
        else
            rm -f "${file}"
            log_info "Removed local file: ${file}"
        fi
        removed_count=$((removed_count + 1))
    done < <(find "${LOG_DIR}" -type f \( -name "*.log*" -o -name "*.txt" \) -mtime "+${RETENTION_DAYS}" -print0)
else
    log_info "Local log directory ${LOG_DIR} does not exist; skipping local cleanup."
fi

# Clean rotated logs inside the running infrawatch-agent container volume if present
if command -v docker >/dev/null 2>&1; then
    agent_cid="$(compose_cmd ps -q infrawatch-agent 2>/dev/null || true)"
    if [[ -n "${agent_cid}" ]]; then
        log_info "Scanning container logs in infrawatch-agent:/var/log/infrawatch..."
        if [[ "${DRY_RUN}" == "true" ]]; then
            docker exec "${agent_cid}" sh -c "find /var/log/infrawatch -type f -name '*.log.*' -mtime +${RETENTION_DAYS} -print" 2>/dev/null || true
        else
            container_removed="$(docker exec "${agent_cid}" sh -c "find /var/log/infrawatch -type f -name '*.log.*' -mtime +${RETENTION_DAYS} -print -delete" 2>/dev/null || true)"
            if [[ -n "${container_removed}" ]]; then
                while IFS= read -r cfile; do
                    [[ -z "${cfile}" ]] && continue
                    log_info "Removed container rotated log: ${cfile}"
                    removed_count=$((removed_count + 1))
                done <<< "${container_removed}"
            fi
        fi
    fi
fi

log_ok "Log cleanup complete (${removed_count} file(s) processed, dry_run=${DRY_RUN})."
