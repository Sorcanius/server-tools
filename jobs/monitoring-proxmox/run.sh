#!/usr/bin/env bash
set -Eeuo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ $EUID == 0 ]] || exit 1
repo=/opt/server-tools
mode=${1:-fast}
case "$mode" in
    fast) service=monitoring-proxmox ;;
    storage) service=monitoring-proxmox-storage ;;
    *) exit 1 ;;
esac
# Non-PVE devices have no PVE dependencies or periodic PVE output.
[[ -f /usr/bin/pvesh && -d /etc/pve || "${SERVER_TOOLS_MANUAL_CHECK:-false}" == true ]] || exit 0
source "$repo/lib/output.sh"
source /opt/server-tools/lib/monitoring-run.sh
publish_mode=scheduled
[[ "${SERVER_TOOLS_MANUAL_CHECK:-false}" != true ]] || publish_mode=manual
if output_ready; then :; else
    rc=$?
    [[ "$rc" == 2 && "$publish_mode" != manual ]] && exit 0
    echo "$service: output configuration unavailable" >&2
    exit 1
fi
rc=0
details=$(/usr/bin/python3 -I -B "$repo/jobs/monitoring-proxmox/collect.py" "$mode") || rc=$?
case "$rc" in
    0) ;;
    3)
        [[ "$publish_mode" == manual ]] || exit 0
        # No PVE scope: report applicability, not the health of an invented
        # cluster. A partially installed host is not known to be healthy.
        if [[ -f /usr/bin/pvesh && ! -d /etc/pve ||
              ! -f /usr/bin/pvesh && -d /etc/pve ]]; then
            monitoring_publish "$publish_mode" error "$service" "Incomplete Proxmox environment" 1 '{"collection_status":"unknown","interval_seconds":null,"error_code":"COLLECTION_FAILED"}'
            exit 1
        fi
        monitoring_publish "$publish_mode" info "$service" "Monitoring not applicable" 0 '{"collection_status":"not_applicable","interval_seconds":null,"violations":[]}'
        exit 0 ;;
    2)
        monitoring_publish "$publish_mode" error "$service" "Invalid monitoring configuration" 1 '{"collection_status":"unknown","error_code":"CONFIG_INVALID_VALUE"}'
        exit 1 ;;
    *)
        monitoring_publish "$publish_mode" error "$service" "Collector failed" 1 '{"collection_status":"unknown","error_code":"COLLECTION_FAILED"}'
        exit 1 ;;
esac
category=$(jq -er '.category' <<< "$details")
if [[ "$mode" == storage ]] && jq -e '.ha_config_observed_epoch_s != null' <<< "$details" >/dev/null; then
    event=$(output_build_event "$category" "$service" "Proxmox observation" 0 "$details") || exit 1
    output_publish_prepared "$event" || exit 1
    /usr/bin/python3 -I -B "$repo/jobs/monitoring-proxmox/collect.py" ack-ha         "$(jq -er '.ha_config_observed_epoch_s' <<< "$details")"
else
    monitoring_publish "$publish_mode" "$category" "$service" "Proxmox observation" 0 "$details"
fi
