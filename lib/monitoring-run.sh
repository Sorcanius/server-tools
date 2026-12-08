#!/usr/bin/env bash
# Common job entry point; invoked by component wrappers.
monitoring_run() {
    local name=$1 repo=/opt/server-tools rc details thresholds category
    local service="monitoring-$name"
    source "$repo/lib/output.sh"
    if output_ready; then
        :
    else
        rc=$?
        [[ "$rc" == 2 ]] && return 0
        echo "$service: output configuration unavailable" >&2
        return 1
    fi
    thresholds='{}'
    if [[ "$name" == memory || "$name" == filesystem ]]; then
        if ! thresholds=$(/usr/bin/python3 -I -B "$repo/lib/system-monitor-config.py" effective); then
            output_publish_event error "$service" "Invalid monitoring configuration" 1 '{"collection_status":"unknown","error_code":"CONFIG_INVALID_VALUE"}'
            return 1
        fi
    fi
    rc=0
    details=$(/usr/bin/python3 -I -B "$repo/lib/monitoring-collect.py" "$name" <<< "$thresholds") || rc=$?
    if (( rc != 0 )); then
        if (( rc == 2 )); then
            output_publish_event error "$service" "Invalid monitoring configuration" 1 '{"collection_status":"unknown","error_code":"CONFIG_INVALID_VALUE"}'
        else
            output_publish_event error "$service" "Collector failed" 1 '{"collection_status":"unknown","error_code":"COLLECTION_FAILED"}'
        fi
        return 1
    fi
    category=$(jq -er '.category' <<< "$details")
    output_publish_event "$category" "$service" "Monitoring observation" 0 "$details"
}
