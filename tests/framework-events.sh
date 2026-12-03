#!/usr/bin/env bash
set -Eeuo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$repo/lib/framework-events.sh"
_framework_state=$(mktemp -d)
trap 'rm -rf -- "$_framework_state"' EXIT
# No network or production state. Run as root because framework state is root-only.
now=1000 count=0 fail=0
_framework_now(){ echo "$now"; }
_framework_publish(){ count=$((count+1)); [[ $fail == 0 ]]; }
framework_failure sync SYNC_FAILED Test 1
[[ $count == 1 ]]
framework_failure sync SYNC_FAILED Test 1
[[ $count == 1 ]]
now=1900
framework_failure sync SYNC_FAILED Test 1
[[ $count == 2 ]]
fail=1
framework_recovery sync
[[ $count == 3 && -f "$_framework_state/sync.active" ]]
framework_recovery sync
[[ $count == 3 ]]
now=2800 fail=0
framework_recovery sync
[[ $count == 4 && ! -e "$_framework_state/sync.active" ]]
framework_recovery sync
[[ $count == 4 ]]
echo 'Framework incident tests passed'
