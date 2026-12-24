#!/usr/bin/env bash
# Offline only: exercise previews and the real MQTT DB projection, never publish.
set -Eeuo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
reset="$repo/tools/system-failed/monitoring-reset.sh"

bash "$reset" --help | grep -F 'smart DEVICE_PATH [--apply]'
for target in /dev/example /dev/disk/by-id/ata-example /dev/nvme0; do
    preview=$(bash "$reset" smart "$target")
    jq -e --arg target "$target" '
        .service == "monitoring-smart" and .category == "info" and .exit_code == 0
        and (.message | startswith("Manual monitoring reset"))
        and .details == {
            manual_reset:true,collection_status:"ok",interval_seconds:null,violations:[],
            disks:[{device:$target,status:"ok",passed:true,nvme_critical_warning:0,pending:0,uncorrectable:0}]
        }' <<< "$preview" >/dev/null
done

reject() {
    if bash "$reset" "$@" >/dev/null 2>&1; then
        echo 'Invalid reset input accepted' >&2
        exit 1
    fi
}
reject smart
reject smart example
reject smart /dev/
reject smart /etc/example
reject smart /dev/../example
reject smart /dev/disk/..
reject smart '/dev/invalid path'
reject smart /dev/example unexpected
reject smart /dev/example ''
reject smart /dev/example --apply unexpected

bash "$reset" service example.service | jq -e '
    .service == "monitoring-services" and .details.services == [
        {name:"example.service",expected:"active",active:"active",sub:"running",load:"loaded",status:"ok"}]' >/dev/null
bash "$reset" path /mnt/example error | jq -e '
    .service == "monitoring-paths" and .details.paths == [
        {path:"/mnt/example",configured_severity:"error",status:"ok",exists:true}]' >/dev/null

source "$repo/lib/mqtt.sh"
MQTT_STATIC_SYSTEM='{"hostname":"test","fqdn":"test.local","user":"root","ip":null,"mac":null,"os":"Debian","kernel":"test","arch":"x86_64"}'
MQTT_STATIC_HOSTNAME=test
_mqtt_git_branch() { printf '%s\n' development; }
_mqtt_device_id() { printf '%s\n' 12345678-1234-4234-8234-123456789abc; }
unset SERVER_TOOLS_JOB_ID SERVER_TOOLS_RUN_ID SERVER_TOOLS_SCHEDULED_AT
preview=$(bash "$reset" smart /dev/example)
event=$(mqtt_build_event info monitoring-smart "$(jq -r '.message' <<< "$preview")" 0 "$(jq -c '.details' <<< "$preview")")
jq -e '
    .service.name == "monitoring-smart" and .db.db_version == 3 and
    .db.device_id == "12345678-1234-4234-8234-123456789abc" and
    .db.category == "info" and .db.exit_code == 0 and
    (.db.message | startswith("Manual monitoring reset")) and
    .db.collection_status == "ok" and .db.interval_s == null and
    (.db.violations | fromjson) == [] and
    (.db.disks | fromjson) == .details.disks and
    (.db.disks | fromjson | length) == 1 and
    .details.manual_reset == true and (.db | has("job_id") | not)
' <<< "$event" >/dev/null
echo 'Manual monitoring reset preview and MQTT contract tests passed (offline).'
