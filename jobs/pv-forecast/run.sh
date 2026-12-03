#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
repo=/opt/server-tools
source "$repo/lib/mqtt.sh"
[[ -r "$SERVER_TOOLS_MQTT_CONFIG" ]] || { echo "pv-forecast: MQTT config not readable" >&2; exit 1; }
mqtt_load_config
_mqtt_bool_true "$MQTT_NEW_ENABLED" || exit 0
_mqtt_configured_host "$MQTT_HOST" || { echo "pv-forecast: MQTT host not configured" >&2; exit 1; }
if output=$(/usr/bin/python3 -I -B "$repo/jobs/pv-forecast/forecast.py" forecast); then
    MQTT_STATIC_SYSTEM=$(mqtt_system_snapshot)
    MQTT_STATIC_HOSTNAME=$(jq -er '.hostname' <<< "$MQTT_STATIC_SYSTEM")
    while IFS= read -r details; do
        payload=$(mqtt_build_event info pv-forecast "PV generation forecast" 0 "$details")
        mqtt_publish_prepared "$payload" || exit 1
    done <<< "$output"
else
    echo "pv-forecast: forecast aborted" >&2
    if jq -e 'type == "object" and (.error_code | type == "string")' <<< "$output" >/dev/null 2>&1; then
        mqtt_publish_event error pv-forecast "PV forecast aborted" 1 "$output" || true
    fi
    exit 1
fi
