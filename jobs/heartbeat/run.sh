#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
source /opt/server-tools/lib/mqtt.sh

[[ -r "$SERVER_TOOLS_MQTT_CONFIG" ]] || { echo "heartbeat: MQTT configuration not readable" >&2; exit 1; }
mqtt_load_config
_mqtt_bool_true "$MQTT_NEW_ENABLED" || { echo "heartbeat: new MQTT disabled"; exit 0; }
_mqtt_configured_host "$MQTT_HOST" || { echo "heartbeat: MQTT host not configured" >&2; exit 1; }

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
mqtt_publish_event heartbeat heartbeat "System online" 0 "$details"
