#!/usr/bin/env bash
# Offline test only. Does not publish to a broker or touch disks or OS updates.
set -Eeuo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$repo/lib/mqtt.sh"
MQTT_STATIC_SYSTEM='{"hostname":"test","fqdn":"test.local","user":"server-tools","ip":null,"mac":null,"os":"Debian","kernel":"6.1","arch":"x86_64"}'
MQTT_STATIC_HOSTNAME=test
# Test the real reader used by non-root installed senders.
branch_file=$(mktemp)
trap 'rm -f -- "$branch_file" "$branch_file.link"' EXIT
for channel in main testing development; do
    printf '%s\n' "$channel" > "$branch_file"
    [[ $(_mqtt_read_branch_file "$branch_file") == "$channel" ]]
done
printf '\n' > "$branch_file"
if _mqtt_read_branch_file "$branch_file" >/dev/null; then exit 1; fi
printf 'invalid\n' > "$branch_file"
if _mqtt_read_branch_file "$branch_file" >/dev/null; then exit 1; fi
ln -s "$branch_file" "$branch_file.link"
if _mqtt_read_branch_file "$branch_file.link" >/dev/null; then exit 1; fi
rm -f -- "$branch_file"
if _mqtt_read_branch_file "$branch_file" >/dev/null; then exit 1; fi
# Use a predictable branch for contract checks independent of CI checkout.
_mqtt_git_branch() { printf '%s\n' testing; }
_mqtt_device_id() { printf '%s\n' 12345678-1234-4234-8234-123456789abc; }
# Exercise the real credential projection with synthetic output from the
# secure parser. No production config, account lookup or broker access.
(
    getent() {
        [[ "$*" == "group server-tools" ]] || return 1
        printf '%s\n' 'server-tools:x:621:'
    }
    function /usr/bin/python3() {
        [[ "$1" == -I && "$2" == -B && "$3" == -S &&
           "$4" == "$repo/lib/config.py" && "$5" == read-credentials ]] || return 1
        [[ "${10}" == --gid && "${11}" == 621 && "${12}" == --mode && "${13}" == 640 ]] || return 1
        printf '%s\n' "$fixture"
    }
    password=$'  literal $dollar \t "quote" \\backslash ; $(not-executed)  '
    good=$(jq -cn --arg password "$password" '{MQTT_HOST:"example.invalid",MQTT_PORT:"1883",
         MQTT_USER:"",MQTT_PASSWORD:$password,MQTT_NEW_ENABLED:"YES"}')
    fixture=$good
    mqtt_load_config
    [[ "$MQTT_HOST" == example.invalid && "$MQTT_PORT" == 1883 &&
       -z "$MQTT_USER" && "$MQTT_PASSWORD" == "$password" && "$MQTT_NEW_ENABLED" == YES ]]
    # Existing process-local cache must still avoid rereading credentials.
    fixture='invalid'
    mqtt_load_config
    [[ "$MQTT_PASSWORD" == "$password" ]]
    _mqtt_loaded=0
    fixture=$(jq -c '.MQTT_PASSWORD = "" | .MQTT_USER = " user "' <<< "$good")
    mqtt_load_config
    [[ -z "$MQTT_PASSWORD" && "$MQTT_USER" == " user " ]]
    for mutation in 'del(.MQTT_HOST)' '.MQTT_PASSWORD = null' '.MQTT_USER = 7' \
        '.MQTT_PASSWORD = "row\nshift"' '.MQTT_PASSWORD = "row\rshift"' \
        '.MQTT_PASSWORD = "nul\u0000byte"' '.MQTT_PORT = "65536"' \
        '.MQTT_NEW_ENABLED = ""' '.MQTT_NEW_ENABLED = "invalid"'; do
        _mqtt_loaded=0
        fixture=$(jq -c "$mutation" <<< "$good")
        if mqtt_load_config >/dev/null 2>&1; then
            echo 'Invalid credentials accepted' >&2
            exit 1
        fi
        [[ "$_mqtt_loaded" == 0 ]]
    done
    _mqtt_loaded=0
    fixture="$good"$'\n'"$good"
    if mqtt_load_config >/dev/null 2>&1; then exit 1; fi
    getent() { return 1; }
    fixture=$good
    if mqtt_load_config >/dev/null 2>&1; then exit 1; fi
)
echo 'OK batched credential projection (literal values, empty fields, invalid inputs)'
# Check the actual snapshot helper without network queries.
(
    hostname() {
        case "${1:-}" in
            -I) printf '%s\n' ' 192.0.2.10 2001:db8::1 ' ;;
            -f) return 1 ;;
            '') printf '%s\n' test-host ;;
            *) return 1 ;;
        esac
    }
    ip() { printf '%s\n' 'default via 192.0.2.1 dev lo' 'default dev unexpected'; }
    uname() { [[ "$*" == -rm ]] && printf '%s\n' '6.1.0 x86_64'; }
    id() { [[ "$*" == -un ]] && printf '%s\n' server-tools; }
    snapshot=$(mqtt_system_snapshot)
    expected_os=$(awk -F= '$1=="PRETTY_NAME" {gsub(/^"|"$/,"",$2); print $2; exit}' /etc/os-release 2>/dev/null || true)
    expected_mac=''
    [[ ! -r /sys/class/net/lo/address ]] || IFS= read -r expected_mac < /sys/class/net/lo/address
    jq -e --arg os "$expected_os" --arg mac "$expected_mac" '
        .hostname == "test-host" and .fqdn == "test-host" and .ip == "192.0.2.10"
        and .kernel == "6.1.0" and .arch == "x86_64" and .user == "server-tools"
        and .os == (if $os == "" then null else $os end)
        and .mac == (if $mac == "" then null else $mac end)' <<< "$snapshot" >/dev/null
    hostname() {
        case "${1:-}" in -I) return 1 ;; -f) printf '%s\n' test.local ;; *) printf '%s\n' test-host ;; esac
    }
    ip() { :; }
    snapshot=$(mqtt_system_snapshot)
    jq -e '.fqdn == "test.local" and .ip == null and .mac == null' <<< "$snapshot" >/dev/null
)
echo 'OK live snapshot field extraction (mocked network commands)'
# Avoid reading production credentials or performing any network operation.
_mqtt_loaded=1
MQTT_HOST=example.invalid MQTT_PORT=1883 MQTT_USER='' MQTT_PASSWORD='' MQTT_NEW_ENABLED=true
check() {
    local service=$1 category=$2 rc=$3 details=$4 assertion=$5 payload
    payload=$(mqtt_build_event "$category" "$service" 'Test' "$rc" "$details")
    jq -e --arg service "$service" --arg category "$category" --argjson rc "$rc" \
      '.schema_version == 2 and .db.db_version == 3 and
       .system.device_id == "12345678-1234-4234-8234-123456789abc" and .db.device_id == .system.device_id and
       all(.db[]; type != "array" and type != "object") and
       .db.event_id == .event_id and .db.hostname == "test" and .db.ip == null and
       .system.git_branch == "testing" and .db.git_branch == .system.git_branch and
       .db.time == .system.timestamp_utc and .db.timezone_offset == .system.timezone_offset and
       .db.username == .system.user and .service.name == $service and
       .db.category == $category and .db.exit_code == $rc and .db.message == "Test" and
       (.db | has("schema_version") or has("db_schema_version") or has("service_name") or
              has("timestamp_local") or has("timestamp_utc") or
              any(keys[]; startswith("system_") or startswith("details_")) | not)' <<< "$payload" >/dev/null
    jq -e "$assertion" <<< "$payload" >/dev/null
    local expected_topic="home/device/server-tools/$service/$category/test.local"
    [[ $(mqtt_topic "$service" "$category" test.local) == "$expected_topic" ]]
    _mqtt_pub() {
        [[ "$5" == 1 && "$6" == "$expected_topic" && "$7" == "$payload" ]]
    }
    mqtt_publish_prepared "$payload"
    mqtt_publish_prepared "$payload"
    printf 'OK %s (%s)\n' "$service" "$category"
}
# Exercise the real low-level publisher with a large stdin payload, but no network.
(
    large_payload=$(jq -cn '{data:("x"*200000)}')
    mosquitto_pub() {
        [[ "$*" == "-h example.invalid -p 1883 -q 1 -t test/topic -s" ]] || return 1
        local received
        received=$(cat)
        [[ "$received" == "$large_payload" ]]
    }
    _mqtt_pub example.invalid 1883 '' '' 1 test/topic "$large_payload"
)
check heartbeat heartbeat 0 '{"uptime_seconds":123,"interval_seconds":300,"server_tools_commit":"abc","future":{"x":1}}' \
 '.db.uptime_s == 123 and .db.interval_s == 300 and .db.git_commit == "abc" and (.db | length) == 20 and .details.future.x == 1 and (.db | has("future") | not)'
check monitoring-cpu warning 0 '{"scope":"system","cpu_usage_percent":95,"cpu_ticks":{"user":123},"cpu_psi":null,"violations":[{"metric":"cpu_usage_percent","severity":"warning","value":95,"threshold":90}],"effective_thresholds":{"cpu_usage_percent":{"warning":90}},"interval_seconds":60}' ' .db.cpu_usage_pct == 95 and .db.interval_s == 60 and (.db.cpu_ticks | fromjson) == .details.cpu_ticks and .db.cpu_psi == null and (.db.violations | fromjson) == .details.violations and (.db.violations | fromjson)[0].threshold == 90 and (.db | has("effective_thresholds") | not)'
(
    export SERVER_TOOLS_JOB_ID=test-job
    export SERVER_TOOLS_RUN_ID=12345678-1234-4234-8234-123456789abc
    export SERVER_TOOLS_SCHEDULED_AT=2026-01-01T00:00:00+00:00
    check job-run info 0 '{"run_status":"running","started_at":"2026-01-01T00:00:01+00:00","finished_at":null,"duration_s":null,"timeout_s":60,"expected_duration_s":null}' '.db.run_status == "running" and .db.job_id == "test-job" and .db.run_id == "12345678-1234-4234-8234-123456789abc" and .db.scheduled_at == "2026-01-01T00:00:00+00:00" and .db.duration_s == null'
    check job-run success 0 '{"run_status":"success","started_at":"2026-01-01T00:00:01+00:00","finished_at":"2026-01-01T00:00:03+00:00","duration_s":2,"timeout_s":60}' '.db.run_status == "success" and .db.duration_s == 2 and .db.run_id == .details.run_id'
    check job-run info 0 '{"run_status":"skipped","started_at":null,"reason":"already-running","duration_s":null}' '.db.run_status == "skipped" and .db.started_at == null and .db.reason == "already-running"'
    check heartbeat heartbeat 0 '{"interval_seconds":60}' '.db.run_id == .details.run_id and .db.job_id == "test-job" and .db.scheduled_at == .details.scheduled_at'
    export SERVER_TOOLS_RUN_ID=invalid
    if mqtt_build_event info job-run Test 0 '{"run_status":"running"}' >/dev/null 2>&1; then exit 1; fi
    check heartbeat heartbeat 0 '{}' '(.db | has("run_id") | not)'
)
# Reset is not a lifecycle event and must never carry run correlation.
(
    unset SERVER_TOOLS_JOB_ID SERVER_TOOLS_RUN_ID SERVER_TOOLS_SCHEDULED_AT
    reset='{"job_id":"debian-update","manual_reset":true,"run_status":"manual_reset","reason":"operator-override"}'
    check job-run info 0 "$reset" '.db.job_id=="debian-update" and .db.run_status=="manual_reset" and .db.reason=="operator-override" and (.db | has("run_id") or has("scheduled_at") or has("started_at") or has("finished_at") | not)'
    for bad in '{"job_id":"debian-update","run_status":"manual_reset","reason":"operator-override"}' \
               '{"job_id":"../bad","manual_reset":true,"run_status":"manual_reset","reason":"operator-override"}' \
               '{"job_id":"debian-update","manual_reset":true,"run_status":"manual_reset","reason":"operator-override","run_id":"fake"}'; do
        if mqtt_build_event info job-run Test 0 "$bad" >/dev/null 2>&1; then exit 1; fi
    done
    if SERVER_TOOLS_JOB_ID=debian-update mqtt_build_event info job-run Test 0 "$reset" >/dev/null 2>&1; then exit 1; fi
    if mqtt_build_event success job-run Test 0 "$reset" >/dev/null 2>&1; then exit 1; fi
)
check config-snapshot info 0 '{"snapshot_version":1,"snapshot_status":"complete","snapshot_hash":"example","cron_timezone":"Europe/Berlin","git_commit":"abc","snapshot_interval_s":3600,"snapshot_offset_s":120,"groups":{"base":true,"monitoring":false},"jobs":[{"job_id":"heartbeat","enabled":true,"run_telemetry":false},{"job_id":"monitoring-memory","enabled":false,"effective_thresholds":{"ram_used_percent":{"warning":85,"error":90,"critical":null}}}],"services":[],"private_extra":"not mapped"}' '.db.snapshot_version == 1 and .db.snapshot_status == "complete" and .db.cron_timezone == "Europe/Berlin" and (.db.groups | fromjson) == .details.groups and (.db.jobs | fromjson) == .details.jobs and (.db.jobs | fromjson)[1].effective_thresholds.ram_used_percent == {"warning":85,"error":90,"critical":null} and (.db | has("effective_thresholds") | not) and (.db.services | fromjson) == [] and (.db | has("private_extra") | not)'
check config-snapshot info 0 '{"monitoring_profile":"lxc","jobs":[{"job_id":"monitoring-system","failed_units_enabled":false}]}' '.details.monitoring_profile == "lxc" and (.db.jobs | fromjson)[0].failed_units_enabled == false and (.db | has("monitoring_profile") | not)'
check monitoring-system info 0 '{"systemd_state":null,"failed_units":null,"failed_unit_names":null,"uptime_s":42}' '.db.failed_units == null and .db.failed_unit_names == null and .db.uptime_s == 42'
check heartbeat heartbeat 0 '{"interval_seconds":600}' '.details.interval_seconds == 600 and .db.interval_s == 600'
check heartbeat heartbeat 0 '{"interval_seconds":null}' '(.db | has("interval_s")) and .db.interval_s == null'
check heartbeat debug 0 '{"diagnostic":"test"}' '.details.category == "debug" and .db.category == "debug" and .details.diagnostic == "test" and (.db | has("diagnostic") | not)'
check monitoring-memory info 0 '{"scope":"system","interval_seconds":60,"violations":[],"memory_psi":{"some":{"total":4491596485}}}' ' .db.interval_s == 60 and (.db.violations | fromjson) == [] and (.db.memory_psi | fromjson) == .details.memory_psi '
check monitoring-memory info 0 '{"scope":"cgroup-v2-visible-root","collection_status":"ok","memory_method":"cgroup-file-minus-shmem-estimate","ram_total_bytes":1024,"ram_used_bytes":300,"ram_available_bytes":724,"ram_current_bytes":900,"ram_cache_bytes":700,"ram_shmem_bytes":100,"ram_file_cache_bytes":600,"ram_working_set_bytes":800,"ram_inactive_file_bytes":100,"ram_active_file_bytes":500,"ram_swap_cached_bytes":10,"swap_in_pages":12,"swap_out_pages":34,"memory_events":{"high":3,"oom_kill":0},"violations":[]}' '.db.memory_method == "cgroup-file-minus-shmem-estimate" and .db.ram_used_bytes == 300 and .db.ram_cache_bytes == 700 and .db.ram_current_bytes == 900 and .db.swap_in_pages == 12 and .db.swap_out_pages == 34 and .details.ram_shmem_bytes == 100 and .details.ram_file_cache_bytes == 600 and .details.ram_working_set_bytes == 800 and .details.ram_inactive_file_bytes == 100 and .details.ram_active_file_bytes == 500 and .details.ram_swap_cached_bytes == 10 and .details.memory_events.high == 3 and (.db | has("ram_shmem_bytes") or has("ram_file_cache_bytes") or has("ram_working_set_bytes") or has("ram_inactive_file_bytes") or has("ram_active_file_bytes") or has("ram_swap_cached_bytes") or has("memory_events") | not)'
check monitoring-io info 0 '{"scope":"system","interval_seconds":60,"violations":[],"interfaces":[{"name":"eth0","rx_bytes":18364697508}]}' ' .db.interval_s == 60 and (.db.violations | fromjson) == [] and (.db.interfaces | fromjson) == .details.interfaces '
check monitoring-io info 0 '{"scope":"system","boot_id":"example-boot","interval_seconds":60,"block_io":[{"name":"sda","major":8,"minor":0,"read_bytes":512},{"name":"rbd0","major":252,"minor":0,"read_bytes":1024,"rbd":{"cluster_fsid":"example","pool":"example","pool_id":"7","namespace":"","image":"vm-123-disk-0","image_id":"abc123","snapshot":"-","snapshot_id":"18446744073709551614","diskseq":"901","vmid_hint":123,"source":"node","status":"ok"}},{"name":"rbd1","major":252,"minor":16,"write_bytes":2048,"rbd":{"source":"node","status":"unknown","image":null}}]}' '.db.db_version == 3 and .db.boot_id == "example-boot" and .db.interval_s == 60 and (.db.block_io | fromjson) == .details.block_io and (.db.block_io | fromjson)[0].read_bytes == 512 and (.db.block_io | fromjson)[1].rbd.snapshot_id == "18446744073709551614" and (.db | has("rbd") | not)'
check monitoring-io info 0 '{"scope":"cgroup-v2-visible-root","block_io":null}' '.db.block_io == null and .details.block_io == null'
check monitoring-io info 0 '{"scope":"cgroup-v2-visible-root","block_io":[{"name":"252:16","major":252,"minor":16,"read_bytes":1024,"write_bytes":2048,"read_ops":1,"write_ops":3,"read_ms":null,"write_ms":null,"in_flight":null,"io_ms":null,"weighted_io_ms":null,"io_layer":"device_io","counter_generation":"cgroup:29:54321"}]}' '.db.db_version == 3 and (.db.block_io | fromjson) == .details.block_io and (.db.block_io | fromjson)[0].io_layer == "device_io" and (.db.block_io | fromjson)[0].counter_generation == "cgroup:29:54321" and (.db.block_io | fromjson)[0].read_ms == null'
check monitoring-io info 0 '{"scope":"system","block_io":[{"name":"sda1","major":8,"minor":1,"io_layer":"logical_io","counter_generation":"partition:42:1:2","storage":{"kernel_name":"sda1","dm_name":null,"device_kind":"partition","backing_devices":["8:0"],"mount_role":"none","swap_role":"device"}}],"io_psi":{"some":{"total":42}}}' '(.db.block_io | fromjson) == .details.block_io and (.db.block_io | fromjson)[0].storage.backing_devices == ["8:0"] and (.db.block_io | fromjson)[0].storage.swap_role == "device" and (.db.io_psi | fromjson) == .details.io_psi'
check monitoring-filesystem info 0 '{"scope":"system","interval_seconds":60,"violations":[],"filesystems":[{"mountpoint":"/","major":8,"minor":1,"used_bytes":18364697508}]}' ' .db.interval_s == 60 and (.db.violations | fromjson) == [] and (.db.filesystems | fromjson) == .details.filesystems '
check monitoring-paths critical 0 '{"scope":"cgroup-v2-visible-root","collection_status":"ok","interval_seconds":300,"paths":[{"path":"/example","configured_severity":"critical","status":"missing","exists":false},{"path":"/healthy","configured_severity":"warning","status":"ok","exists":true}],"violations":[{"metric":"path_exists","target":"/example","severity":"critical","value":"missing"}]}' '.db.interval_s == 300 and (.db.paths | fromjson) == .details.paths and (.db.violations | fromjson) == .details.violations'
check monitoring-paths info 0 '{"paths":[{"path":"/example","configured_severity":"critical","status":"ok","exists":true}],"violations":[]}' '(.db.paths | fromjson)[0].exists == true and (.db.violations | fromjson) == []'
check config-snapshot info 0 '{"paths":[{"path":"/example","severity":"warning"}]}' '(.db.paths | fromjson) == .details.paths'
check config-snapshot info 0 '{"snapshot_status":"complete","jobs":[{"job_id":"monitoring-paths","enabled":true,"activation_reason":"configuration_unknown","configuration_status":"invalid","error_code":"CONFIG_INVALID_VALUE"},{"job_id":"mount-check","enabled":false,"activation_reason":"no_targets"}],"paths":null,"services":[]}' '.db.snapshot_status == "complete" and (.db.jobs | fromjson) == .details.jobs and (.db.jobs | fromjson)[0].error_code == "CONFIG_INVALID_VALUE" and (.db.jobs | fromjson)[1].enabled == false and .db.paths == null and (.db.services | fromjson) == []'
check monitoring-services info 0 '{"scope":"system","interval_seconds":60,"violations":[],"services":[{"name":"test.service","expected":"active"}]}' ' .db.interval_s == 60 and (.db.violations | fromjson) == [] and (.db.services | fromjson) == .details.services '
check monitoring-raid info 0 '{"scope":"system","interval_seconds":60,"violations":[],"arrays":[]}' ' .db.interval_s == 60 and (.db.violations | fromjson) == [] and (.db.arrays | fromjson) == .details.arrays '
check monitoring-smart info 0 '{"scope":"system","interval_seconds":60,"violations":[],"disks":null}' ' .db.interval_s == 60 and (.db.violations | fromjson) == [] and .db.disks == null '
check monitoring-smart info 0 '{"collection_status":"not_configured","interval_seconds":null,"violations":[],"disks":[]}' '.db.collection_status == "not_configured" and .db.interval_s == null and (.db.disks | fromjson) == [] and (.db.violations | fromjson) == []'
check monitoring-smart critical 0 '{"collection_status":"ok","interval_seconds":1800,"violations":[{"metric":"smart_health","target":"/dev/nvme0","severity":"critical","value":false}],"disks":[{"device":"/dev/nvme0","model":"Example NVMe","manufacturer":null,"drive_type":"nvme","protocol":"NVMe","capacity_bytes":1000000000000,"nvme_total_capacity_bytes":2000000000000,"firmware_version":"1.0","temperature_c":57,"temperature_sensors_c":[57,null,72],"percentage_used":64,"warning_temperature_minutes":5999,"media_errors":0,"temperature_critical_threshold_c":null}]}' '(.db.disks | fromjson) == .details.disks and (.db.disks | fromjson)[0].drive_type == "nvme" and (.db.disks | fromjson)[0].capacity_bytes == 1000000000000 and (.db | has("model") | not) and (.db.violations | fromjson) == .details.violations and .db.interval_s == 1800'
check monitoring-memory info 0 '{"oom_kill_count":4,"ram_total_bytes":25769803776}' '.db.oom_kill_count == 4 and .db.ram_total_bytes == 25769803776'
check monitoring-memory info 0 '{"ram_capacity_source":"lxcfs","swap_capacity_source":"cgroup"}' '.db.ram_capacity_source == "lxcfs" and .db.swap_capacity_source == "cgroup"'
check monitoring-system error 0 '{"failed_units":1,"failed_unit_names":["example.timer"],"violations":[{"metric":"failed_units","target":"example.timer","severity":"error","value":"failed"}]}' '.db.failed_units == 1 and (.db.failed_unit_names | fromjson) == ["example.timer"] and (.db.violations | fromjson) == .details.violations'
check monitoring-system warning 0 '{"reboot_required":true,"failed_units":0}' '.db.reboot_required == true and .db.failed_units == 0'
check monitoring-inventory info 0 '{"logical_cpus":2,"cpu_model":null}' '.db.logical_cpus == 2 and .db.cpu_model == null'

check monitoring-proxmox warning 0 '{"scope":"cluster","cluster_id":"example","quorate":true,"guests":[{"vmid":100,"node":"node-a"}],"ceph":{"health":"HEALTH_WARN"},"tasks":[],"tasks_truncated":false,"component_status":{"tasks":"ok"},"interval_seconds":60,"violations":[{"metric":"ceph_health","target":"osd.1","node":"node-b","severity":"warning","value":"CHECK"}],"private_extra":"not mapped"}' '.db.cluster_id == "example" and .db.quorate == true and .db.interval_s == 60 and (.db.guests | fromjson) == .details.guests and (.db.ceph | fromjson) == .details.ceph and (.db.tasks | fromjson) == [] and .db.tasks_truncated == false and (.db.component_status | fromjson) == .details.component_status and (.db.violations | fromjson) == .details.violations and (.db | has("private_extra") | not)'
check monitoring-proxmox-storage info 0 '{"cluster_id":"example","storages":[{"disk":123456789012}],"backup_jobs":[],"replication":null,"interval_seconds":300}' '.db.interval_s == 300 and (.db.storages | fromjson) == .details.storages and (.db.backup_jobs | fromjson) == [] and .db.replication == null'

check monitoring-io info 0 '{"io_event_status":"partial","io_events":[{"event_id":"test","severity":"warning","started_at":"2026-01-01T00:00:00Z","ended_at":"2026-01-01T00:00:00Z"}],"io_active_faults":[]}' '.db.io_event_status == "partial" and (.db.io_events | fromjson) == .details.io_events and (.db.io_active_faults | fromjson) == []'
check monitoring-io warning 0 '{"collection_status":"ok","io_event_status":"unknown","io_event_reason":"journal_access_unverified","io_events":null,"violations":[{"metric":"io_event_coverage","target":"kernel_journal","severity":"warning","value":"journal_access_unverified"}]}' '.db.collection_status == "ok" and .db.io_event_status == "unknown" and .db.io_event_reason == "journal_access_unverified" and .db.io_events == null and (.db.violations | fromjson) == .details.violations'
check monitoring-io info 0 '{"collection_status":"ok","io_event_status":"not_applicable","io_event_reason":"virtual_machine","io_events":null,"violations":[],"block_io":[{"name":"vda","read_bytes":512}]}' '.db.collection_status == "ok" and .db.io_event_status == "not_applicable" and .db.io_event_reason == "virtual_machine" and .db.io_events == null and (.db.violations | fromjson) == [] and (.db.block_io | fromjson) == .details.block_io'
check monitoring-io info 0 '{"collection_status":"ok","io_event_status":"not_applicable","io_event_reason":"disabled_by_config","io_events":null,"violations":[]}' '.db.io_event_status == "not_applicable" and .db.io_event_reason == "disabled_by_config" and .db.io_events == null and (.db.violations | fromjson) == []'
check monitoring-inventory warning 0 '{"launcher":{"status":"outdated"},"smart_inventory":{"status":"ok","disks":[]}}' '(.db.launcher | fromjson) == .details.launcher and (.db.smart_inventory | fromjson) == .details.smart_inventory'
check monitoring-system warning 0 '{"reboot_required":true,"reboot_evidence":{"packages":["libc6"],"marker_mtime":"2026-01-01T00:00:00Z"}}' '(.db.reboot_evidence | fromjson) == .details.reboot_evidence'
check monitoring-smart warning 0 '{"smart_inventory_status":"ok","disks":[{"disk_identity":"test","identity_quality":"hardware","effective_temperature_thresholds_c":{"warning":45,"error":55,"critical":60}}]}' '.db.smart_inventory_status == "ok" and (.db.disks | fromjson) == .details.disks'
check monitoring-proxmox-storage info 0 '{"ha_configuration":{"status":"ok","resources":[],"rules":[]},"ha_config_observed_epoch_s":12345}' '(.db.ha_configuration | fromjson) == .details.ha_configuration and .db.ha_config_observed_epoch_s == 12345'
check pv-forecast info 0 '{"forecast_id":"test","generated_at_utc":"2026-01-01T00:00:00+00:00","forecast_date":"2026-01-01","intervals":[{"power_w":100,"energy_wh":25}],"energy_wh":25,"peak_w":100,"complete_day":false,"latitude":12}' '(.db.intervals | type) == "string" and (.db.intervals | fromjson) == .details.intervals and .details.intervals[0].energy_wh == 25 and .db.energy_wh == 25 and .db.complete_day == false and (.db | has("latitude") | not)'
# Diagnostic fields travel through the existing intervals mapping without new columns.
check pv-forecast info 0 '{"intervals":[{"sun_azimuth_deg":180,"sun_elevation_deg":12,"orientations":[{"orientation_index":1,"gti_w_m2":250}]}]}' '(.db.intervals | fromjson) == .details.intervals and .details.intervals[0].orientations[0].gti_w_m2 == 250'
# Large daily JSON must not pass through external process argument limits.
large_details=$(jq -cn '{intervals:[range(0;3000)|{power_w:123,sun_elevation_deg:20,orientations:[{orientation_index:1,gti_w_m2:200}]}]}')
large_payload=$(mqtt_build_event info pv-forecast Test 0 "$large_details")
[[ ${#large_payload} -gt 131072 ]]
jq -e '(.db.intervals | fromjson) == .details.intervals' <<< "$large_payload" >/dev/null
# V3 serializes every allowed complex value, not just PV arrays.
check pv-forecast info 0 '{"intervals":[]}' '(.db.intervals | fromjson) == [] and .details.intervals == []'
check pv-forecast info 0 '{"intervals":null}' '(.db | has("intervals")) and .db.intervals == null'
check pv-forecast error 1 '{"error_code":"WEATHER_DATA_UNAVAILABLE"}' '(.db | has("intervals") | not) and .db.error_code == "WEATHER_DATA_UNAVAILABLE"'
check server-tools-launcher error 1 '{"error_code":"CONFIG_INVALID_VALUE","config_parameter":"branch"}' '.db.error_code == "CONFIG_INVALID_VALUE" and .db.config_parameter == "branch"'
check server-tools-launcher warning 0 '{"error_code":"LAUNCHER_OUTDATED","stage":"launcher-version"}' '.db.category == "warning" and .db.exit_code == 0 and .db.error_code == "LAUNCHER_OUTDATED" and .db.stage == "launcher-version"'
check server-tools-launcher success 0 '{"error_code":"FRAMEWORK_RECOVERED","stage":"launcher-version","recovered_error_code":"LAUNCHER_OUTDATED"}' '.db.category == "success" and .db.stage == "launcher-version" and .db.recovered_error_code == "LAUNCHER_OUTDATED"'
check server-tools-launcher success 0 '{"error_code":"FRAMEWORK_RECOVERED","stage":"sync","recovered_error_code":"SYNC_FAILED"}' '.db.stage == "sync" and .db.recovered_error_code == "SYNC_FAILED"'
check debian-update success 0 '{"updated":true}' '.db.updated == true'
check debian-update error 100 '{"step":"apt update","error":"test"}' '.db.step == "apt update" and .db.error == "test"'
check mount-check warning 0 '{"repaired":["/mnt/a"],"failed":[],"legacy_status":0,"checked":2,"reason":"mountpoints_repaired"}' \
 '(.db.repaired | fromjson) == ["/mnt/a"] and (.db.failed | fromjson) == [] and .db.checked == 2 and .details.repaired == ["/mnt/a"]'
check project-zomboid success 0 '{"available_version":"12345678901234567890","installed_version":"1","mod_check":"unknown","mod_result":null}' \
 '.db.available_version == "12345678901234567890" and .db.mod_result == null'
check project-zomboid error 1 '{"update_type":"server","error":"query failed"}' '.db.error == "query failed"'
check pi-usb-disk-check info 0 '{"event_type":"surface_progress","disk_serial":"ABC","offset_bytes":1234567890123,"progress_percent":12.5,"elapsed_seconds":12,"estimated_total_seconds":60,"eta_seconds":48,"rate_bytes_per_second":123,"progress_interval_seconds":5,"disconnect_grace_seconds":10}' \
 '.db.disk_serial == "ABC" and .db.offset_bytes == 1234567890123 and .db.progress_pct == 12.5 and .db.elapsed_s == 12 and .db.estimated_total_s == 60 and .db.eta_s == 48 and .db.rate_bytes_s == 123 and .db.progress_interval_s == 5 and .db.disconnect_grace_s == 10'
check pi-usb-disk-check error 1 '{"event_type":"disk_report","destructive_test":false,"result_grade":"FAIL"}' \
 '.db.destructive_test == false and .db.result_grade == "FAIL"'
check pihole-dns2mqtt info 0 '{"target":"unbound","domain":"example.test","query_type":"AAAA","client_mac":null,"timestamp":"2026-01-01T00:00:00+00:00"}' \
 '.db.target == "unbound" and .db.domain == "example.test" and .db.client_mac == null and .db.query_timestamp == .details.timestamp'
if mqtt_build_event info invalid_service Test 0 '{}' >/dev/null 2>&1; then exit 1; fi
if mqtt_build_event info heartbeat Test 0 '[]' >/dev/null 2>&1; then exit 1; fi
payload=$(mqtt_build_event info heartbeat Test 0 '{}')
another=$(mqtt_build_event info heartbeat Test 0 '{}')
[[ $(jq -r .event_id <<< "$payload") != $(jq -r .event_id <<< "$another") ]]
_mqtt_pub() {
    [[ "$5" == 1 && "$6" == home/device/server-tools/heartbeat/info/test.local && "$7" == "$payload" ]]
}
mqtt_publish_prepared "$payload"
# A queued V1 event is reprojected onto V2 without adding current identity.
legacy=$(jq -c 'del(.system.device_id) | .db = {db_schema_version:1,system_hostname:.system.hostname}' <<< "$payload")
_mqtt_pub() {
    [[ "$6" == home/device/server-tools/heartbeat/info/test.local ]]
    jq -e --argjson old "$legacy" --argjson expected "$payload" \
      '(. | del(.db)) == ($old | del(.db)) and .db == ($expected.db | del(.device_id) | .db_version = 2)' <<< "$7" >/dev/null
}
mqtt_publish_prepared "$legacy"
# V3 replay preserves formatting as well as event content; large data stays on stdin.
(
    pretty=$(jq . <<< "$payload")$'\n\n'
    _mqtt_pub() { [[ "$7" == "$pretty" ]]; }
    mqtt_publish_prepared "$pretty"
    _mqtt_pub() { [[ "$7" == "$large_payload" && "$6" == home/device/server-tools/pv-forecast/info/test.local ]]; }
    mqtt_publish_prepared "$large_payload"
)
# Old prepared V2 events retain the original envelope and DB encoding.
old_v2=$(jq -c 'del(.system.device_id,.db.device_id) | .db.db_version = 2' <<< "$payload")
_mqtt_pub() { [[ "$7" == "$old_v2" ]]; }
mqtt_publish_prepared "$old_v2"
_mqtt_pub() { return 1; }
if mqtt_publish_prepared "$payload"; then exit 1; fi
mqtt_publish_event info heartbeat Test
[[ $(mqtt_topic pihole-dns2mqtt info 02-PiHole) == home/device/server-tools/pihole-dns2mqtt/info/02-PiHole ]]
for invalid in 'test/+' 'test/#' 'test/other' ''; do
    if mqtt_topic heartbeat heartbeat "$invalid" >/dev/null; then exit 1; fi
done
if mqtt_topic 'bad/service' info test.local >/dev/null; then exit 1; fi
if mqtt_topic heartbeat invalid test.local >/dev/null; then exit 1; fi
_mqtt_pub() { echo 'Unexpected publish' >&2; return 0; }
if mqtt_publish_prepared "$(jq -c '.service.name = "bad/service"' <<< "$payload")"; then exit 1; fi
if mqtt_publish_prepared "$(jq -c '.system.fqdn = null' <<< "$payload")"; then exit 1; fi
if mqtt_publish_prepared "$(jq -c '.db.db_version = 999' <<< "$payload")"; then exit 1; fi
(
    _mqtt_pub() { echo 'Unexpected publish' >&2; return 0; }
    for malformed in "$payload"$'\n'"$payload" \
        "$(jq -c '.service.name = "heart\u0000beat"' <<< "$payload")" \
        "$(jq -c '.system.fqdn = "test.local\nother"' <<< "$payload")"; do
        if mqtt_publish_prepared "$malformed" >/dev/null 2>&1; then exit 1; fi
    done
)
# Invalid timestamps must never reach the publisher, including old queue
# events projected onto the new contract. Count attempts to catch bypasses.
publish_attempts=0
_mqtt_pub() { publish_attempts=$((publish_attempts + 1)); return 0; }
for mutation in \
    'del(.db.time)' \
    '.db.time = null' \
    '.db.time = 123' \
    '.db.time = ""' \
    'del(.system.timestamp_utc)' \
    '.db.time = "2001-01-01T00:00:00+00:00"' \
    '(.db.time, .system.timestamp_utc) = "invalid"' \
    '(.db.time, .system.timestamp_utc) = "2026-02-29T12:34:56+00:00"' \
    '(.db.time, .system.timestamp_utc) = "2026-04-31T12:34:56+00:00"' \
    '(.db.time, .system.timestamp_utc) = "1900-02-29T12:34:56Z"' \
    '(.db.time, .system.timestamp_utc) = "0000-01-01T12:34:56Z"' \
    '(.db.time, .system.timestamp_utc) = "2026-01-01T24:00:00Z"' \
    '(.db.time, .system.timestamp_utc) = "2026-01-01T12:60:00Z"' \
    '(.db.time, .system.timestamp_utc) = "2026-01-01T12:34:60Z"' \
    '(.db.time, .system.timestamp_utc) = "2026-01-01T12:34:56+01:00"' \
    '(.db.time, .system.timestamp_utc) = "2026-01-01T12:34:56Z\n"'; do
    # Generate the fixture outside the conditional so jq errors fail the test.
    mutated=$(jq -ce "$mutation" <<< "$payload")
    if mqtt_publish_prepared "$mutated" >/dev/null 2>&1; then
        echo "Invalid time accepted: $mutation" >&2
        exit 1
    fi
done
mutated=$(jq -ce 'del(.system.timestamp_utc)' <<< "$legacy")
if mqtt_publish_prepared "$mutated" >/dev/null 2>&1; then exit 1; fi
mutated=$(jq -ce '.system.timestamp_utc = "2026-02-30T00:00:00Z"' <<< "$legacy")
if mqtt_publish_prepared "$mutated" >/dev/null 2>&1; then exit 1; fi
[[ "$publish_attempts" == 0 ]]
echo 'OK invalid event timestamps rejected (including legacy queue)'
# A valid historical timestamp is preserved exactly, not refreshed on retry.
for timestamp in '2000-02-29T12:34:56Z' '2024-02-29T00:00:00+00:00'; do
    historical=$(jq -ce --arg time "$timestamp" '(.db.time, .system.timestamp_utc) = $time' <<< "$payload")
    _mqtt_pub() { [[ "$7" == "$historical" ]]; }
    mqtt_publish_prepared "$historical"
done
# Creation itself must fail closed (also used by the direct Pi-hole publisher).
(
    date() { printf '%s\n' 'invalid-clock'; }
    if mqtt_build_event info pihole-dns2mqtt Test 0 '{}' >/dev/null 2>&1; then exit 1; fi
    date() { return 1; }
    if mqtt_build_event info heartbeat Test 0 '{}' >/dev/null 2>&1; then exit 1; fi
)
# UTC, local time, offset and nanosecond event ID all describe one instant,
# including non-whole-hour zones and the Europe/Berlin DST transition.
(
    unset MQTT_STATIC_HOSTNAME
    date() {
        [[ "$*" == '+%s%N %Y-%m-%dT%H:%M:%S%:z' ]] || return 1
        command date -d "@$fixed.123456789" "$@"
    }
    for TZ in UTC Europe/Berlin Asia/Kathmandu; do
        export TZ
        for fixed in 1774745999 1774746000 1792893599 1792893600; do
            expected_utc=$(command date -u -d "@$fixed" --iso-8601=seconds)
            expected_local=$(command date -d "@$fixed" --iso-8601=seconds)
            expected_offset=${expected_local: -6}
            event=$(mqtt_build_event heartbeat heartbeat Test 0 '{}')
            jq -e --arg utc "$expected_utc" --arg local "$expected_local" \
                --arg offset "$expected_offset" --arg prefix "test-${fixed}123456789-" '
                .system.timestamp_utc == $utc and .db.time == $utc and
                .system.timestamp_local == $local and .system.timezone_offset == $offset and
                .db.timezone_offset == $offset and (.event_id | startswith($prefix))' <<< "$event" >/dev/null
        done
    done
    MQTT_STATIC_HOSTNAME=explicit-name
    event=$(mqtt_build_event heartbeat heartbeat Test 0 '{}')
    jq -e '.event_id | startswith("explicit-name-")' <<< "$event" >/dev/null
)
echo 'OK one clock reading and consistent timestamps across time zones'
_mqtt_git_branch() { return 1; }
payload=$(mqtt_build_event info heartbeat Test 0 '{}')
jq -e '.system.git_branch == null and .db.git_branch == null and (.system | has("git_branch")) and (.db | has("git_branch"))' <<< "$payload" >/dev/null
_mqtt_git_branch() { printf '%s\n' main; }
payload=$(mqtt_build_event heartbeat heartbeat Test 0 '{}')
jq -e '.system.git_branch == "main" and .db.git_branch == "main"' <<< "$payload" >/dev/null
_mqtt_git_branch() { printf '%s\n' testing; }
# Complex V3 values round trip and never get serialized twice.
check project-zomboid info 0 '{"reasons":{"nested":[1,true,null]},"mod_result":null}' '(.db.reasons | fromjson) == .details.reasons and .db.mod_result == null'
check project-zomboid info 0 '{"reasons":{}}' '.db.reasons == "{}"'
check project-zomboid info 0 '{"reasons":"[1,2]"}' '.db.reasons == "[1,2]"'
# Stable UUID across mutable host metadata; event IDs still unique.
first=$(mqtt_build_event heartbeat heartbeat Test 0 '{}')
MQTT_STATIC_SYSTEM=$(jq -c '.hostname="renamed" | .fqdn="renamed.local" | .ip="192.0.2.10"' <<< "$MQTT_STATIC_SYSTEM")
second=$(mqtt_build_event heartbeat heartbeat Test 0 '{}')
jq -e --argjson first "$first" '.db.device_id == $first.db.device_id and .db.fqdn != $first.db.fqdn and .db.ip != $first.db.ip and .event_id != $first.event_id' <<< "$second" >/dev/null
# Reject malformed V3 payloads before broker publication.
publish_attempts=0
_mqtt_pub() { publish_attempts=$((publish_attempts+1)); return 0; }
for mutation in 'del(.db.device_id)' 'del(.system.device_id)' '.db.device_id = null' '(.db.device_id,.system.device_id) = "invalid"' '.db.device_id = "12345678-1234-4234-8234-123456789abd"' '.db.message = []'; do
    mutated=$(jq -ce "$mutation" <<< "$second")
    if mqtt_publish_prepared "$mutated" >/dev/null 2>&1; then
        echo "Invalid V3 payload accepted: $mutation" >&2
        exit 1
    fi
done
[[ "$publish_attempts" == 0 ]]
_mqtt_device_id() { return 1; }
if mqtt_build_event heartbeat heartbeat Test 0 '{}' >/dev/null 2>&1; then exit 1; fi
diagnostic=$(mqtt_build_event error server-tools-launcher Test 1 '{}')
jq -e '(.system | has("device_id")) and (.db | has("device_id")) and .system.device_id == null and .db.device_id == null' <<< "$diagnostic" >/dev/null
echo 'All MQTT contract tests passed (no network or production disk operations).'
