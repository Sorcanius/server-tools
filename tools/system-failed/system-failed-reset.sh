#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
if (( EUID != 0 )); then
    echo "Root required." >&2
    exit 1
fi
rows=$(systemctl --system list-units --all --state=failed --no-pager --plain --full --no-legend)
if [[ -z "$rows" ]]; then
    echo "No failed units."
    exit 0
fi
printf '%s\n' "$rows"
units=()
while read -r unit rest; do
    [[ -n "$unit" ]] && units+=("$unit")
done <<< "$rows"
read -r -p "Reset the failed state of these units? [y/N] " answer
if [[ "$answer" != y && "$answer" != Y ]]; then
    echo "Cancelled."
    exit 0
fi
rc=0
for unit in "${units[@]}"; do
    systemctl --system reset-failed -- "$unit" || rc=1
done
systemctl --system list-units --all --state=failed --no-pager --plain --full
exit "$rc"
