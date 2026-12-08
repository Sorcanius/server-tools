#!/usr/bin/env bash
# Offline only: no broker or production credentials.
set -Eeuo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$repo/lib/output.sh"
tmp=$(mktemp)
trap 'rm -f -- "$tmp"' EXIT
SERVER_TOOLS_MQTT_CONFIG=$tmp
_mqtt_loaded=1
MQTT_HOST=example.invalid MQTT_PORT=1883 MQTT_USER='' MQTT_PASSWORD='' MQTT_NEW_ENABLED=true
MQTT_STATIC_SYSTEM='{"hostname":"test","fqdn":"test.local","user":"server-tools","ip":null,"mac":null,"os":"Debian","kernel":"6.1","arch":"x86_64"}'
_mqtt_device_id() { printf '%s\n' 12345678-1234-4234-8234-123456789abc; }
_mqtt_git_branch() { printf '%s\n' development; }
output_ready
payload=$(output_build_event heartbeat heartbeat Test 0 '{"interval_seconds":60}')
jq -e '.db.db_version == 3 and .db.interval_s == 60 and .db.event_id == .event_id' <<< "$payload" >/dev/null
attempts=0
_mqtt_pub() {
    attempts=$((attempts+1))
    [[ "$5" == 1 && "$6" == home/device/server-tools/heartbeat/heartbeat/test.local && "$7" == "$payload" ]]
}
output_publish_prepared "$payload"
output_publish_prepared "$payload"
[[ "$attempts" == 2 ]]
_mqtt_pub() { return 1; }
if output_publish_prepared "$payload"; then exit 1; fi
output_publish_event heartbeat heartbeat Test 0 '{}'
MQTT_NEW_ENABLED=false
rc=0
output_ready || rc=$?
[[ "$rc" == 2 ]]
_mqtt_pub() { echo 'Unexpected publish' >&2; exit 1; }
output_publish_event heartbeat heartbeat Test 0 '{}'
MQTT_NEW_ENABLED=true
MQTT_HOST=EDIT_ME
rc=0
output_ready || rc=$?
[[ "$rc" == 1 ]]
echo 'Output contract tests passed (offline).'
