#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ $EUID == 0 ]] || { echo "Root required" >&2; exit 1; }

repo=/opt/server-tools
source "$repo/lib/framework-events.sh"
framework_step() {
    local stage=$1 code=$2 message=$3 rc
    shift 3
    if "$@"; then framework_recovery "$stage"; return 0; else rc=$?; fi
    framework_failure "$stage" "$code" "$message" "$rc"
    return "$rc"
}
framework_step permissions PERMISSION_FAILED "Permission enforcement failed" "$repo/bootstrap/apply-permissions.sh"
missing=()
# Keep automatic framework dependency repair, but throttle failing APT attempts.
while IFS= read -r p; do
    [[ $p =~ ^[a-z0-9][a-z0-9.+-]*$ ]] || continue
    [[ $(dpkg-query -W -f='${db:Status-Status}' "$p" 2>/dev/null || true) == installed ]] || missing+=("$p")
done < "$repo/config/base-packages.conf"
if (( ${#missing[@]} )); then
    stamp=/var/lib/server-tools/bootstrap/dependency-attempt
    now=$(date +%s)
    previous=$(cat "$stamp" 2>/dev/null || true)
    if [[ "$previous" =~ ^[0-9]{1,12}$ ]] && (( now >= previous && now-previous < 300 )); then
        echo "server-tools: dependency repair pending retry" >&2
        exit 1
    fi
    printf '%s\n' "$now" > "$stamp"
    if apt-get -o Acquire::Retries=2 -o Acquire::http::Timeout=30 -o Acquire::https::Timeout=30 update &&
        DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=60 install -y "${missing[@]}"; then
        :
    else
        rc=$?
        framework_failure dependency DEPENDENCY_FAILED "Package installation or index update failed" "$rc"
        exit "$rc"
    fi
fi
rm -f -- /var/lib/server-tools/bootstrap/dependency-attempt
framework_recovery dependency

install -d -o root -g root -m 700     /etc/server-tools/config     /etc/server-tools/scheduler     /var/lib/server-tools/scheduler     /var/lib/server-tools/scheduler/jobs     /var/log/server-tools/jobs     /run/server-tools/locks
install -d -o root -g root -m 755 /var/lib/server-tools/projects

if ! framework_step logrotate LOGROTATE_CONFIG_FAILED "Logrotate configuration failed" /usr/bin/bash "$repo/bootstrap/setup-logrotate.sh"; then
    echo "server-tools: logrotate configuration failed; leaving independent jobs available" >&2
fi

# Bootstrap configuration lifecycle uses the common library; the independent
# installed launcher still reads its settings without depending on the checkout.
if ! /usr/bin/python3 -I -B "$repo/lib/config.py" sync \
    --defaults "$repo/config/sync.conf" \
    --local /etc/server-tools/config/sync.conf --gid 0 --mode 600; then
    echo "server-tools: sync.conf reconciliation failed; leaving independent jobs available" >&2
fi

if ! framework_step credentials CONFIG_SYNC_FAILED "Credential configuration synchronization failed" /usr/bin/python3 -I -B "$repo/bootstrap/sync-env.py"; then
    echo "server-tools: credential configuration unavailable; independent jobs remain available" >&2
fi
# Optional monitoring config must not prevent unrelated jobs from running.
if ! /usr/bin/python3 -I -B "$repo/lib/system-monitor-config.py" sync; then
    echo "server-tools: system-monitor configuration sync failed" >&2
fi

# Optional PV configuration is managed with the common configuration lifecycle.
if ! /usr/bin/python3 -I -B "$repo/jobs/pv-forecast/forecast.py" sync; then
    echo "server-tools: pv-forecast configuration sync failed" >&2
fi

framework_step scheduler-config CONFIG_SYNC_FAILED "Scheduler configuration synchronization failed" /usr/bin/python3 -I -B "$repo/scheduler/configuration.py" sync

framework_step permissions PERMISSION_FAILED "Permission enforcement failed" "$repo/bootstrap/apply-permissions.sh"
# Publish checkout metadata, not access to root-only Git metadata.
install -d -o root -g root -m 755 /var/lib/server-tools/public
branch=$(git -C "$repo" symbolic-ref --quiet --short HEAD || true)
branch_tmp=$(mktemp /var/lib/server-tools/public/.branch.XXXXXX)
printf '%s\n' "$branch" > "$branch_tmp"
chmod 644 "$branch_tmp"
mv -fT -- "$branch_tmp" /var/lib/server-tools/public/branch
revision=$(git -C "$repo" rev-parse HEAD)
revision_tmp=$(mktemp /var/lib/server-tools/public/.revision.XXXXXX)
printf '%s\n' "$revision" > "$revision_tmp"
chmod 644 "$revision_tmp"
mv -fT -- "$revision_tmp" /var/lib/server-tools/public/revision
framework_step scheduler SCHEDULER_FAILED "Scheduler failed" "$repo/scheduler/run-scheduler.sh"
