#!/usr/bin/env bash
# Offline test only. Does not publish to a broker or touch disks or OS updates.
set -Eeuo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$repo/lib/mqtt.sh"
MQTT_STATIC_SYSTEM='{"hostname":"test","fqdn":"test.local","user":"server-tools","ip":null,"mac":null,"os":"Debian","kernel":"6.1","arch":"x86_64"}'
MQTT_STATIC_HOSTNAME=test
_mqtt_git_branch() { printf '%s\n' testing; }
# Avoid reading production credentials or performing any network operation.
_mqtt_loaded=1
MQTT_HOST=example.invalid MQTT_PORT=1883 MQTT_USER='' MQTT_PASSWORD='' MQTT_NEW_ENABLED=true
check() {
    local service=$1 category=$2 rc=$3 details=$4 assertion=$5 payload
    payload=$(mqtt_build_event "$category" "$service" 'Test' "$rc" "$details")
    jq -e --arg service "$service" --arg category "$category" --argjson rc "$rc" \
      '.schema_version == 2 and .db.db_schema_version == 1 and
       .db.schema_version == 2 and .db.event_id == .event_id and
       .db.system_hostname == "test" and .db.system_ip == null and
       .system.git_branch == "testing" and .db.system_git_branch == .system.git_branch and
       .db.system_timestamp_utc == .system.timestamp_utc and
       .db.service_name == $service and .service.name == $service and
       .db.details_category == $category and .db.details_exit_code == $rc and
       .db.details_message == "Test"' <<< "$payload" >/dev/null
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
check heartbeat heartbeat 0 '{"uptime_seconds":123,"interval_seconds":300,"server_tools_commit":"abc","future":{"x":1}}' \
 '.db.details_uptime_seconds == 123 and .db.details_interval_seconds == 300 and .details.future.x == 1 and (.db | has("details_future") | not)'
check heartbeat debug 0 '{"diagnostic":"test"}' '.details.category == "debug" and .db.details_category == "debug" and .details.diagnostic == "test" and (.db | has("details_diagnostic") | not)'
check pv-forecast info 0 '{"forecast_id":"test","generated_at_utc":"2026-01-01T00:00:00+00:00","forecast_date":"2026-01-01","intervals":[{"power_w":100,"energy_wh":25}],"energy_wh":25,"peak_w":100,"complete_day":false,"latitude":12}' '.db.details_intervals[0].energy_wh == 25 and .db.details_energy_wh == 25 and .db.details_complete_day == false and (.db | has("details_latitude") | not)'
check server-tools-launcher error 1 '{"error_code":"CONFIG_INVALID_VALUE","config_parameter":"branch"}' '.db.details_error_code == "CONFIG_INVALID_VALUE" and .db.details_config_parameter == "branch"'
check server-tools-launcher success 0 '{"error_code":"FRAMEWORK_RECOVERED","stage":"sync","recovered_error_code":"SYNC_FAILED"}' '.db.details_stage == "sync" and .db.details_recovered_error_code == "SYNC_FAILED"'
check debian-update success 0 '{"updated":true}' '.db.details_updated == true'
check debian-update error 100 '{"step":"apt update","error":"test"}' '.db.details_step == "apt update" and .db.details_error == "test"'
check mount-check warning 0 '{"repaired":["/mnt/a"],"failed":[],"legacy_status":0,"checked":2,"reason":"mountpoints_repaired"}' \
 '.db.details_repaired == ["/mnt/a"] and .db.details_failed == [] and .db.details_checked == 2'
check project-zomboid success 0 '{"available_version":"12345678901234567890","installed_version":"1","mod_check":"unknown","mod_result":null}' \
 '.db.details_available_version == "12345678901234567890" and .db.details_mod_result == null'
check project-zomboid error 1 '{"update_type":"server","error":"query failed"}' '.db.details_error == "query failed"'
check pi-usb-disk-check info 0 '{"event_type":"surface_progress","disk_serial":"ABC","offset_bytes":1234567890123,"progress_percent":12.5}' \
 '.db.details_disk_serial == "ABC" and .db.details_offset_bytes == 1234567890123 and .db.details_progress_percent == 12.5'
check pi-usb-disk-check error 1 '{"event_type":"disk_report","destructive_test":false,"result_grade":"FAIL"}' \
 '.db.details_destructive_test == false and .db.details_result_grade == "FAIL"'
check pihole-dns2mqtt info 0 '{"target":"unbound","domain":"example.test","query_type":"AAAA","client_mac":null}' \
 '.db.details_target == "unbound" and .db.details_domain == "example.test" and .db.details_client_mac == null'
if mqtt_build_event info invalid_service Test 0 '{}' >/dev/null 2>&1; then exit 1; fi
if mqtt_build_event info heartbeat Test 0 '[]' >/dev/null 2>&1; then exit 1; fi
payload=$(mqtt_build_event info heartbeat Test 0 '{}')
another=$(mqtt_build_event info heartbeat Test 0 '{}')
[[ $(jq -r .event_id <<< "$payload") != $(jq -r .event_id <<< "$another") ]]
_mqtt_pub() {
    [[ "$5" == 1 && "$6" == home/device/server-tools/heartbeat/info/test.local && "$7" == "$payload" ]]
}
mqtt_publish_prepared "$payload"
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
_mqtt_git_branch() { return 1; }
payload=$(mqtt_build_event info heartbeat Test 0 '{}')
jq -e '.system.git_branch == null and .db.system_git_branch == null and (.system | has("git_branch")) and (.db | has("system_git_branch"))' <<< "$payload" >/dev/null
echo 'All MQTT contract tests passed (no network or disk operations).'
