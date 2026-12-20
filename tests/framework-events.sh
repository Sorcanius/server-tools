#!/usr/bin/env bash
set -Eeuo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$repo/lib/framework-events.sh"
_framework_state=$(mktemp -d)
trap 'rm -rf -- "$_framework_state"' EXIT
# No network or production state. Run as root because framework state is root-only.
test_clock=1000 count=0 fail=0
_framework_now(){ echo "$test_clock"; }
_framework_publish(){
    count=$((count+1))
    event_category=$1 event_message=$2 event_exit_code=$3 event_details=$4
    [[ $fail == 0 ]]
}
framework_failure sync SYNC_FAILED Test 1
[[ $count == 1 && $event_category == error && $event_exit_code == 1 ]]
framework_failure sync SYNC_FAILED Test 1
[[ $count == 1 ]]
test_clock=1900
framework_failure sync SYNC_FAILED Test 1
[[ $count == 2 ]]
fail=1
framework_recovery sync
[[ $count == 3 && -f "$_framework_state/sync.active" ]]
framework_recovery sync
[[ $count == 3 ]]
test_clock=2800 fail=0
framework_recovery sync
[[ $count == 4 && ! -e "$_framework_state/sync.active" ]]
framework_recovery sync
[[ $count == 4 ]]
# Trusted temporary fixture; do not touch installed files or broker.
fixture=$(mktemp -d "${TMPDIR:-/root}/server-tools-launcher-test.XXXXXX")
trap 'rm -rf -- "$_framework_state" "$fixture"' EXIT
launcher="$fixture/launcher"
library="$fixture/config.py"
install -m 700 "$repo/bootstrap/server-tools-launcher.sh" "$launcher"
install -m 600 "$repo/lib/config.py" "$library"
framework_launcher_status "$launcher" "$library"
[[ $count == 4 && ! -e "$_framework_state/launcher-version.active" ]]
printf '# stale launcher\n' >> "$launcher"
framework_launcher_status "$launcher" "$library"
[[ $count == 5 && $event_category == warning && $event_exit_code == 0 &&
   "$event_message" == *"launcher-update required"* ]]
jq -e '.stage == "launcher-version" and .error_code == "LAUNCHER_OUTDATED"' <<< "$event_details" >/dev/null
# A repeated incident stays rate-limited and unrelated errors stay errors.
framework_launcher_status "$launcher" "$library"
[[ $count == 5 ]]
framework_failure scheduler SCHEDULER_FAILED Test 1
[[ $count == 6 && $event_category == error && $event_exit_code == 1 ]]
# Replacing only the launcher cannot recover a stale/missing library.
install -m 700 "$repo/bootstrap/server-tools-launcher.sh" "$launcher"
rm -f -- "$library"
test_clock=3700
framework_launcher_status "$launcher" "$library"
[[ $count == 7 && $event_category == warning && "$event_message" == *"configuration library"* ]]
# A symlink with identical contents must not count as current.
ln -s "$repo/lib/config.py" "$library"
framework_launcher_status "$launcher" "$library"
[[ $count == 7 && -e "$_framework_state/launcher-version.active" ]]
rm -f -- "$library"
install -m 600 "$repo/lib/config.py" "$library"
fail=1
framework_launcher_status "$launcher" "$library"
[[ $count == 8 && $event_category == success && $event_exit_code == 0 &&
   -e "$_framework_state/launcher-version.active" ]]
jq -e '.stage == "launcher-version" and .error_code == "FRAMEWORK_RECOVERED" and .recovered_error_code == "LAUNCHER_OUTDATED"' <<< "$event_details" >/dev/null
test_clock=4600 fail=0
framework_launcher_status "$launcher" "$library"
[[ $count == 9 && ! -e "$_framework_state/launcher-version.active" &&
   -e "$_framework_state/scheduler.active" ]]
framework_launcher_status "$launcher" "$library"
[[ $count == 9 ]]
echo 'Framework incident tests passed'
