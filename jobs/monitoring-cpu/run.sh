#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
repo=/opt/server-tools
source "$repo/lib/output.sh"
source /opt/server-tools/lib/monitoring-run.sh
publish_mode=scheduled
[[ "${SERVER_TOOLS_MANUAL_CHECK:-false}" != true ]] || publish_mode=manual
if output_ready; then
    :
else
    rc=$?
    [[ "$rc" == 2 && "$publish_mode" != manual ]] && exit 0
    echo "monitoring-cpu: output configuration unavailable" >&2
    exit 1
fi
if ! thresholds=$(/usr/bin/python3 -I -B "$repo/lib/system-monitor-config.py" effective); then
    monitoring_publish "$publish_mode" error monitoring-cpu "Invalid monitoring configuration" 1 '{"collection_status":"unknown","error_code":"CONFIG_INVALID_VALUE"}'
    exit 1
fi
if ! details=$(/usr/bin/python3 -I -B "$repo/jobs/monitoring-cpu/collect.py" <<< "$thresholds"); then
    monitoring_publish "$publish_mode" error monitoring-cpu "CPU collector failed" 1 '{"collection_status":"unknown","error_code":"COLLECTION_FAILED"}'
    exit 1
fi
category=$(jq -er '.category' <<< "$details")
monitoring_publish "$publish_mode" "$category" monitoring-cpu "CPU observation" 0 "$details"
