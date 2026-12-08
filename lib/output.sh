#!/usr/bin/env bash
# Stable job-facing output API. MQTT is the only backend in this stage.
# Keep the existing implementation and legacy callers intact.
_output_lib=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P) || return 1
source "$_output_lib/mqtt.sh" || return 1

# Return 0 when ready, 2 when explicitly disabled, 1 on configuration error.
output_ready() {
    [[ -r "$SERVER_TOOLS_MQTT_CONFIG" ]] || return 1
    mqtt_load_config || return 1
    _mqtt_bool_true "$MQTT_NEW_ENABLED" || return 2
    _mqtt_configured_host "$MQTT_HOST" || return 1
}

# category, service, message, exit_code, details JSON
output_build_event() {
    mqtt_build_event "$@"
}

# Strict delivery result; preserve prepared event identity on retry.
output_publish_prepared() {
    mqtt_publish_prepared "$@"
}

# Best-effort scheduled-job delivery, matching the existing MQTT API.
output_publish_event() {
    mqtt_publish_event "$@"
}
