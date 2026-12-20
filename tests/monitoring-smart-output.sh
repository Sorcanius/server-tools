#!/usr/bin/env bash
# Test actual shared runner logic with isolated collector/MQTT fixtures.
set -Eeuo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$tmp/lib"
sed "s|/opt/server-tools|$tmp|g" "$repo/lib/monitoring-run.sh" > "$tmp/lib/monitoring-run.sh"
cat > "$tmp/lib/output.sh" <<'STUB'
output_ready() { return "${READY_RC:-0}"; }
output_publish_event() { printf '%s\n' "$@" > "$TEST_DIR/scheduled"; }
output_build_event() { printf '%s\n' "$@" > "$TEST_DIR/built"; printf 'prepared\n'; }
output_publish_prepared() {
    [[ "$1" == prepared ]] || return 1
    printf '%s\n' "$1" > "$TEST_DIR/manual"
    return "${PUBLISH_RC:-0}"
}
STUB
cat > "$tmp/lib/monitoring-collect.py" <<'STUB'
import os
print(os.environ["OBSERVATION"])
raise SystemExit(int(os.environ.get("COLLECT_RC", "0")))
STUB
export TEST_DIR=$tmp
source "$tmp/lib/monitoring-run.sh"
export OBSERVATION='{"category":"info","collection_status":"not_configured","violations":[],"disks":[]}'
monitoring_run smart
[[ ! -e "$tmp/scheduled" && ! -e "$tmp/manual" ]]
monitoring_run smart manual
[[ -e "$tmp/manual" && ! -e "$tmp/scheduled" ]]
grep -Fx 'monitoring-smart' "$tmp/built"
tail -n1 "$tmp/built" | jq -e '.collection_status == "not_configured" and .disks == [] and .violations == []'
rm "$tmp/manual" "$tmp/built"
export OBSERVATION='{"category":"critical","collection_status":"ok","violations":[{"metric":"smart_health"}],"disks":[{"passed":false}]}'
monitoring_run smart
grep -Fx critical "$tmp/scheduled"
monitoring_run smart manual
grep -Fx critical "$tmp/built"
export PUBLISH_RC=1
if monitoring_run smart manual; then echo 'Unexpected success' >&2; exit 1; fi
unset PUBLISH_RC
export READY_RC=2
if monitoring_run smart manual; then echo 'Unexpected success while disabled' >&2; exit 1; fi
monitoring_run smart
unset READY_RC
export COLLECT_RC=2
if monitoring_run smart manual; then echo 'Unexpected success with invalid config' >&2; exit 1; fi
grep -Fx error "$tmp/built"
tail -n1 "$tmp/built" | jq -e '.error_code == "CONFIG_INVALID_VALUE"'
echo 'SMART scheduled/manual output tests passed (offline).'
