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
nominal_slot="${8:-}"
run_id="${9:-}"
run_telemetry="${10:-false}"
expected_duration="${11:-null}"
launch_proof="${12:-}"
manual_check="${13:-false}"
manual_failed_units="${14:-true}"
manual_monitoring_profile="${15:-unknown}"

[[ "$job_id" =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]*$ ]] || { echo "invalid job id" >&2; exit 2; }
[[ "$timeout_seconds" =~ ^(0|[1-9][0-9]{0,6})$ ]] || { echo "invalid timeout" >&2; exit 2; }
if [[ "$nominal_interval_seconds" != null ]]; then
    [[ "$nominal_interval_seconds" =~ ^[1-9][0-9]{0,4}$ ]] && (( nominal_interval_seconds <= 86400 )) || { echo "invalid nominal interval" >&2; exit 2; }
fi
[[ "$manual_check" == true || "$manual_check" == false ]] || exit 2
[[ "$manual_failed_units" == true || "$manual_failed_units" == false ]] || exit 2
export SERVER_TOOLS_MANUAL_CHECK="$manual_check"
export SERVER_TOOLS_FAILED_UNITS=true
export SERVER_TOOLS_MONITORING_PROFILE=unknown
if [[ "$manual_check" == true ]]; then
    # A real, immediate operator-requested check, not a scheduled dispatch.
    [[ "$run_telemetry" == true && -n "$run_id" && -n "$nominal_slot" &&
       -z "$launch_token" && -z "$launch_proof" && "$due_epoch" == 0 &&
       "$nominal_interval_seconds" == null ]] || exit 2
    export SERVER_TOOLS_FAILED_UNITS="$manual_failed_units"
    case "$manual_monitoring_profile" in
        enabled|lxc|proxmox) export SERVER_TOOLS_MONITORING_PROFILE="$manual_monitoring_profile" ;;
        unknown|disabled) ;; # Operator-requested check, even with group disabled.
        *) exit 2 ;;
    esac
fi
export SERVER_TOOLS_JOB_INTERVAL_SECONDS="$nominal_interval_seconds"
unset SERVER_TOOLS_JOB_ID SERVER_TOOLS_RUN_ID SERVER_TOOLS_SCHEDULED_AT SERVER_TOOLS_RUN_TELEMETRY
[[ "$run_telemetry" == true || "$run_telemetry" == false ]] || exit 2
[[ "$expected_duration" == null || "$expected_duration" =~ ^[1-9][0-9]{0,6}$ ]] || exit 2
if [[ -n "$run_id" || -n "$nominal_slot" ]]; then
    [[ "$run_id" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$ && "$nominal_slot" =~ ^[0-9]{1,12}$ ]] || exit 2
    scheduled_at=$(date -u -d "@$nominal_slot" --iso-8601=seconds) || exit 2
    export SERVER_TOOLS_JOB_ID="$job_id" SERVER_TOOLS_RUN_ID="$run_id" SERVER_TOOLS_SCHEDULED_AT="$scheduled_at"
else
    run_telemetry=false
fi
export SERVER_TOOLS_RUN_TELEMETRY="$run_telemetry"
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
[[ ! -e /var/lib/server-tools/bootstrap/checkout-incomplete && ! -L /var/lib/server-tools/bootstrap/checkout-incomplete ]] || exit 2
# Inspect all ancestors after waiting, under the same repository lock.
# One stat process replaces per-component stat/stat/dirname calls.
safe_job_path() {
    local p=$1 metadata owner m count=0
    local -a paths=()
    [[ -f "$p" && ! -L "$p" ]] || return 1
    while [[ "$p" != / ]]; do
        [[ ! -L "$p" ]] || return 1
        paths+=("$p")
        p=${p%/*}
        [[ -n "$p" ]] || p=/
    done
    metadata=$(stat -c '%u:%a' -- "${paths[@]}") || return 1
    while IFS=: read -r owner m; do
        [[ "$owner" == 0 && "$m" =~ ^[0-7]{1,4}$ ]] || return 1
        (( (8#$m & 0022) == 0 )) || return 1
        count=$((count+1))
    done <<< "$metadata"
    (( count == ${#paths[@]} ))
}
safe_job_path "$script" || exit 2
# Publish bounded lifecycle events. No raw job output or credentials.
publish_run() {
    [[ "$run_telemetry" == true ]] || return 0
    local status=$1 rc=$2 started=$3 finished=$4 elapsed=$5 reason=$6 category=info details
    case "$status" in failed|timeout) category=error;; success) category=success;; esac
    details=$(jq -cn --arg status "$status" --arg started "$started" --arg finished "$finished" \
        --argjson elapsed "$elapsed" --argjson timeout "$timeout_seconds" \
        --argjson expected "$expected_duration" --arg reason "$reason" \
        '{run_status:$status,started_at:(if $started=="" then null else $started end),
          finished_at:(if $finished=="" then null else $finished end),duration_s:$elapsed,
          timeout_s:$timeout,expected_duration_s:$expected,
          reason:(if $reason=="" then null else $reason end)}') || { [[ "$manual_check" == false ]]; return; }
    if ! timeout --signal=TERM --kill-after=2s 5s /usr/bin/bash -c '
        source /opt/server-tools/lib/output.sh
        if output_ready; then
            payload=$(output_build_event "$1" job-run "$2" "$3" "$4") || exit 1
            output_publish_prepared "$payload"
        else
            rc=$?
            [[ "$rc" == 2 && "$SERVER_TOOLS_MANUAL_CHECK" != true ]]
        fi
    ' _ "$category" "$status" "$rc" "$details" >> "$logfile" 2>&1; then
        echo "server-tools job-runner: lifecycle publish failed or timed out" >> "$logfile"
        [[ "$manual_check" == false ]] || return 1
    fi
}
# Recheck effective enablement and execution settings after waiting and sync.
if [[ -n "$launch_token" ]]; then
    if [[ -n "$launch_proof" ]]; then
        checker=/opt/server-tools/scheduler/launch_check.py
        safe_job_path "$checker" || exit 2
        current=$(/usr/bin/python3 -I -B -S "$checker" "$job_id" "$launch_token" "$launch_proof") || exit 2
    else
        # Compatibility for older/manual runner invocations without a proof.
        current=$(/usr/bin/python3 -I -B -S /opt/server-tools/scheduler/configuration.py check-job "$job_id") || exit 2
    fi
    IFS='|' read -r current_token failed_units monitoring_profile <<< "$current" || exit 2
    if [[ "$current_token" != "$launch_token" ]]; then
        printf '%s job=%s status=skipped reason=configuration-changed\n' "$(date --iso-8601=seconds)" "$job_id" >> "$logfile"
        publish_run skipped 0 "" "$(date -u --iso-8601=seconds)" null configuration-changed
        exit 0
    fi
    case "$monitoring_profile" in
        disabled|enabled|lxc|proxmox) ;;
        *) echo "server-tools job-runner: invalid monitoring profile" >&2; exit 2 ;;
    esac
    export SERVER_TOOLS_FAILED_UNITS="$failed_units"
    export SERVER_TOOLS_MONITORING_PROFILE="$monitoring_profile"
fi
exec 9>"$lockfile"
if ! flock -n 9; then
    printf '%s job=%s status=skipped reason=already-running\n' "$(date --iso-8601=seconds)" "$job_id" >> "$logfile"
    publish_run skipped 0 "" "$(date -u --iso-8601=seconds)" null already-running || true
    [[ "$manual_check" == false ]] || exit 75
    exit 0
fi

start_epoch=$(date +%s)
started_at=$(date -u -d "@$start_epoch" --iso-8601=seconds)
start_publisher=
if [[ "$run_telemetry" == true ]]; then
    publish_run running 0 "$started_at" "" null "" &
    start_publisher=$!
fi
printf '%s job=%s status=started user=%s script=%s\n' "$(date --iso-8601=seconds)" "$job_id" "$run_user" "$script" >> "$logfile"

run_command() {
    if [[ "$run_user" == root ]]; then
        /usr/bin/bash "$script"
    else
        /usr/sbin/runuser -u "$run_user" -- /usr/bin/env "SERVER_TOOLS_JOB_INTERVAL_SECONDS=$nominal_interval_seconds" "SERVER_TOOLS_JOB_ID=${SERVER_TOOLS_JOB_ID:-}" "SERVER_TOOLS_RUN_ID=${SERVER_TOOLS_RUN_ID:-}" "SERVER_TOOLS_SCHEDULED_AT=${SERVER_TOOLS_SCHEDULED_AT:-}" "SERVER_TOOLS_RUN_TELEMETRY=$run_telemetry" "SERVER_TOOLS_FAILED_UNITS=$SERVER_TOOLS_FAILED_UNITS" "SERVER_TOOLS_MONITORING_PROFILE=$SERVER_TOOLS_MONITORING_PROFILE" "SERVER_TOOLS_MANUAL_CHECK=$SERVER_TOOLS_MANUAL_CHECK" /usr/bin/bash "$script"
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
            exec /usr/sbin/runuser -u "$run_user" -- /usr/bin/env "SERVER_TOOLS_JOB_INTERVAL_SECONDS=$interval_s" "SERVER_TOOLS_JOB_ID=${SERVER_TOOLS_JOB_ID:-}" "SERVER_TOOLS_RUN_ID=${SERVER_TOOLS_RUN_ID:-}" "SERVER_TOOLS_SCHEDULED_AT=${SERVER_TOOLS_SCHEDULED_AT:-}" "SERVER_TOOLS_RUN_TELEMETRY=${SERVER_TOOLS_RUN_TELEMETRY:-false}" "SERVER_TOOLS_FAILED_UNITS=$SERVER_TOOLS_FAILED_UNITS" "SERVER_TOOLS_MONITORING_PROFILE=$SERVER_TOOLS_MONITORING_PROFILE" "SERVER_TOOLS_MANUAL_CHECK=$SERVER_TOOLS_MANUAL_CHECK" /usr/bin/bash "$script"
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
if (( duration < 0 )); then duration=0; fi
printf '%s job=%s status=finished exit_code=%s duration_seconds=%s\n' "$(date --iso-8601=seconds)" "$job_id" "$rc" "$duration" >> "$logfile"
if [[ -n "$start_publisher" ]]; then wait "$start_publisher" || true; fi
status=failed
reason=nonzero-exit
if (( rc == 0 )); then
    status=success
    reason=""
elif (( timeout_seconds > 0 && (rc == 124 || (rc == 137 && duration >= timeout_seconds)) )); then
    # GNU timeout conventional exit codes can also originate in the job itself.
    status=timeout
    reason=timeout-exit-code
fi
if ! publish_run "$status" "$rc" "$started_at" "$(date -u -d "@$end_epoch" --iso-8601=seconds)" "$duration" "$reason"; then
    # Keep a real job failure code; otherwise make an unconfirmed manual
    # completion distinguishable from a successful acknowledged check.
    (( rc != 0 )) || rc=1
fi
exit "$rc"
