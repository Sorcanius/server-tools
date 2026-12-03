#!/usr/bin/env bash
if (( EUID == 0 )); then
    SERVER_TOOLS_MQTT_CONFIG=/etc/server-tools/credentials/mqtt.env
else
    SERVER_TOOLS_MQTT_CONFIG="${SERVER_TOOLS_MQTT_CONFIG:-/etc/server-tools/credentials/mqtt.env}"
fi

# Resolve the checkout from this library, not the caller's working directory.
_mqtt_repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P) || _mqtt_repo=
_mqtt_git_branch() {
    local branch
    [[ -n "$_mqtt_repo" ]] || return 1
    if branch=$(git -c safe.directory="$_mqtt_repo" -C "$_mqtt_repo" symbolic-ref --quiet --short HEAD 2>/dev/null); then
        printf '%s\n' "$branch"
        return 0
    fi
    # The installed checkout's Git metadata is intentionally root-only.
    [[ "$_mqtt_repo" == /opt/server-tools && $EUID != 0 ]] || return 1
    [[ -r /var/lib/server-tools/public/branch ]] || return 1
    IFS= read -r branch < /var/lib/server-tools/public/branch || return 1
    case "$branch" in main|testing|development) printf '%s\n' "$branch";; *) return 1;; esac
}

_mqtt_loaded=0
mqtt_load_config() {
    (( _mqtt_loaded == 1 )) && return 0
    local values key value
    local config_gid
    config_gid=$(getent group server-tools | cut -d: -f3) || return 1
    [[ "$config_gid" =~ ^[0-9]+$ ]] || return 1
    values=$(/usr/bin/python3 -I -B "$_mqtt_repo/lib/config.py" read-credentials \
        --defaults "$_mqtt_repo/config/mqtt.env.example" \
        --local "$SERVER_TOOLS_MQTT_CONFIG" --gid "$config_gid" --mode 640) || return 1
    for key in MQTT_HOST MQTT_PORT MQTT_USER MQTT_PASSWORD MQTT_NEW_ENABLED; do
        value=$(jq -er --arg key "$key" '.[$key] | strings' <<< "$values") || return 1
        printf -v "$key" '%s' "$value"
    done
    [[ "$MQTT_PORT" =~ ^[1-9][0-9]{0,4}$ ]] && (( MQTT_PORT <= 65535 )) || {
        echo 'server-tools mqtt: CONFIG_INVALID_VALUE MQTT_PORT' >&2; return 1;
    }
    case "${MQTT_NEW_ENABLED,,}" in 1|0|true|false|yes|no|on|off|enabled|disabled) ;; *)
        echo 'server-tools mqtt: CONFIG_INVALID_VALUE MQTT_NEW_ENABLED' >&2; return 1;; esac
    _mqtt_loaded=1
}

_mqtt_bool_true() {
    case "${1,,}" in 1|true|yes|on|enabled) return 0 ;; *) return 1 ;; esac
}

_mqtt_configured_host() {
    [[ -n "$1" && "$1" != EDIT_ME ]]
}

_mqtt_pub() {
    local host=$1 port=$2 user=$3 password=$4 qos=$5 topic=$6 payload=$7
    local args=(-h "$host" -p "$port" -q "$qos" -t "$topic" -m "$payload")
    [[ -z "$user" || "$user" == EDIT_ME ]] || args+=(-u "$user")
    [[ -z "$password" || "$password" == EDIT_ME ]] || args+=(-P "$password")
    if ! mosquitto_pub "${args[@]}"; then
        echo "server-tools mqtt: publish failed topic=$topic" >&2
        return 1
    fi
}

_mqtt_primary_ip() {
    hostname -I 2>/dev/null | awk '{print $1}'
}

_mqtt_primary_mac() {
    local iface
    iface=$(ip route show default 2>/dev/null | awk 'NR==1 {for(i=1;i<=NF;i++) if($i=="dev") {print $(i+1); exit}}')
    [[ -n "$iface" && -r "/sys/class/net/$iface/address" ]] && cat "/sys/class/net/$iface/address" || true
}

# Cache only static system fields for high-volume producers. Event timestamps
# and identifiers are generated separately for every event.
mqtt_system_snapshot() {
    local ip mac os
    ip=$(_mqtt_primary_ip) || ip=""
    mac=$(_mqtt_primary_mac) || mac=""
    os=$(awk -F= '$1=="PRETTY_NAME" {gsub(/^"|"$/,"",$2); print $2; exit}' /etc/os-release 2>/dev/null || true)
    jq -cn --arg hostname "$(hostname)" \
        --arg fqdn "$(hostname -f 2>/dev/null || hostname)" \
        --arg user "$(id -un)" --arg ip "$ip" --arg mac "$mac" \
        --arg os "$os" --arg kernel "$(uname -r)" --arg arch "$(uname -m)" \
        '{hostname:$hostname,fqdn:$fqdn,user:$user,ip:(if $ip=="" then null else $ip end),mac:(if $mac=="" then null else $mac end),os:(if $os=="" then null else $os end),kernel:$kernel,arch:$arch}'
}

# The explicit allowlists below are the versioned database contract.
# Adding a field to details alone does not add a database column.
mqtt_build_event() {
    local category=$1 service=$2 message=$3 exit_code=$4
    local details_json=$5 system_json ts_utc ts_local event_id hostname_short git_branch
    case "$category" in critical|error|warning|success|heartbeat|info|unknown|debug) ;; *) return 1 ;; esac
    [[ "$service" =~ ^[a-z][a-z0-9-]{0,62}$ ]] || return 1
    [[ "$exit_code" =~ ^(0|[1-9][0-9]*)$ ]] || return 1
    system_json=${MQTT_STATIC_SYSTEM:-}
    if [[ -z "$system_json" ]]; then
        system_json=$(mqtt_system_snapshot) || return 1
    fi
    hostname_short=${MQTT_STATIC_HOSTNAME:-}
    if [[ -z "$hostname_short" ]]; then
        hostname_short=$(jq -er '.hostname' <<< "$system_json") || return 1
    fi
    git_branch=$(_mqtt_git_branch) || git_branch=""
    ts_utc=$(date -u --iso-8601=seconds)
    ts_local=$(date --iso-8601=seconds)
    event_id="${hostname_short}-$(date +%s%N)-${BASHPID}-$RANDOM"
    jq -cen --argjson details "$details_json" --argjson system "$system_json" \
        --arg event_id "$event_id" --arg git_branch "$git_branch" --arg timestamp_utc "$ts_utc" \
        --arg timestamp_local "$ts_local" --arg timezone_offset "$(date +%:z)" \
        --arg service "$service" --arg category "$category" --arg message "$message" \
        --argjson exit_code "$exit_code" '
        def select_keys($keys): with_entries(select(.key as $k | $keys | index($k) != null));
        def prefix($p): with_entries(.key |= ($p + .));
        def db_keys($s):
            if $s == "heartbeat" then ["uptime_seconds","server_tools_commit","interval_seconds"]
            elif $s == "pv-forecast" then ["forecast_id","generated_at_utc","forecast_date","provider","model_version","intervals","energy_wh","peak_w","peak_start_utc","complete_day","error_code","config_parameter","config_file","config_line","expected","action"]
            elif $s == "server-tools-launcher" then ["error_code","config_parameter","config_file","config_line","expected","action","stage","recovered_error_code"]
            elif $s == "debian-update" then ["updated","step","error"]
            elif $s == "mount-check" then ["repaired","failed","legacy_status","checked","reason"]
            elif $s == "project-zomboid" then ["available_version","installed_version","mod_check","mod_result","reasons","update_type","error"]
            elif $s == "pi-usb-disk-check" then ["disk_serial","disk_model","disk_index","disk_count","step","step_name","step_count","mode","event_type","step_status","result","elapsed_seconds","progress_percent","estimated_total_seconds","eta_seconds","offset_bytes","total_bytes","rate_bytes_per_second","phase","result_grade","smart_health","reallocated","pending","uncorrectable","crc_errors","final_long_exit_code","destructive_test","information","log_path","success_count","failed_count","legacy_queue","previous_marker","initial_long_exit_code","progress_interval_seconds","disconnect_grace_seconds","chunk_mib","smart_restart_count","max_smart_restarts"]
            elif $s == "pihole-dns2mqtt" then ["timestamp","request_id","client","client_id","client_ip","client_mac","domain","query_type","target"]
            else [] end;
        if ($details | type) != "object" then error("details must be an object") else
        {schema_version:2,event_id:$event_id,
         system:($system + {git_branch:(if $git_branch=="" then null else $git_branch end),timestamp_utc:$timestamp_utc,timestamp_local:$timestamp_local,timezone_offset:$timezone_offset}),
         service:{name:$service},
         details:($details + {category:$category,message:$message,exit_code:$exit_code})}
        | . + {db: (
            {db_schema_version:1,schema_version:.schema_version,event_id:.event_id}
            + (.system | select_keys(["hostname","fqdn","user","timestamp_utc","timestamp_local","timezone_offset","ip","mac","os","kernel","arch","git_branch"]) | prefix("system_"))
            + {service_name:.service.name}
            + (.details | select_keys(["category","message","exit_code"] + db_keys($service)) | prefix("details_"))
        )} end'
}

# Stable component names are independent of their repository directory.
mqtt_topic() {
    local service=$1 category=$2 fqdn=$3
    [[ "$service" =~ ^[a-z][a-z0-9-]{0,62}$ ]] || return 1
    case "$category" in critical|error|warning|success|heartbeat|info|unknown|debug) ;; *) return 1 ;; esac
    [[ "$fqdn" =~ ^[A-Za-z0-9._-]+$ ]] || return 1
    printf 'home/device/server-tools/%s/%s/%s\n' "$service" "$category" "$fqdn"
}

# Strict delivery result for queue-based producers; the already generated
# payload is replayed without changing event_id or event timestamps.
mqtt_publish_prepared() {
    mqtt_load_config || return 1
    _mqtt_bool_true "$MQTT_NEW_ENABLED" || return 1
    _mqtt_configured_host "$MQTT_HOST" || return 1
    local payload=$1 topic parts service category fqdn
    parts=$(jq -er 'select(.schema_version == 2 and (.db | type) == "object") |
        [.service.name, .details.category, .system.fqdn] |
        select(all(.[]; type == "string" and length > 0)) | @tsv' <<< "$payload") || return 1
    IFS=$'\t' read -r service category fqdn <<< "$parts" || return 1
    topic=$(mqtt_topic "$service" "$category" "$fqdn") || return 1
    _mqtt_pub "$MQTT_HOST" "$MQTT_PORT" "$MQTT_USER" "$MQTT_PASSWORD" 1 "$topic" "$payload"
}

# Scheduled jobs retain best-effort MQTT delivery; a broker outage must not
# turn a successful OS update or mount repair into a failed job.
mqtt_publish_event() {
    mqtt_load_config || return 1
    _mqtt_bool_true "$MQTT_NEW_ENABLED" || return 0
    _mqtt_configured_host "$MQTT_HOST" || return 0
    local payload details="${5:-}"
    [[ -n "$details" ]] || details='{}'
    payload=$(mqtt_build_event "$1" "$2" "$3" "${4:-0}" "$details") || return 1
    mqtt_publish_prepared "$payload" || true
}
