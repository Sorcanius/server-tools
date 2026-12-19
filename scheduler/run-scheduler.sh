#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin

[[ $EUID == 0 ]] || { echo "server-tools scheduler: root required" >&2; exit 1; }

readonly repo=/opt/server-tools
readonly jobs_file="$repo/config/jobs.conf"
readonly groups_file=/etc/server-tools/scheduler/scheduler-groups.conf
readonly overrides_file=/etc/server-tools/scheduler/jobs.local.conf
readonly state_dir=/var/lib/server-tools/scheduler
readonly runtime_dir=/run/server-tools/locks
readonly job_runner="$repo/scheduler/run-job.sh"

[[ -r "$jobs_file" && -x "$job_runner" ]] || exit 0
install -d -o root -g root -m 700 "$state_dir" "$runtime_dir" /var/log/server-tools/jobs

bool_true() {
    case "${1,,}" in 1|true|yes|on|enabled) return 0 ;; *) return 1 ;; esac
}

configuration=$(/usr/bin/python3 -I -B -S "$repo/scheduler/configuration.py" read-cached) || exit 1
# launch_tokens already incorporates validated group/job enablement and
# schedulability. All fields below are validated scalar configuration values.
job_rows=$(jq -er '
    . as $c | [.launch_tokens | to_entries[] | .key as $j |
        [$j, ($c.jobs[$j + ".schedule"] | gsub("\\s+"; " ")), $c.jobs[$j + ".random_delay"],
         $c.jobs[$j + ".timeout"], $c.jobs[$j + ".user"], .value,
         $c.jobs[$j + ".run_telemetry"], $c.jobs[$j + ".expected_duration_s"],
         $c.delay_plans[$j].source, ($c.intervals[$j] // "null"),
         ($c.delay_plans[$j].offset_s // 0)] | map(tostring) | join("|")]
    | join("\n")' <<< "$configuration") || exit 1
declare -A job_config=()
while IFS='|' read -r job rest; do
    [[ -n "$job" ]] || continue
    job_config[$job]=$rest
done <<< "$job_rows"

cron_atom_match() {
    local value=$1 atom=$2 min=$3 max=$4 base step lo hi
    step=1
    if [[ "$atom" == */* ]]; then
        base=${atom%/*}
        step=${atom##*/}
        [[ "$step" =~ ^[1-9][0-9]*$ ]] || return 1
    else
        base=$atom
    fi

    if [[ "$base" == "*" ]]; then
        lo=$min; hi=$max
    elif [[ "$base" =~ ^([0-9]+)-([0-9]+)$ ]]; then
        lo=$((10#${BASH_REMATCH[1]})); hi=$((10#${BASH_REMATCH[2]}))
    elif [[ "$base" =~ ^[0-9]+$ ]]; then
        lo=$((10#$base)); hi=$lo
    else
        return 1
    fi

    (( lo >= min && hi <= max && lo <= hi && value >= lo && value <= hi )) || return 1
    (( (value-lo) % step == 0 ))
}

cron_field_match() {
    local value=$1 spec=$2 min=$3 max=$4 atom
    IFS=',' read -r -a atoms <<< "$spec"
    for atom in "${atoms[@]}"; do
        cron_atom_match "$value" "$atom" "$min" "$max" && return 0
        if (( max == 7 && value == 0 )); then
            cron_atom_match 7 "$atom" "$min" "$max" && return 0
        fi
    done
    return 1
}

cron_matches() {
    local schedule=$1 epoch=$2 minute hour dom month dow dom_ok=1 dow_ok=1
    local f1 f2 f3 f4 f5 extra
    read -r f1 f2 f3 f4 f5 extra <<< "$schedule"
    [[ -n "$f1" && -n "$f2" && -n "$f3" && -n "$f4" && -n "$f5" && -z "${extra:-}" ]] || return 1
    # Bash's local-time conversion avoids five external date calls per slot.
    local calendar
    printf -v calendar '%(%M %H %d %m %w)T' "$epoch"
    read -r minute hour dom month dow <<< "$calendar"
    minute=$((10#$minute)); hour=$((10#$hour)); dom=$((10#$dom))
    month=$((10#$month)); dow=$((10#$dow))
    cron_field_match "$minute" "$f1" 0 59 || return 1
    cron_field_match "$hour" "$f2" 0 23 || return 1
    cron_field_match "$month" "$f4" 1 12 || return 1
    cron_field_match "$dom" "$f3" 1 31 && dom_ok=0 || true
    cron_field_match "$dow" "$f5" 0 7 && dow_ok=0 || true
    if [[ "$f3" == "*" && "$f5" == "*" ]]; then return 0; fi
    if [[ "$f3" == "*" ]]; then (( dow_ok == 0 )); return; fi
    if [[ "$f5" == "*" ]]; then (( dom_ok == 0 )); return; fi
    (( dom_ok == 0 || dow_ok == 0 ))
}

launch_job() {
    local job=$1 script=$2 user=$3 timeout_s=$4 stamp=$5 interval_s=$6 due=$7 token=$8 telemetry=$9 expected=${10} safe unit run_id
    IFS= read -r run_id < /proc/sys/kernel/random/uuid || return 1
    safe=${job//[^a-zA-Z0-9_.-]/-}
    unit="server-tools-job-${safe}-${stamp}"
    if command -v systemd-run >/dev/null 2>&1 && [[ -d /run/systemd/system ]]; then
        systemd-run --quiet --collect --unit="$unit"             /usr/bin/bash "$job_runner" "$job" "$script" "$user" "$timeout_s" "$interval_s" "$due" "$token" "$stamp" "$run_id" "$telemetry" "$expected" || return 1
    else
        nohup /usr/bin/bash "$job_runner" "$job" "$script" "$user" "$timeout_s" "$interval_s" "$due" "$token" "$stamp" "$run_id" "$telemetry" "$expected"             >/dev/null 2>&1 </dev/null 8>&- 9>&- &
    fi
}

now=$(date +%s)
now_min=$((now - now%60))
last_file="$state_dir/last-dispatch"
last=$(cat "$last_file" 2>/dev/null || echo $((now_min-60)))
[[ "$last" =~ ^[0-9]{1,12}$ ]] || last=$((now_min-60))
(( last <= now_min )) || last=$((now_min-60))
(( now_min-last <= 86400 )) || last=$((now_min-86400))

while IFS='|' read -r job group schedule delay timeout_s run_user script service telemetry expected; do
    [[ -n "$job" && "${job:0:1}" != "#" ]] || continue
    [[ "$job" =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]*$ ]] || continue
    [[ -n ${job_config[$job]:-} ]] || continue
    IFS='|' read -r schedule delay timeout_s run_user token telemetry expected source interval_s offset <<< "${job_config[$job]}"
    if bool_true "$telemetry"; then telemetry=true; else telemetry=false; fi

    [[ "$delay" =~ ^(0|[1-9][0-9]{0,5})$ && "$timeout_s" =~ ^(0|[1-9][0-9]{0,6})$ ]] || continue
    [[ "$script" == /opt/server-tools/* && -f "$script" && ! -L "$script" && $(realpath -e -- "$script") == "$script" ]] || continue
    id "$run_user" >/dev/null 2>&1 || continue

    job_state="$state_dir/jobs/$job"
    if [[ ! -d "$job_state" || $(stat -c '%u:%g:%a' -- "$job_state") != 0:0:755 ]]; then
        install -d -o root -g root -m 755 "$job_state"
    fi
    pending="$job_state/pending"
    last_slot=$(cat "$job_state/last-scheduled" 2>/dev/null || echo 0)
    [[ "$last_slot" =~ ^[0-9]{1,12}$ ]] || last_slot=0

    if [[ "$source" == auto ]]; then
        shift_s=$((offset / 60 * 60))
        slot=$((now_min-shift_s))
        lower=$((last-shift_s))
        # Search latest effective dispatch slot, preserving nominal last-scheduled.
        while (( slot > lower && slot > last_slot )); do
            if cron_matches "$schedule" "$slot"; then
                due=$((slot+offset))
                if launch_job "$job" "$script" "$run_user" "$timeout_s" "$slot" "$interval_s" "$due" "$token" "$telemetry" "$expected"; then
                    printf '%s\n' "$slot" > "$job_state/last-scheduled"
                    printf '%s\n' "$now" > "$job_state/last-launch"
                    rm -f -- "$pending"
                    echo "server-tools scheduler: queued $job (slot=$slot due=$due)"
                else
                    echo "server-tools scheduler: failed to launch $job" >&2
                fi
                break
            fi
            slot=$((slot-60))
        done
        continue
    fi

    latest_match=0
    slot=$now_min
    while (( slot > last && slot > last_slot )); do
        if cron_matches "$schedule" "$slot"; then latest_match=$slot; break; fi
        slot=$((slot-60))
    done

    if (( latest_match > 0 && latest_match > last_slot )); then
        pending_slot=0
        [[ -r "$pending" ]] && read -r pending_slot _ < "$pending" || true
        # Never replace an outstanding valid slot just because another slot arrived.
        if [[ ! "$pending_slot" =~ ^[0-9]+$ || "$pending_slot" -le "$last_slot" ]]; then
            if (( delay > 0 )); then
                rand=$(( (RANDOM << 15 | RANDOM) % (delay+1) ))
            else
                rand=0
            fi
            due=$((latest_match+rand))
            printf '%s %s\n' "$latest_match" "$due" > "$pending"
        fi
    fi

    if [[ -r "$pending" ]]; then
        read -r pending_slot due < "$pending" || true
        if [[ "$pending_slot" =~ ^[0-9]+$ && "$due" =~ ^[0-9]+$ ]] && (( pending_slot > last_slot && now >= due )); then
            if launch_job "$job" "$script" "$run_user" "$timeout_s" "$pending_slot" "$interval_s" "$due" "$token" "$telemetry" "$expected"; then
                printf '%s\n' "$pending_slot" > "$job_state/last-scheduled"
                printf '%s\n' "$now" > "$job_state/last-launch"
                rm -f "$pending"
                echo "server-tools scheduler: launched $job (slot=$pending_slot due=$due)"
            else
                echo "server-tools scheduler: failed to launch $job; will retry" >&2
            fi
        fi
    fi
done < "$jobs_file"

printf '%s\n' "$now_min" > "$last_file"

# Snapshot failures must not stop independent job dispatch.
if ! printf '%s\n' "$configuration" | /usr/bin/python3 -I -B "$repo/scheduler/config-snapshot.py"; then
    echo "server-tools scheduler: configuration snapshot unavailable; jobs remain independent" >&2
fi
