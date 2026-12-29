#!/usr/bin/env bash
# Offline integration test: actual runner/collector wrappers with private
# paths and a broker capture. No installed jobs, mounts, or MQTT are used.
set -Eeuo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
fixture=$(mktemp -d)
trap 'rm -rf -- "$fixture"' EXIT
export CHECK_TEST_EVENTS="$fixture/events"
export CHECK_TEST_REPAIR="$fixture/repair-attempt"
mkdir -p "$fixture/repo/jobs/mount-check" "$fixture/repo/lib" "$fixture/locks" "$fixture/logs"
touch "$fixture/locks/repository.lock"
python3 -I -B - "$repo" "$fixture" <<'PY'
from pathlib import Path
import sys
repo, f = map(Path, sys.argv[1:])
def copied(path, edits=()):
    content = (repo / path).read_text()
    for old, new in edits:
        assert old in content, old
        content = content.replace(old, new)
    for old, new in (("/opt/server-tools", str(f / "repo")),
                     ("/run/server-tools/locks", str(f / "locks")),
                     ("/var/log/server-tools/jobs", str(f / "logs")),
                     ("/var/lib/server-tools/bootstrap/checkout-incomplete", str(f / "incomplete"))):
        content = content.replace(old, new)
    target = f / "repo" / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)
# Only in the isolated test copy, replace installation/root ownership guards
# so the same integration tests can run as an unprivileged CI account.
copied("scheduler/run-job.sh", [
    ('[[ $EUID == 0 ]]', 'true'),
    ('install -d -o root -g root -m 700 "$runtime" "$logdir"', 'mkdir -p "$runtime" "$logdir"'),
    ('safe_job_path "$script" || exit 2', '[[ -f "$script" ]] || exit 2'),
])
copied("jobs/mount-check/run.sh", [
    ('[[ $EUID == 0 ]]', 'true'),
    ('FSTAB=/etc/fstab', f'FSTAB={f / "fstab"}'),
    ('repair_mount() {', 'repair_mount() {\n    touch "$CHECK_TEST_REPAIR"; return 99'),
])
copied("lib/monitoring-run.sh")
copied("jobs/monitoring-cpu/run.sh")
copied("jobs/monitoring-proxmox/run.sh", [
    ('[[ $EUID == 0 ]]', 'true'),
    ('/usr/bin/pvesh', str(f / "pvesh")),
    ('/etc/pve', str(f / "pve")),
])
PY
cat > "$fixture/repo/lib/output.sh" <<'OUTPUT'
output_ready() { return "${CHECK_TEST_READY:-0}"; }
output_build_event() {
    jq -cn --arg category "$1" --arg service "$2" --arg message "$3" --argjson rc "$4" --argjson details "$5"         '{category:$category,service:$service,message:$message,exit_code:$rc,details:$details}'
}
output_publish_prepared() {
    if [[ "${CHECK_TEST_FAIL_TERMINAL:-0}" == 1 ]] && jq -e '.service=="job-run" and .message=="success"' <<< "$1" >/dev/null; then
        return 1
    fi
    printf '%s\n' "$1" >> "$CHECK_TEST_EVENTS"
}
output_publish_event() { output_publish_prepared "$(output_build_event "$@")" || true; }
OUTPUT
runner="$fixture/repo/scheduler/run-job.sh"
mount_script="$fixture/repo/jobs/mount-check/run.sh"
run_mount() {
    bash "$runner" mount-check "$mount_script" root 10 null 0 "" "$(date +%s)" "$(cat /proc/sys/kernel/random/uuid)" true null "" true true
}
cat > "$fixture/fstab" <<'FSTAB'
/dev/sda1 / ext4 defaults 0 1
/dev/sda2 none swap sw 0 0
/dev/sr0 /media/cdrom0 udf,iso9660 user,noauto 0 0
FSTAB
run_mount
jq -es '
    (map(select(.service=="mount-check")) | length==1 and
      .[0].category=="info" and .[0].exit_code==0 and .[0].details.checked==0
      and .[0].details.reason=="no_mountpoints" and .[0].details.failed==[])
    and (map(select(.service=="job-run" and .message=="success"))|length==1)
' "$CHECK_TEST_EVENTS" >/dev/null
[[ ! -e "$CHECK_TEST_REPAIR" ]]
# A genuinely absent configured mount must report an error, never repair it.
rm -f -- "$CHECK_TEST_EVENTS"
printf '/dev/example %s ext4 defaults 0 0\n' "$fixture/unmounted" >> "$fixture/fstab"
set +e
run_mount
rc=$?
set -e
[[ "$rc" == 1 && ! -e "$CHECK_TEST_REPAIR" ]]
jq -es --arg mount "$fixture/unmounted" '
    (map(select(.service=="mount-check"))|length==1 and .[0].category=="error"
        and .[0].details.failed==[$mount] and .[0].details.repaired==[])
    and (map(select(.service=="job-run" and .message=="failed"))|length==1)
' "$CHECK_TEST_EVENTS" >/dev/null
# A busy job never masquerades as a successful manual check.
rm -f -- "$CHECK_TEST_EVENTS"
(
    flock -n 7
    set +e
    run_mount
    rc=$?
    set -e
    [[ "$rc" == 75 ]]
) 7>"$fixture/locks/job-mount-check.lock"
jq -es 'length==1 and .[0].service=="job-run" and .[0].message=="skipped"' "$CHECK_TEST_EVENTS" >/dev/null
# A successful check whose completion report was not acknowledged is not
# reported as an acknowledged successful invocation.
rm -f -- "$CHECK_TEST_EVENTS"
sed -i '$d' "$fixture/fstab"
set +e
CHECK_TEST_FAIL_TERMINAL=1 run_mount
rc=$?
set -e
[[ "$rc" == 1 ]]
jq -es 'map(select(.service=="mount-check" and .exit_code==0))|length==1' "$CHECK_TEST_EVENTS" >/dev/null
# The configured profile reaches both timeout and direct executions. Mock
# runuser only inside the private runner copy, clearing inherited profile
# first so the explicit env argument must be present after user switching.
mkdir -p "$fixture/repo/jobs/profile-probe"
cat > "$fixture/repo/jobs/profile-probe/run.sh" <<'PROBE'
printf 'observed-profile=%s\n' "${SERVER_TOOLS_MONITORING_PROFILE:-missing}"
PROBE
cat > "$fixture/runuser" <<'RUNUSER'
#!/usr/bin/env bash
[[ "$1" == -u && "$3" == -- ]] || exit 2
shift 3
unset SERVER_TOOLS_MONITORING_PROFILE
exec "$@"
RUNUSER
chmod +x "$fixture/runuser"
sed -i "s|/usr/sbin/runuser|$fixture/runuser|g" "$runner"
for user in root nobody; do
    for timeout in 0 10; do
        for profile in lxc proxmox enabled disabled; do
            expected="$profile"
            [[ "$profile" != disabled ]] || expected=unknown
            rm -f -- "$fixture/logs/profile-probe.log"
            bash "$runner" profile-probe "$fixture/repo/jobs/profile-probe/run.sh" "$user" "$timeout" null 0 "" "$(date +%s)" "$(cat /proc/sys/kernel/random/uuid)" true null "" true true "$profile"
            grep -Fxq "observed-profile=$expected" "$fixture/logs/profile-probe.log"
        done
    done
done
# An unconfigured SMART check publishes the explicit empty observation only
# in manual mode, reusing the normal collector result rather than inventing a disk.
cat > "$fixture/repo/lib/monitoring-collect.py" <<'PYCOLLECT'
import json
print(json.dumps({"category":"info","collection_status":"not_configured","disks":[],"violations":[]}))
PYCOLLECT
rm -f -- "$CHECK_TEST_EVENTS"
SERVER_TOOLS_MANUAL_CHECK=false bash -c 'source "$1"; monitoring_run smart' _ "$fixture/repo/lib/monitoring-run.sh"
[[ ! -e "$CHECK_TEST_EVENTS" ]]
SERVER_TOOLS_MANUAL_CHECK=true bash -c 'source "$1"; monitoring_run smart' _ "$fixture/repo/lib/monitoring-run.sh"
jq -es 'length==1 and .[0].service=="monitoring-smart" and .[0].category=="info" and .[0].details.disks==[] and .[0].details.collection_status=="not_configured"' "$CHECK_TEST_EVENTS" >/dev/null
# No fabricated CPU health or cluster identity: keep the actual category,
# and explicitly distinguish an absent Proxmox environment from a fault.
cat > "$fixture/repo/lib/system-monitor-config.py" <<'PYTHRESH'
print("{}")
PYTHRESH
cat > "$fixture/repo/jobs/monitoring-cpu/collect.py" <<'PYCPU'
import json
print(json.dumps({"category":"critical","collection_status":"ok","cpu_usage_percent":99,
                  "violations":[{"metric":"cpu_usage_percent","severity":"critical"}]}))
PYCPU
cat > "$fixture/repo/jobs/monitoring-proxmox/collect.py" <<'PYPVE'
raise SystemExit(3)
PYPVE
rm -f -- "$CHECK_TEST_EVENTS"
SERVER_TOOLS_MANUAL_CHECK=true bash "$fixture/repo/jobs/monitoring-cpu/run.sh"
SERVER_TOOLS_MANUAL_CHECK=false bash "$fixture/repo/jobs/monitoring-proxmox/run.sh"
SERVER_TOOLS_MANUAL_CHECK=true bash "$fixture/repo/jobs/monitoring-proxmox/run.sh"
SERVER_TOOLS_MANUAL_CHECK=true bash "$fixture/repo/jobs/monitoring-proxmox/run.sh" storage
jq -es 'length==3 and .[0].category=="critical" and .[0].details.cpu_usage_percent==99
        and .[1].service=="monitoring-proxmox" and .[2].service=="monitoring-proxmox-storage"
        and all(.[1:][]; .category=="info" and .details.collection_status=="not_applicable"
                and (.details|has("cluster_id")|not))' "$CHECK_TEST_EVENTS" >/dev/null
# A partial Proxmox installation is unknown, not a healthy absent scope.
touch "$fixture/pvesh"
set +e
SERVER_TOOLS_MANUAL_CHECK=true bash "$fixture/repo/jobs/monitoring-proxmox/run.sh"
rc=$?
set -e
[[ "$rc" == 1 ]]
tail -n1 "$CHECK_TEST_EVENTS" | jq -e '.category=="error" and .details.collection_status=="unknown"' >/dev/null
echo 'Manual runner, no-targets, real failure, no repair, busy lock, broker acknowledgement and collector publication tests passed (offline).' 
