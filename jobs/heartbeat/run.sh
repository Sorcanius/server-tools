#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
source /opt/server-tools/lib/output.sh

source /opt/server-tools/lib/monitoring-run.sh
publish_mode=scheduled
[[ "${SERVER_TOOLS_MANUAL_CHECK:-false}" != true ]] || publish_mode=manual
if output_ready; then
    :
else
    rc=$?
    if [[ "$rc" == 2 && "$publish_mode" != manual ]]; then
        echo "heartbeat: output disabled"
        exit 0
    fi
    echo "heartbeat: output configuration unavailable" >&2
    exit 1
fi

uptime_seconds=$(awk '{printf "%.0f", int($1)}' /proc/uptime)
revision=$(cat /var/lib/server-tools/public/revision)
[[ "$revision" =~ ^[0-9a-f]{40,64}$ ]] || { echo "heartbeat: invalid revision" >&2; exit 1; }
# The scheduler supplies the effective nominal interval. A manual run or
# an irregular cron schedule has no reliably known fixed interval.
interval_s="${SERVER_TOOLS_JOB_INTERVAL_SECONDS:-null}"
if [[ "$interval_s" != null ]]; then
    [[ "$interval_s" =~ ^[1-9][0-9]{0,4}$ ]] && (( interval_s <= 86400 )) || interval_s=null
fi
details=$(jq -cn --argjson uptime "$uptime_seconds" --arg revision "$revision" --argjson interval "$interval_s" '{uptime_seconds:$uptime,server_tools_commit:$revision,interval_seconds:$interval}')
monitoring_publish "$publish_mode" heartbeat heartbeat "System online" 0 "$details"
