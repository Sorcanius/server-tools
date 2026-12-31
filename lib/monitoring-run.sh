#!/usr/bin/env bash
# Common job entry point; invoked by component wrappers.
monitoring_run() {
    local name=$1 mode=${2:-scheduled} repo=/opt/server-tools rc details thresholds category
    local service="monitoring-$name"
    [[ "${SERVER_TOOLS_MANUAL_CHECK:-false}" != true ]] || mode=manual
    source "$repo/lib/output.sh"
    if output_ready; then
        :
    else
        rc=$?
        [[ "$rc" == 2 && "$mode" != manual ]] && return 0
        echo "$service: output configuration unavailable" >&2
        return 1
    fi
    thresholds='{}'
    if [[ "$name" == memory || "$name" == filesystem ]]; then
        if ! thresholds=$(/usr/bin/python3 -I -B "$repo/lib/system-monitor-config.py" effective); then
            monitoring_publish "$mode" error "$service" "Invalid monitoring configuration" 1 '{"collection_status":"unknown","error_code":"CONFIG_INVALID_VALUE"}'
            return 1
        fi
    fi
    rc=0
    if [[ "$name" == io ]]; then export SERVER_TOOLS_COLLECT_IO_EVENTS=1; fi
    if [[ "$name" == smart ]]; then export SERVER_TOOLS_COLLECT_SMART_INVENTORY=1; fi
    details=$(/usr/bin/python3 -I -B "$repo/lib/monitoring-collect.py" "$name" <<< "$thresholds") || rc=$?
    if (( rc != 0 )); then
        if (( rc == 2 )); then
            monitoring_publish "$mode" error "$service" "Invalid monitoring configuration" 1 '{"collection_status":"unknown","error_code":"CONFIG_INVALID_VALUE"}'
        else
            monitoring_publish "$mode" error "$service" "Collector failed" 1 '{"collection_status":"unknown","error_code":"COLLECTION_FAILED"}'
        fi
        return 1
    fi
    if [[ "$name" == smart && "$mode" != manual ]]; then
        # The plan normally prevents this run; also guard a concurrent edit
        # between the scheduler's launch validation and the collector read.
        category=$(jq -er 'if .collection_status == "not_configured" then "skip" else .category end' <<< "$details")
        [[ "$category" != skip ]] || return 0
    else
        category=$(jq -er '.category' <<< "$details")
    fi
    if [[ "$name" == io ]] && jq -e '._io_checkpoint != null' <<< "$details" >/dev/null; then
        local checkpoint payload event
        checkpoint=$(jq -c '._io_checkpoint' <<< "$details") || return 1
        payload=$(jq -c 'del(._io_checkpoint)' <<< "$details") || return 1
        event=$(output_build_event "$category" "$service" "Monitoring observation" 0 "$payload") || return 1
        # Advance only after a real broker acknowledgement. A retry preserves
        # each kernel event's ID and observed time even if a new envelope is made.
        output_publish_prepared "$event" || return 1
        /usr/bin/python3 -I -B "$repo/lib/monitoring-collect.py" io-ack <<< "$checkpoint"
    else
        monitoring_publish "$mode" "$category" "$service" "Monitoring observation" 0 "$details"
    fi
}


# Manual publication requires the broker acknowledgement; otherwise the caller
# cannot know whether an explicit empty observation was actually sent.
monitoring_publish() {
    local mode=$1 event
    shift
    if [[ "$mode" == manual ]]; then
        event=$(output_build_event "$@") || return 1
        output_publish_prepared "$event"
    else
        output_publish_event "$@"
    fi
}
