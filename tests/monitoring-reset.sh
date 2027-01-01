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

# Additional target-specific state assertions; no invented numeric samples,
# unit lists, scheduler metadata or other objects.
reject raid /dev/md0
reject raid md0 extra
reject system failed-units
reject system reboot-required extra
for kind in raid system; do
    case "$kind" in
        raid) target=md127; service=monitoring-raid;;
        system) target=reboot-required; service=monitoring-system;;
    esac
    preview=$(bash "$reset" "$kind" "$target")
    event=$(mqtt_build_event info "$service" "$(jq -r '.message' <<< "$preview")" 0 "$(jq -c '.details' <<< "$preview")")
    jq -e --arg service "$service" '
        .service.name == $service and .details.manual_reset == true
        and .db.collection_status == "ok" and (.db.violations | fromjson) == []
        and (.db | has("job_id") | not)
        and (if $service == "monitoring-raid" then
            (.db.arrays | fromjson) == [{name:"md127",array_state:"active",degraded:0}]
        else .db.reboot_required == false and (.db | has("failed_unit_names") | not)
            and (.db | has("failed_units") | not) end)
    ' <<< "$event" >/dev/null
done

# Test the real target parser without touching installed declarations.
python3 -I -B - "$repo/tools/system-failed/reset-targets.py" <<'PY'
import runpy
import sys
import tempfile
from pathlib import Path
m = runpy.run_path(sys.argv[1])
targets = m["configured_targets"]
settings = {"services": '{"a.service":"inactive","b.service":"active"}',
            "paths": '{"/mnt/a b":"critical","/mnt/c":"warning"}',
            "smart_devices": '["/dev/disk/by-id/example","/dev/sda","/dev/sda"]'}
assert targets("service", settings) == [
    {"target": "a.service", "option": "inactive"},
    {"target": "b.service", "option": "active"}]
assert targets("path", settings)[0] == {"target": "/mnt/a b", "option": "critical"}
assert targets("smart", settings) == [
    {"target": "/dev/disk/by-id/example", "option": ""},
    {"target": "/dev/sda", "option": ""}]
assert targets("path", {"paths": "[]"}) == []
try:
    targets("smart", {"smart_devices": '["/etc/example"]'})
except ValueError:
    pass
else:
    raise AssertionError("Invalid SMART declaration accepted")
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    (root / "md127/md").mkdir(parents=True)
    (root / "sda").mkdir()
    assert m["raid_targets"](root) == [{"target": "md127", "option": ""}]
PY

# Use a private test copy with its publication function replaced by a capture
# sink. It is impossible for this test copy to send to a live broker.
fixture=$(mktemp -d)
trap 'rm -rf -- "$fixture"' EXIT
export RESET_TEST_CAPTURE="$fixture/capture"
python3 -I -B - "$reset" "$fixture/monitoring-reset.sh" <<'PY'
from pathlib import Path
import sys
source = Path(sys.argv[1]).read_text()
start = source.index("publish_reset() (")
end = source.index("\n# Only these jobs", start)
stub = """publish_reset() (
    jq -cn --arg target "$1" --arg service "$2" --arg message "$3" --argjson details "$4" '
        {target:$target,service:$service,message:$message,details:$details}' >> "$RESET_TEST_CAPTURE"
)
"""
source = source[:start] + stub + source[end:]
# Use the real check plan / run_check functions, but only with private fixture
# paths and an offline runner capture. Do not execute installed software.
root = Path(sys.argv[2]).parent
source = source.replace("(( EUID == 0 ))", "true")
source = source.replace("/run/server-tools/locks", str(root / "locks"))
source = source.replace("/var/lib/server-tools/bootstrap/checkout-incomplete", str(root / "checkout-incomplete"))
source = source.replace("/opt/server-tools/scheduler/configuration.py", str(root / "configuration.py"))
source = source.replace("/opt/server-tools/scheduler/run-job.sh", str(root / "run-job.sh"))
Path(sys.argv[2]).write_text(source)
PY
cat > "$fixture/reset-targets.py" <<'PY'
import json
import sys
rows = {
    "service": [{"target": "example.service", "option": "inactive"}],
    "path": [{"target": "/mnt/example space", "option": "critical"}],
    "smart": [{"target": "/dev/disk/by-id/example", "option": ""}],
    "raid": [{"target": "md127", "option": ""}],
}
print(json.dumps(rows[sys.argv[1]]))
PY
mkdir -p "$fixture/locks"
touch "$fixture/locks/repository.lock"
export RESET_CHECK_CAPTURE="$fixture/check-capture"
cat > "$fixture/configuration.py" <<'PYPLAN'
import json
import os
from pathlib import Path
import sys
jobs = "monitoring-cpu monitoring-memory monitoring-filesystem monitoring-io monitoring-proxmox monitoring-proxmox-storage mount-check monitoring-services monitoring-paths monitoring-smart monitoring-system monitoring-raid monitoring-inventory heartbeat debian-update project-zomboid-update".split()
disabled = {"mount-check": "no_targets", "debian-update": "job_disabled", "project-zomboid-update": "group_disabled"}
scripts = {job: "/opt/server-tools/jobs/" + job + "/run.sh" for job in jobs}
scripts["project-zomboid-update"] = "/opt/server-tools/projects/project-zomboid/update/check-update.sh"
if sys.argv[1] == "read-job-inventory":
    print(json.dumps({job: {"enabled": job not in disabled, "script": scripts[job],
                            "activation_reason": disabled.get(job, "enabled")} for job in jobs}))
    sys.exit(0)
values = {job + "." + key: value for job in jobs
          for key, value in (("user", "root" if job in ("mount-check", "debian-update", "project-zomboid-update") or job.startswith("monitoring-proxmox") else "server-tools"),
                             ("timeout", "600" if job == "mount-check" else "0" if job == "debian-update" else "1800" if job == "project-zomboid-update" else "15"),
                             ("expected_duration_s", "120" if job == "debian-update" else "null"))}
values["monitoring-system.failed_units"] = "false"
if os.environ.get("RESET_CHECK_CHANGE") == "1":
    marker = Path(__file__).with_name("plan-read")
    if marker.exists():
        values["debian-update.timeout"] = "99"
    else:
        marker.touch()
print(json.dumps({"jobs":values,"monitoring_profile":"lxc","activation_reasons":{job:disabled.get(job,"enabled") for job in jobs},"launch_tokens":{job:"token" for job in jobs if job not in disabled}}))
PYPLAN
cat > "$fixture/run-job.sh" <<'SHRUN'
#!/usr/bin/env bash
jq -cn --args '$ARGS.positional' -- "$@" >> "$RESET_CHECK_CAPTURE"
exit "${RESET_CHECK_EXIT:-0}"
SHRUN
menu="$fixture/monitoring-reset.sh"
# Empty input, back, unknown input, unsupported components, rejection and EOF
# at confirmation must never invoke the capture sink.
for input in '' $'0\n' $'4\n0\n0\n' $'1\nn\n2\nn\n3\nn\n7\nn\n9\nn\n11\nn\n12\nn\n13\n0\n0\n' \
        $'4\n1\nn\n0\n' $'5\n1\n\n0\n' $'8\n2\n' \
        $'4\n2\n/dev/../invalid\n0\n' $'bad\n999999999999999999999\n0\n'; do
    printf '%s' "$input" | bash "$menu" --interactive >/dev/null 2>&1
    [[ ! -e "$RESET_TEST_CAPTURE" && ! -e "$RESET_CHECK_CAPTURE" ]]
done
# Each approved selection sends exactly its displayed target, using the
# configured option or a manually chosen option for an absent object.
output=$(printf '5\n1\nj\n6\n1\nj\n4\n2\n/dev/removed\nja\n10\n1\nJ\n8\n2\nj\n0\n' | bash "$menu")
grep -Fq 'example.service (inactive)' <<< "$output"
grep -Fq '/mnt/example space (critical)' <<< "$output"
jq -es '
    length == 5 and
    .[0].details.services == [{name:"example.service",expected:"inactive",active:"inactive",sub:"dead",load:"loaded",status:"ok"}] and
    .[1].details.paths == [{path:"/mnt/example space",configured_severity:"critical",status:"ok",exists:true}] and
    .[2].details.disks[0].device == "/dev/removed" and
    .[3].details.arrays[0].name == "md127" and
    .[4].details.reboot_required == false
' "$RESET_TEST_CAPTURE" >/dev/null
rm -f -- "$RESET_TEST_CAPTURE"
printf '5\n2\nremoved.service\n1\nj\n6\n2\n/old mount\n2\nj\n0\n' | bash "$menu" >/dev/null
jq -es 'length == 2 and .[0].details.services[0].expected == "active"
    and .[1].details.paths[0].path == "/old mount"
    and .[1].details.paths[0].configured_severity == "error"' "$RESET_TEST_CAPTURE" >/dev/null
echo 'Guided reset menu, target discovery, cancellation and captured publication tests passed (offline).'

# Every previously unavailable component invokes the same real runner, and
# selecting a job does not require that the scheduler has enabled it.
printf '1\nj\n2\nj\n3\nj\n7\nj\n9\nj\n11\nj\n12\nj\n13\n11\nj\n0\n' | bash "$menu" >/dev/null
jq -es '
  map(.[0]) == ["monitoring-cpu","monitoring-memory","monitoring-filesystem","mount-check",
               "monitoring-io","monitoring-proxmox","monitoring-proxmox-storage","monitoring-system"]
  and all(.[]; length==15 and .[14]=="lxc" and .[1]==("/opt/server-tools/jobs/"+.[0]+"/run.sh")
      and .[4:7]==["null","0",""] and (.[7]|test("^[0-9]+$"))
      and (.[8]|test("^[0-9a-f-]{36}$")) and .[9:13]==["true","null","","true"])
  and .[3][2:4]==["root","600"] and .[7][13]=="false"
' "$RESET_CHECK_CAPTURE" >/dev/null
rm -f -- "$RESET_CHECK_CAPTURE"
bash "$menu" mount-check | jq -e '.action=="run_check" and .enabled==false and .activation_reason=="no_targets" and .repairs_allowed==false' >/dev/null
[[ ! -e "$RESET_CHECK_CAPTURE" ]]
bash "$menu" mount-check --apply >/dev/null
jq -e '.[0]=="mount-check" and .[12]=="true"' "$RESET_CHECK_CAPTURE" >/dev/null
rm -f -- "$RESET_CHECK_CAPTURE"
# Other jobs use the actual registered script, even when not enabled.
# Preview and cancelled menu selection cannot execute the workload.
bash "$menu" check debian-update | jq -e '.execution_mode=="registered_workload" and .repairs_allowed==true and .enabled==false and .activation_reason=="job_disabled" and .user=="root" and .timeout_s==0 and .expected_duration_s==120' >/dev/null
printf '13\n15\nn\n0\n' | bash "$menu" >/dev/null
[[ ! -e "$RESET_CHECK_CAPTURE" ]]
bash "$menu" check debian-update --apply >/dev/null
printf '13\n16\nj\n0\n' | bash "$menu" >/dev/null
jq -es '
    length==2 and .[0][0:5]==["debian-update","/opt/server-tools/jobs/debian-update/run.sh","root","0","null"]
    and .[0][9:13]==["true","120","","true"]
    and .[1][0:5]==["project-zomboid-update","/opt/server-tools/projects/project-zomboid/update/check-update.sh","root","1800","null"]
    and .[1][9:13]==["true","null","","true"]
' "$RESET_CHECK_CAPTURE" >/dev/null
rm -f -- "$RESET_CHECK_CAPTURE"
for target in unknown /bin/sh '../debian-update'; do
    if bash "$menu" check "$target" --apply >/dev/null 2>&1; then
        echo "Unregistered or invalid job allowed" >&2
        exit 1
    fi
done
[[ ! -e "$RESET_CHECK_CAPTURE" ]]
# A configuration change between preview and locked revalidation aborts.
if RESET_CHECK_CHANGE=1 bash "$menu" check debian-update --apply >/dev/null 2>&1; then
    echo "Changed execution plan accepted" >&2
    exit 1
fi
[[ ! -e "$RESET_CHECK_CAPTURE" ]]
set +e
RESET_CHECK_EXIT=100 bash "$menu" check debian-update --apply >/dev/null 2>&1
rc=$?
set -e
[[ "$rc" == 100 ]]
set +e
RESET_CHECK_EXIT=75 bash "$menu" check monitoring-cpu --apply >/dev/null 2>&1
rc=$?
set -e
[[ "$rc" == 75 ]]
echo 'Real check menu and one-shot runner contract passed (offline).'

# Job reset is a separate operator event, never a runner invocation.
rm -f -- "$RESET_TEST_CAPTURE" "$RESET_CHECK_CAPTURE"
[[ $(bash "$menu" --version) == 1.2.0 ]]
for input in $'14\n0\n0\n' $'14\n1\nn\n0\n' $'14\n1\n'; do
    printf '%s' "$input" | bash "$menu" >/dev/null 2>&1
    [[ ! -e "$RESET_TEST_CAPTURE" && ! -e "$RESET_CHECK_CAPTURE" ]]
done
for target in debian-update project-zomboid-update; do
    preview=$(bash "$menu" job "$target")
    jq -e --arg job "$target" '
        .service=="job-run" and .category=="info" and .exit_code==0
        and .details=={job_id:$job,manual_reset:true,run_status:"manual_reset",reason:"operator-override"}
    ' <<< "$preview" >/dev/null
    [[ ! -e "$RESET_TEST_CAPTURE" && ! -e "$RESET_CHECK_CAPTURE" ]]
    event=$(mqtt_build_event info job-run "$(jq -r '.message' <<< "$preview")" 0 "$(jq -c '.details' <<< "$preview")")
    jq -e --arg job "$target" '
        .db.job_id==$job and .db.run_status=="manual_reset" and .db.reason=="operator-override"
        and .details.manual_reset==true and
        (.db | has("run_id") or has("scheduled_at") or has("started_at") or has("finished_at") or has("duration_s") | not)
    ' <<< "$event" >/dev/null
done
for target in unknown /bin/sh '../debian-update'; do
    ! bash "$menu" job "$target" --apply >/dev/null 2>&1 || exit 1
done
! bash "$menu" job debian-update extra --apply >/dev/null 2>&1 || exit 1
[[ ! -e "$RESET_TEST_CAPTURE" && ! -e "$RESET_CHECK_CAPTURE" ]]
bash "$menu" job debian-update --apply >/dev/null
printf '14\n1\nj\n0\n' | bash "$menu" >/dev/null
# debian-update sorts first in this fixture.
jq -es 'length==2 and all(.[]; .target=="debian-update" and .service=="job-run" and .details.run_status=="manual_reset")' "$RESET_TEST_CAPTURE" >/dev/null
[[ ! -e "$RESET_CHECK_CAPTURE" ]]
echo 'Manual job reset CLI, menu, validation and MQTT contract passed (offline).'
# Exercise the real publisher and job-specific lock in an isolated copy.
python3 -I -B - "$reset" "$fixture/publish-reset.sh" <<'PY'
from pathlib import Path
import sys
src, target = map(Path, sys.argv[1:])
root = target.parent
s = src.read_text().replace("(( EUID == 0 ))", "true")
for old, new in (("/run/server-tools/locks", str(root / "locks")),
                 ("/var/lib/server-tools/bootstrap/checkout-incomplete", str(root / "checkout-incomplete")),
                 ("/opt/server-tools/scheduler/configuration.py", str(root / "configuration.py")),
                 ("/opt/server-tools/lib/output.sh", str(root / "output.sh"))):
    s = s.replace(old, new)
target.write_text(s)
PY
export RESET_PUBLISH_CAPTURE="$fixture/wire-events"
cat > "$fixture/output.sh" <<'SINK'
output_ready() { return 0; }
output_build_event() {
    [[ -z "${SERVER_TOOLS_JOB_ID:-}" && -z "${SERVER_TOOLS_RUN_ID:-}" && -z "${SERVER_TOOLS_SCHEDULED_AT:-}" ]] || return 1
    jq -cn --arg category "$1" --arg service "$2" --arg message "$3" --argjson code "$4" --argjson details "$5" \
       '{category:$category,service:$service,message:$message,exit_code:$code,details:$details}'
}
output_publish_prepared() {
    [[ "${RESET_TEST_PUBLISH_FAIL:-0}" == 0 ]] || return 1
    printf '%s\n' "$1" >> "$RESET_PUBLISH_CAPTURE"
}
SINK
publishing="$fixture/publish-reset.sh"
(
    exec 7>"$fixture/locks/job-debian-update.lock"
    flock -n 7
    if bash "$publishing" job debian-update --apply >/dev/null 2>&1; then exit 1; fi
    [[ ! -e "$RESET_PUBLISH_CAPTURE" ]]
)
# Taking the generic job-run lock must not block a different registered job.
(
    exec 7>"$fixture/locks/job-job-run.lock"
    flock -n 7
    SERVER_TOOLS_JOB_ID=stale SERVER_TOOLS_RUN_ID=stale SERVER_TOOLS_SCHEDULED_AT=stale \
        bash "$publishing" job debian-update --apply >/dev/null
)
jq -es 'length==1 and .[0].details.job_id=="debian-update" and .[0].details.run_status=="manual_reset"' "$RESET_PUBLISH_CAPTURE" >/dev/null
if RESET_TEST_PUBLISH_FAIL=1 bash "$publishing" job debian-update --apply >/dev/null 2>&1; then exit 1; fi
[[ $(wc -l < "$RESET_PUBLISH_CAPTURE") == 1 && ! -e "$RESET_CHECK_CAPTURE" ]]
echo 'Real job-reset publisher, target lock, cleared run context and failed acknowledgement passed (offline).'
