#!/usr/bin/env bash
# Explicit one-shot SMART observation, independent of scheduler enablement.
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
[[ $# == 0 ]] || { echo "Usage: $0" >&2; exit 2; }
(( EUID == 0 )) || { echo "Root required" >&2; exit 1; }
runtime=/run/server-tools/locks
[[ -d "$runtime" && ! -L "$runtime" && -f "$runtime/repository.lock" && ! -L "$runtime/repository.lock" ]] || {
    echo "server-tools runtime unavailable" >&2; exit 1;
}
exec 8<>"$runtime/repository.lock"
flock -s -w 10 8 || { echo "Repository busy" >&2; exit 1; }
[[ ! -e /var/lib/server-tools/bootstrap/checkout-incomplete && ! -L /var/lib/server-tools/bootstrap/checkout-incomplete ]] || exit 1
[[ ! -L "$runtime/job-monitoring-smart.lock" ]] || exit 1
exec 9>"$runtime/job-monitoring-smart.lock"
flock -n 9 || { echo "SMART job already running" >&2; exit 1; }
unset SERVER_TOOLS_JOB_ID SERVER_TOOLS_RUN_ID SERVER_TOOLS_SCHEDULED_AT SERVER_TOOLS_JOB_INTERVAL_SECONDS SERVER_TOOLS_RUN_TELEMETRY
timeout --signal=TERM --kill-after=2s 300s /usr/bin/bash -c '
    set -Eeuo pipefail
    source /opt/server-tools/lib/monitoring-run.sh
    monitoring_run smart manual
'
echo "SMART observation sent"
