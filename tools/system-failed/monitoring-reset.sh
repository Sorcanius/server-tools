#!/usr/bin/env bash
# Manual operator override, decision 2026-12-21 (time not recorded).
# An explicit synthetic OK observation closes only the named service, path or SMART device.
# SMART reset added by decision 2026-12-24 (time not recorded).
# It is not a measurement, does not repair anything, and does not change config.
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C

usage() {
    cat <<'HELP'
Usage:
  bash monitoring-reset.sh service UNIT [active|inactive] [--apply]
  bash monitoring-reset.sh path ABSOLUTE_PATH [warning|error|critical] [--apply]
  bash monitoring-reset.sh smart DEVICE_PATH [--apply]

Without --apply, display the proposed details only. With --apply, root sends
one explicit manual OK observation for the selected local object, regardless
of its actual state or configuration. Defaults: active / warning.
No repair or configuration change. A later real fault can be reported again.
HELP
}

die() { echo "monitoring-reset: $*" >&2; exit 1; }
if [[ ${1:-} == --help || ${1:-} == -h ]]; then usage; exit 0; fi
if (( $# < 2 || $# > 4 )); then usage >&2; exit 2; fi
kind=$1
target=$2
shift 2
apply=false
option=
option_supplied=false
if (( $# )) && [[ $1 != --apply ]]; then option=$1; option_supplied=true; shift; fi
if (( $# )) && [[ $1 == --apply ]]; then apply=true; shift; fi
(( $# == 0 )) || { usage >&2; exit 2; }

case "$kind" in
    service)
        unit_pattern='^[A-Za-z0-9_.@:\\-]+\.service$'
        [[ "$target" =~ $unit_pattern && "$target" != -* ]] || die 'Invalid service unit'
        expected=${option:-active}
        case "$expected" in active) sub=running;; inactive) sub=dead;; *) die 'Invalid expected state';; esac
        service=monitoring-services
        details=$(jq -cn --arg target "$target" --arg expected "$expected" --arg sub "$sub" '
            {manual_reset:true,collection_status:"ok",interval_seconds:null,violations:[],
             services:[{name:$target,expected:$expected,active:$expected,sub:$sub,load:"loaded",status:"ok"}]}')
        ;;
    path)
        [[ "$target" == /* && ${#target} -le 1024 && ! "$target" =~ [[:cntrl:]] ]] || die 'Invalid absolute path'
        severity=${option:-warning}
        case "$severity" in warning|error|critical) ;; *) die 'Invalid configured severity';; esac
        service=monitoring-paths
        details=$(jq -cn --arg target "$target" --arg severity "$severity" '
            {manual_reset:true,collection_status:"ok",interval_seconds:null,violations:[],
             paths:[{path:$target,configured_severity:$severity,status:"ok",exists:true}]}')
        ;;
    smart)
        [[ "$option_supplied" == false ]] || die 'SMART reset accepts no additional option'
        # Match the configured SMART path syntax. Do not resolve aliases or
        # require the device to exist: an old target may no longer be present.
        [[ "$target" =~ ^/dev/[A-Za-z0-9_.+:/-]+$ && "$target/" != *"/../"* ]] || die 'Invalid SMART device path'
        service=monitoring-smart
        # Only assert the fields needed for health and sector recovery.
        # These values are an operator override, not actual SMART measurements.
        details=$(jq -cn --arg target "$target" '
            {manual_reset:true,collection_status:"ok",interval_seconds:null,violations:[],
             disks:[{device:$target,status:"ok",passed:true,nvme_critical_warning:0,pending:0,uncorrectable:0}]}')
        ;;
    *) usage >&2; exit 2;;
esac

message='Manual monitoring reset (operator override; not a measurement)'
if [[ "$apply" == false ]]; then
    jq -n --arg service "$service" --arg message "$message" --argjson details "$details" \
        '{service:$service,category:"info",exit_code:0,message:$message,details:$details}'
    exit 0
fi

(( EUID == 0 )) || die 'Root required for --apply'
runtime=/run/server-tools/locks
[[ -d "$runtime" && ! -L "$runtime" && -f "$runtime/repository.lock" && ! -L "$runtime/repository.lock" ]] || die 'server-tools runtime unavailable'
exec 8<>"$runtime/repository.lock"
flock -s -w 10 8 || die 'Repository busy'
[[ ! -e /var/lib/server-tools/bootstrap/checkout-incomplete && ! -L /var/lib/server-tools/bootstrap/checkout-incomplete ]] || die 'Checkout incomplete'
job_lock="$runtime/job-$service.lock"
[[ ! -L "$job_lock" ]] || die 'Unsafe job lock'
exec 9>"$job_lock"
flock -n 9 || die 'Monitoring job already running; retry'

unset SERVER_TOOLS_JOB_ID SERVER_TOOLS_RUN_ID SERVER_TOOLS_SCHEDULED_AT SERVER_TOOLS_JOB_INTERVAL_SECONDS SERVER_TOOLS_RUN_TELEMETRY
source /opt/server-tools/lib/output.sh
output_ready || die 'Output configuration unavailable or disabled'
event=$(output_build_event info "$service" "$message" 0 "$details") || die 'Unable to build event'
output_publish_prepared "$event" || die 'Publication failed'
printf 'Manual monitoring reset sent for %s (%s); broker acknowledged.\n' "$target" "$service"
