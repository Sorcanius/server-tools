#!/usr/bin/env bash
if (( EUID == 0 )); then
    SERVER_TOOLS_MQTT_CONFIG=/etc/server-tools/credentials/mqtt.env
else
    SERVER_TOOLS_MQTT_CONFIG="${SERVER_TOOLS_MQTT_CONFIG:-/etc/server-tools/credentials/mqtt.env}"
fi

# Resolve the checkout from this library, not the caller's working directory.
_mqtt_repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P) || _mqtt_repo=
source "$_mqtt_repo/lib/device-id.sh"

_mqtt_device_id() {
    if (( EUID == 0 )); then
        _device_id_read /etc/server-tools/device-id
    else
        _device_id_read /var/lib/server-tools/public/device-id
    fi
}
# Installed non-root senders cannot read .git (by design).
# Read the actual checked-out branch from root-published metadata, never
# the requested branch or a guessed default from sync.conf.
_mqtt_read_branch_file() {
    local branch file=$1
    [[ -f "$file" && ! -L "$file" && -r "$file" ]] || return 1
    IFS= read -r branch < "$file" || return 1
    case "$branch" in main|testing|development) printf '%s\n' "$branch";; *) return 1;; esac
}
_mqtt_git_branch() {
    [[ -n "$_mqtt_repo" ]] || return 1
    if [[ "$_mqtt_repo" == /opt/server-tools && $EUID != 0 ]]; then
        _mqtt_read_branch_file /var/lib/server-tools/public/branch
        return
    fi
    # Do not accidentally resolve the branch of an enclosing Git repository.
    [[ -e "$_mqtt_repo/.git" ]] || return 1
    git -c safe.directory="$_mqtt_repo" -C "$_mqtt_repo" symbolic-ref --quiet --short HEAD 2>/dev/null
}

_mqtt_loaded=0
mqtt_load_config() {
    (( _mqtt_loaded == 1 )) && return 0
    local values group_entry config_gid
    local -a fields
    group_entry=$(getent group server-tools) || return 1
    IFS=: read -r _ _ config_gid _ <<< "$group_entry" || return 1
    [[ "$config_gid" =~ ^[0-9]+$ ]] || return 1
    values=$(/usr/bin/python3 -I -B -S "$_mqtt_repo/lib/config.py" read-credentials \
        --defaults "$_mqtt_repo/config/mqtt.env.example" \
        --local "$SERVER_TOOLS_MQTT_CONFIG" --gid "$config_gid" --mode 640) || return 1
    # The secure config parser supplies literal strings. A single projection
    # preserves empty values, spaces, tabs and shell metacharacters without eval.
    # Reject line delimiters and NUL before using line-oriented Bash reads.
    # The sentinel prevents command substitution stripping a final empty field.
    values=$(jq -ers '
        if length == 1 then .[0] else error("Invalid MQTT configuration") end
        | [.MQTT_HOST, .MQTT_PORT, .MQTT_USER, .MQTT_PASSWORD, .MQTT_NEW_ENABLED]
        | if all(.[]; if type == "string" then
                          (explode | all(.[]; . != 0 and . != 10 and . != 13))
                      else false end)
          then .[], "END"
          else error("Invalid MQTT configuration fields") end' <<< "$values") || return 1
    mapfile -t fields <<< "$values"
    [[ ${#fields[@]} == 6 && ${fields[5]} == END ]] || return 1
    MQTT_HOST=${fields[0]} MQTT_PORT=${fields[1]} MQTT_USER=${fields[2]}
    MQTT_PASSWORD=${fields[3]} MQTT_NEW_ENABLED=${fields[4]}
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
    local args=(-h "$host" -p "$port" -q "$qos" -t "$topic" -s)
    [[ -z "$user" || "$user" == EDIT_ME ]] || args+=(-u "$user")
    [[ -z "$password" || "$password" == EDIT_ME ]] || args+=(-P "$password")
    if ! printf '%s' "$payload" | mosquitto_pub "${args[@]}"; then
        echo "server-tools mqtt: publish failed topic=$topic" >&2
        return 1
    fi
}

_mqtt_primary_ip() {
    local addresses first
    addresses=$(hostname -I 2>/dev/null) || return 1
    IFS=$' \t' read -r first _ <<< "$addresses"
    printf '%s\n' "$first"
}

_mqtt_primary_mac() {
    local routes iface mac i
    local -a fields
    routes=$(ip route show default 2>/dev/null) || return 0
    IFS=$' \t' read -r -a fields <<< "$routes"
    for ((i=0; i+1<${#fields[@]}; i++)); do
        if [[ ${fields[i]} == dev ]]; then
            iface=${fields[i+1]}
            if [[ -n "$iface" && -r "/sys/class/net/$iface/address" ]]; then
                IFS= read -r mac < "/sys/class/net/$iface/address" && printf '%s\n' "$mac"
            fi
            return 0
        fi
    done
    return 0
}

# Cache only static system fields for high-volume producers. Event timestamps
# and identifiers are generated separately for every event.
mqtt_system_snapshot() {
    local ip mac os='' key value rest host fqdn kernel='' arch='' kernel_arch
    ip=$(_mqtt_primary_ip) || ip=""
    mac=$(_mqtt_primary_mac) || mac=""
    # Read as data (never source os-release), matching the old first-field
    # extraction and quote stripping.
    if [[ -r /etc/os-release ]]; then
        while IFS='=' read -r key value rest || [[ -n "$key" ]]; do
            if [[ "$key" == PRETTY_NAME ]]; then
                os=${value#\"}
                os=${os%\"}
                break
            fi
        done < /etc/os-release
    fi
    host=$(hostname) || host=""
    fqdn=$(hostname -f 2>/dev/null) || fqdn=$host
    # uname -rm emits release, then machine. Split at the final space.
    kernel_arch=$(uname -rm) || kernel_arch=""
    if [[ "$kernel_arch" == *' '* ]]; then
        kernel=${kernel_arch% *}
        arch=${kernel_arch##* }
    fi
    jq -cn --arg hostname "$host" \
        --arg fqdn "$fqdn" \
        --arg user "$(id -un)" --arg ip "$ip" --arg mac "$mac" \
        --arg os "$os" --arg kernel "$kernel" --arg arch "$arch" \
        '{hostname:$hostname,fqdn:$fqdn,user:$user,ip:(if $ip=="" then null else $ip end),mac:(if $mac=="" then null else $mac end),os:(if $os=="" then null else $os end),kernel:$kernel,arch:$arch}'
}

# Explicit source-detail -> SQL-column mapping. No structural prefixes.
# Keep the mapping injective and disjoint from the common columns.
_mqtt_db_filter='
    def db_fields($s):
        if $s == "config-snapshot" then {"snapshot_version":"snapshot_version","snapshot_status":"snapshot_status","snapshot_hash":"snapshot_hash","cron_timezone":"cron_timezone","git_commit":"git_commit","snapshot_interval_s":"snapshot_interval_s","snapshot_offset_s":"snapshot_offset_s","groups":"groups","jobs":"jobs","services":"services","paths":"paths"}
        elif $s == "job-run" then {"run_status":"run_status","started_at":"started_at","finished_at":"finished_at","duration_s":"duration_s","timeout_s":"timeout_s","expected_duration_s":"expected_duration_s","reason":"reason"}
        elif $s == "heartbeat" then {"uptime_seconds":"uptime_s","server_tools_commit":"git_commit","interval_seconds":"interval_s"}
        elif $s == "monitoring-cpu" then {"scope":"scope","boot_id":"boot_id","cpu_capacity_cores":"cpu_capacity_cores","sample_duration_s":"sample_duration_s","cpu_usage_percent":"cpu_usage_pct","cpu_iowait_percent":"cpu_iowait_pct","cpu_steal_percent":"cpu_steal_pct","load_1m":"load_1m","load_5m":"load_5m","load_15m":"load_15m","cpu_ticks":"cpu_ticks","cpu_usage_usec":"cpu_usage_usec","cpu_psi":"cpu_psi","collection_status":"collection_status","interval_seconds":"interval_s","violations":"violations","error_code":"error_code"}
        elif $s == "monitoring-memory" then {"scope":"scope","boot_id":"boot_id","collection_status":"collection_status","interval_seconds":"interval_s","violations":"violations","error_code":"error_code","ram_total_bytes":"ram_total_bytes","ram_available_bytes":"ram_available_bytes","ram_used_bytes":"ram_used_bytes","ram_free_bytes":"ram_free_bytes","ram_cache_bytes":"ram_cache_bytes","ram_buffer_bytes":"ram_buffer_bytes","ram_current_bytes":"ram_current_bytes","swap_total_bytes":"swap_total_bytes","swap_used_bytes":"swap_used_bytes","swap_in_pages":"swap_in_pages","swap_out_pages":"swap_out_pages","oom_kill_count":"oom_kill_count","memory_psi":"memory_psi","memory_method":"memory_method","ram_capacity_source":"ram_capacity_source","swap_capacity_source":"swap_capacity_source"}
        elif $s == "monitoring-io" then {"scope":"scope","boot_id":"boot_id","collection_status":"collection_status","interval_seconds":"interval_s","violations":"violations","error_code":"error_code","interfaces":"interfaces","block_io":"block_io","io_psi":"io_psi","io_event_status":"io_event_status","io_event_reason":"io_event_reason","io_events":"io_events","io_active_faults":"io_active_faults","io_active_fault_status":"io_active_fault_status"}
        elif $s == "monitoring-filesystem" then {"scope":"scope","boot_id":"boot_id","collection_status":"collection_status","interval_seconds":"interval_s","violations":"violations","error_code":"error_code","filesystems":"filesystems"}
        elif $s == "monitoring-paths" then {"scope":"scope","boot_id":"boot_id","collection_status":"collection_status","interval_seconds":"interval_s","violations":"violations","error_code":"error_code","paths":"paths"}
        elif $s == "monitoring-services" then {"scope":"scope","boot_id":"boot_id","collection_status":"collection_status","interval_seconds":"interval_s","violations":"violations","error_code":"error_code","services":"services"}
        elif $s == "monitoring-system" then {"scope":"scope","boot_id":"boot_id","collection_status":"collection_status","interval_seconds":"interval_s","violations":"violations","error_code":"error_code","systemd_state":"systemd_state","failed_units":"failed_units","failed_unit_names":"failed_unit_names","time_synchronized":"time_synchronized","reboot_required":"reboot_required","uptime_s":"uptime_s","reboot_evidence":"reboot_evidence"}
        elif $s == "monitoring-raid" then {"scope":"scope","boot_id":"boot_id","collection_status":"collection_status","interval_seconds":"interval_s","violations":"violations","error_code":"error_code","arrays":"arrays"}
        elif $s == "monitoring-smart" then {"scope":"scope","boot_id":"boot_id","collection_status":"collection_status","interval_seconds":"interval_s","violations":"violations","error_code":"error_code","disks":"disks","smart_inventory_status":"smart_inventory_status"}
        elif $s == "monitoring-inventory" then {"scope":"scope","boot_id":"boot_id","collection_status":"collection_status","interval_seconds":"interval_s","violations":"violations","error_code":"error_code","cpu_model":"cpu_model","logical_cpus":"logical_cpus","page_size_bytes":"page_size_bytes","virtualization":"virtualization","hardware_model":"hardware_model","launcher":"launcher","smart_inventory":"smart_inventory"}
        elif $s == "monitoring-proxmox" then {"scope":"scope","cluster_id":"cluster_id","cluster_name":"cluster_name","quorate":"quorate","collection_status":"collection_status","interval_seconds":"interval_s","violations":"violations","error_code":"error_code","component_status":"component_status","nodes":"nodes","guests":"guests","ha":"ha","tasks":"tasks","tasks_truncated":"tasks_truncated","ceph":"ceph"}
        elif $s == "monitoring-proxmox-storage" then {"scope":"scope","cluster_id":"cluster_id","cluster_name":"cluster_name","quorate":"quorate","collection_status":"collection_status","interval_seconds":"interval_s","violations":"violations","error_code":"error_code","component_status":"component_status","storages":"storages","backup_jobs":"backup_jobs","replication":"replication","ha_configuration":"ha_configuration","ha_config_observed_epoch_s":"ha_config_observed_epoch_s"}
        elif $s == "pv-forecast" then {"forecast_id":"forecast_id","generated_at_utc":"generated_at_utc","forecast_date":"forecast_date","provider":"provider","model_version":"model_version","intervals":"intervals","energy_wh":"energy_wh","peak_w":"peak_w","peak_start_utc":"peak_start_utc","complete_day":"complete_day","error_code":"error_code","config_parameter":"config_parameter","config_file":"config_file","config_line":"config_line","expected":"expected","action":"action"}
        elif $s == "server-tools-launcher" then {"error_code":"error_code","config_parameter":"config_parameter","config_file":"config_file","config_line":"config_line","expected":"expected","action":"action","stage":"stage","recovered_error_code":"recovered_error_code"}
        elif $s == "debian-update" then {"updated":"updated","step":"step","error":"error"}
        elif $s == "mount-check" then {"repaired":"repaired","failed":"failed","legacy_status":"legacy_status","checked":"checked","reason":"reason"}
        elif $s == "project-zomboid" then {"available_version":"available_version","installed_version":"installed_version","mod_check":"mod_check","mod_result":"mod_result","reasons":"reasons","update_type":"update_type","error":"error"}
        elif $s == "pi-usb-disk-check" then {"disk_serial":"disk_serial","disk_model":"disk_model","disk_index":"disk_index","disk_count":"disk_count","step":"step","step_name":"step_name","step_count":"step_count","mode":"mode","event_type":"event_type","step_status":"step_status","result":"result","elapsed_seconds":"elapsed_s","progress_percent":"progress_pct","estimated_total_seconds":"estimated_total_s","eta_seconds":"eta_s","offset_bytes":"offset_bytes","total_bytes":"total_bytes","rate_bytes_per_second":"rate_bytes_s","phase":"phase","result_grade":"result_grade","smart_health":"smart_health","reallocated":"reallocated","pending":"pending","uncorrectable":"uncorrectable","crc_errors":"crc_errors","final_long_exit_code":"final_long_exit_code","destructive_test":"destructive_test","information":"information","log_path":"log_path","success_count":"success_count","failed_count":"failed_count","legacy_queue":"legacy_queue","previous_marker":"previous_marker","initial_long_exit_code":"initial_long_exit_code","progress_interval_seconds":"progress_interval_s","disconnect_grace_seconds":"disconnect_grace_s","chunk_mib":"chunk_mib","smart_restart_count":"smart_restart_count","max_smart_restarts":"max_smart_restarts"}
        elif $s == "pihole-dns2mqtt" then {"timestamp":"query_timestamp","request_id":"request_id","client":"client","client_id":"client_id","client_ip":"client_ip","client_mac":"client_mac","domain":"domain","query_type":"query_type","target":"target"}
        else {} end;
    # Validate the actual calendar date as well as the UTC timestamp format.
    # Do not let a parser normalize impossible dates into a different day.
    def valid_utc_time:
        if type != "string" then false
        else
            (capture("\\A(?<y>[0-9]{4})-(?<m>0[1-9]|1[0-2])-(?<d>0[1-9]|[12][0-9]|3[01])T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](?:Z|\\+00:00)\\z")
             | map_values(tonumber)
             | . as $date
             | (if .m == 2 then
                    if (.y % 400 == 0 or (.y % 4 == 0 and .y % 100 != 0)) then 29 else 28 end
                elif (.m == 4 or .m == 6 or .m == 9 or .m == 11) then 30 else 31 end) as $days
             | ($date.y >= 1 and $date.d <= $days)) // false
        end;
    def require_event_time:
        if (.db.time | valid_utc_time) and (.db.time == .system.timestamp_utc)
        then .
        else error("INVALID_EVENT_TIME: db.time must equal a valid UTC creation timestamp")
        end;
    def valid_device_id:
        if type == "string" then test("\\A[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\\z") else false end;
    def require_v3:
        if (.db | has("device_id")) and (.system | has("device_id")) and
           (.db.device_id == .system.device_id) and
           ((.db.device_id | valid_device_id) or
            (.db.device_id == null and .service.name == "server-tools-launcher")) and
           all(.db[]; type != "array" and type != "object")
        then .
        else error("INVALID_DB_V3: missing or invalid device_id or non-scalar DB field") end;
    def project_db($version):
        . as $event
        | ({db_version:$version,event_id:.event_id,time:.system.timestamp_utc,
           hostname:.system.hostname,fqdn:.system.fqdn,username:.system.user,
           ip:.system.ip,mac:.system.mac,os:.system.os,kernel:.system.kernel,
           arch:.system.arch,git_branch:.system.git_branch,
           timezone_offset:.system.timezone_offset,
           category:.details.category,message:.details.message,exit_code:.details.exit_code}
           + (if $version == 3 then {device_id:.system.device_id} else {} end)) as $common
        | db_fields(.service.name) as $mapping
        | ($mapping | to_entries | map(.value)) as $columns
        | if (($columns | unique | length) != ($columns | length)
              or any($columns[]; . as $key | $common | has($key)))
          then error("MQTT field mapping collision")
          else
            ($event.details | with_entries(select(.key as $key | $mapping | has($key)) | .key = $mapping[.key])) as $specific
            | $event + {db:($common + $specific)}
            # V3: serialize every explicitly allowed complex value exactly once.
            # Preserve the old V2 projection for replay of V1 envelopes.
            | if $version == 3 then
                .db |= map_values(if type == "array" or type == "object" then tojson else . end)
              elif .service.name == "pv-forecast" and (.db.intervals | type) == "array"
              then .db.intervals |= tojson
              else . end
          end;
'

# Adding a field to details alone does not add a field to db.
mqtt_build_event() {
    local category=$1 service=$2 message=$3 exit_code=$4
    local details_json=$5 system_json ts_utc ts_local clock stamp epoch timezone_offset git_branch device_id
    case "$category" in critical|error|warning|success|heartbeat|info|unknown|debug) ;; *) return 1 ;; esac
    [[ "$service" =~ ^[a-z][a-z0-9-]{0,62}$ ]] || return 1
    [[ "$exit_code" =~ ^(0|[1-9][0-9]*)$ ]] || return 1
    system_json=${MQTT_STATIC_SYSTEM:-}
    if [[ -z "$system_json" ]]; then
        system_json=$(mqtt_system_snapshot) || return 1
    fi
    git_branch=$(_mqtt_git_branch) || git_branch=""
    # Framework diagnostics can occur before initialization or on ID failure.
    # All normal newly created events require a valid installation identity.
    if ! device_id=$(_mqtt_device_id); then
        if [[ "$service" != server-tools-launcher ]]; then
            echo "server-tools mqtt: DEVICE_ID_UNAVAILABLE" >&2
            return 1
        fi
        device_id=""
    fi
    # Capture local time and the nanosecond event-id component from the same
    # clock reading. Convert that exact epoch to UTC with Bash's time formatter.
    clock=$(date '+%s%N %Y-%m-%dT%H:%M:%S%:z') || return 1
    IFS=' ' read -r stamp ts_local <<< "$clock" || return 1
    [[ "$stamp" =~ ^-?[0-9]{10,}$ && "$ts_local" =~ [+-][0-9]{2}:[0-9]{2}$ ]] || return 1
    epoch=${stamp:0:-9}
    timezone_offset=${ts_local: -6}
    # Bash reserves -1 and -2 for special times; retain exact conversion for
    # those exceptional (pre-epoch) clock values as well.
    if [[ "$epoch" == -1 || "$epoch" == -2 ]]; then
        ts_utc=$(date -u -d "@$epoch" --iso-8601=seconds) || return 1
    else
        TZ=UTC0 printf -v ts_utc '%(%Y-%m-%dT%H:%M:%S)T' "$epoch" || return 1
        ts_utc+=+00:00
    fi
    jq -ces --argjson system "$system_json" \
        --arg hostname_short "${MQTT_STATIC_HOSTNAME:-}" --arg event_suffix "$stamp-${BASHPID}-$RANDOM" \
        --arg git_branch "$git_branch" --arg device_id "$device_id" --arg timestamp_utc "$ts_utc" \
        --arg timestamp_local "$ts_local" --arg timezone_offset "$timezone_offset" \
        --arg service "$service" --arg category "$category" --arg message "$message" \
        --argjson exit_code "$exit_code" --arg job_id "${SERVER_TOOLS_JOB_ID:-}" \
        --arg run_id "${SERVER_TOOLS_RUN_ID:-}" --arg scheduled_at "${SERVER_TOOLS_SCHEDULED_AT:-}" "$_mqtt_db_filter"'
        if length != 1 then error("details must be a single object") else .[0] end | . as $details |
        if ($details | type) != "object" then error("details must be an object") else
        (if $hostname_short != "" then $hostname_short
         elif ($system.hostname | type) == "string" then $system.hostname
         else error("Invalid event hostname") end) as $hostname
        | {schema_version:2,event_id:($hostname + "-" + $event_suffix),
         system:($system + {device_id:(if $device_id=="" then null else $device_id end),git_branch:(if $git_branch=="" then null else $git_branch end),timestamp_utc:$timestamp_utc,timestamp_local:$timestamp_local,timezone_offset:$timezone_offset}),
         service:{name:$service},
         details:($details + {category:$category,message:$message,exit_code:$exit_code})}
        | project_db(3)
        | if $service == "job-run" and $details.run_status == "manual_reset" then
            if $category == "info" and $exit_code == 0
                and $run_id == "" and $scheduled_at == "" and $job_id == ""
                and $details.manual_reset == true and $details.reason == "operator-override"
                and ($details.job_id | type == "string" and length <= 128 and test("\\A[A-Za-z0-9][A-Za-z0-9._-]*\\z"))
                and ($details | keys == ["job_id","manual_reset","reason","run_status"])
            then .db.job_id = $details.job_id
            else error("INVALID_MANUAL_JOB_RESET") end
          elif ($run_id | valid_device_id) and ($scheduled_at | valid_utc_time) and
             ($job_id | test("^[A-Za-z0-9][A-Za-z0-9._-]*$"))
          then {job_id:$job_id,run_id:$run_id,scheduled_at:$scheduled_at} as $context
               | .details += $context | .db += $context
          elif $service == "job-run" then error("INVALID_RUN_CONTEXT")
          else . end
        | require_event_time | require_v3 end' <<< "$details_json"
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
    local payload=$1 topic parts service category fqdn db_version
    # Extract the validated topic fields, check the DB version and validate
    # the event in one pass. Only V1 is reprojected; V2/V3 retain their
    # original bytes (including timestamps, identifiers and unknown fields).
    parts=$(jq -ers "$_mqtt_db_filter"'
        if length != 1 then error("Expected one prepared event") else .[0] end
        | select(.schema_version == 2 and (.db | type) == "object")
        | [.service.name, .details.category, .system.fqdn] as $parts
        # NUL cannot be carried in a Bash variable; reject it before @tsv.
        | select(all($parts[]; if type == "string" then
                                  length > 0 and (explode | all(.[]; . != 0))
                              else false end))
        | (if .db.db_version == 3 then 3
           elif .db.db_version == 2 then 2
           elif .db.db_schema_version == 1 then 1
           else error("unsupported DB version") end) as $version
        | (if $version == 1 then project_db(2) | require_event_time
           elif $version == 3 then require_event_time | require_v3
           else require_event_time end) as $validated
        | ([$version] + $parts | @tsv),
          (if $version == 1 then $validated | tojson else empty end)' <<< "$payload") || return 1
    IFS=$'\t' read -r db_version service category fqdn <<< "$parts" || return 1
    topic=$(mqtt_topic "$service" "$category" "$fqdn") || return 1
    if [[ "$db_version" == 1 ]]; then
        payload=${parts#*$'\n'}
    fi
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
