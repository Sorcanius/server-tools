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
[[ -f /usr/bin/pvesh && -d /etc/pve ]] || exit 0
source "$repo/lib/output.sh"
if output_ready; then :; else
    rc=$?
    [[ "$rc" == 2 ]] && exit 0
    echo "$service: output configuration unavailable" >&2
    exit 1
fi
rc=0
details=$(/usr/bin/python3 -I -B "$repo/jobs/monitoring-proxmox/collect.py" "$mode") || rc=$?
case "$rc" in
    0) ;;
    3) exit 0 ;;
    2)
        output_publish_event error "$service" "Invalid monitoring configuration" 1 '{"collection_status":"unknown","error_code":"CONFIG_INVALID_VALUE"}'
        exit 1 ;;
    *)
        output_publish_event error "$service" "Collector failed" 1 '{"collection_status":"unknown","error_code":"COLLECTION_FAILED"}'
        exit 1 ;;
esac
category=$(jq -er '.category' <<< "$details")
output_publish_event "$category" "$service" "Proxmox observation" 0 "$details"
