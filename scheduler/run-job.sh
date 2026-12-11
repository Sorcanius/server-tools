#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
unset BASH_ENV ENV CDPATH
cd /

[[ $EUID == 0 ]] || { echo "server-tools job-runner: root required" >&2; exit 1; }

job_id="${1:?job id required}"
script="${2:?script required}"
run_user="${3:-server-tools}"
timeout_seconds="${4:-0}"
nominal_interval_seconds="${5:-null}"
due_epoch="${6:-0}"
launch_token="${7:-}"

[[ "$job_id" =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]*$ ]] || { echo "invalid job id" >&2; exit 2; }
[[ "$timeout_seconds" =~ ^(0|[1-9][0-9]{0,6})$ ]] || { echo "invalid timeout" >&2; exit 2; }
if [[ "$nominal_interval_seconds" != null ]]; then
    [[ "$nominal_interval_seconds" =~ ^[1-9][0-9]{0,4}$ ]] && (( nominal_interval_seconds <= 86400 )) || { echo "invalid nominal interval" >&2; exit 2; }
fi
export SERVER_TOOLS_JOB_INTERVAL_SECONDS="$nominal_interval_seconds"
[[ "$script" == /opt/server-tools/* && -f "$script" && ! -L "$script" && $(realpath -e -- "$script") == "$script" ]] || { echo "job script unavailable: $script" >&2; exit 2; }
id "$run_user" >/dev/null 2>&1 || { echo "job user missing: $run_user" >&2; exit 2; }

runtime=/run/server-tools/locks
logdir=/var/log/server-tools/jobs
install -d -o root -g root -m 700 "$runtime" "$logdir"
logfile="$logdir/$job_id.log"
lockfile="$runtime/job-$job_id.lock"

# Automatic offsets wait only for the residual seconds, outside all locks.
[[ "$due_epoch" =~ ^[0-9]{1,12}$ ]] || exit 2
if [[ -n "$launch_token" && ! "$launch_token" =~ ^[0-9a-f]{64}$ ]]; then exit 2; fi
remaining=$((due_epoch-$(date +%s)))
if (( remaining > 59 )); then
    echo "server-tools job-runner: unexpected future due time" >&2
    exit 2
fi
if (( remaining > 0 )); then sleep "$remaining"; fi

exec 8<>/run/server-tools/locks/repository.lock
flock -s 8
p="$script"
while [[ "$p" != / ]]; do
    [[ ! -L "$p" && $(stat -c %u -- "$p") == 0 ]] || exit 2
    m=$(stat -c %a -- "$p")
    (( (8#$m & 0022) == 0 )) || exit 2
    p=$(dirname -- "$p")
done
# Recheck effective enablement and execution settings after waiting and sync.
if [[ -n "$launch_token" ]]; then
    current=$(/usr/bin/python3 -I -B /opt/server-tools/scheduler/configuration.py read) || exit 2
    current_token=$(jq -r --arg job "$job_id" '.launch_tokens[$job] // empty' <<< "$current")
    if [[ "$current_token" != "$launch_token" ]]; then
        printf '%s job=%s status=skipped reason=configuration-changed\n' "$(date --iso-8601=seconds)" "$job_id" >> "$logfile"
        exit 0
    fi
fi
exec 9>"$lockfile"
if ! flock -n 9; then
    printf '%s job=%s status=skipped reason=already-running\n' "$(date --iso-8601=seconds)" "$job_id" >> "$logfile"
    exit 0
fi

start_epoch=$(date +%s)
printf '%s job=%s status=started user=%s script=%s\n' "$(date --iso-8601=seconds)" "$job_id" "$run_user" "$script" >> "$logfile"

run_command() {
    if [[ "$run_user" == root ]]; then
        /usr/bin/bash "$script"
    else
        /usr/sbin/runuser -u "$run_user" -- /usr/bin/env "SERVER_TOOLS_JOB_INTERVAL_SECONDS=$nominal_interval_seconds" /usr/bin/bash "$script"
    fi
}

set +e
if (( timeout_seconds > 0 )); then
    timeout --signal=TERM --kill-after=60s "$timeout_seconds" bash -c '
        script=$1
        run_user=$2
        interval_s=$3
        if [[ "$run_user" == root ]]; then
            exec /usr/bin/bash "$script"
        else
            exec /usr/sbin/runuser -u "$run_user" -- /usr/bin/env "SERVER_TOOLS_JOB_INTERVAL_SECONDS=$interval_s" /usr/bin/bash "$script"
        fi
    ' _ "$script" "$run_user" "$nominal_interval_seconds" >> "$logfile" 2>&1
    rc=$?
else
    run_command >> "$logfile" 2>&1
    rc=$?
fi
set -e

end_epoch=$(date +%s)
duration=$((end_epoch-start_epoch))
printf '%s job=%s status=finished exit_code=%s duration_seconds=%s\n' "$(date --iso-8601=seconds)" "$job_id" "$rc" "$duration" >> "$logfile"
exit "$rc"
