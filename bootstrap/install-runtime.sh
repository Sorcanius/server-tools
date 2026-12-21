#!/usr/bin/env bash
# Install only managed unit files, never run two scheduling implementations.
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ $EUID == 0 && -d /run/systemd/system ]] || { echo 'server-tools: systemd required' >&2; exit 1; }
repo=/opt/server-tools
unitdir=/etc/systemd/system
cron=/etc/cron.d/server-tools
marker='# Managed by server-tools.'
legacy='* * * * * root /usr/local/sbin/server-tools-launcher >> /var/log/server-tools/launcher.log 2>&1'
# The old launcher can fetch this checkout, but cannot drive the new timer.
grep -Fxq 'readonly scheduler_runtime_version=1' /usr/local/sbin/server-tools-launcher || {
    echo 'server-tools: launcher-update required before starting scheduler service' >&2
    exit 1
}
safe_path() {
    local p=$1 owner mode
    while [[ "$p" != / ]]; do
        [[ -e "$p" && ! -L "$p" ]] || return 1
        IFS=: read -r owner mode < <(stat -c '%u:%a' -- "$p") || return 1
        [[ "$owner" == 0 && "$mode" =~ ^[0-7]{1,4}$ ]] || return 1
        (( (8#$mode & 0022) == 0 )) || return 1
        p=${p%/*}; [[ -n "$p" ]] || p=/
    done
}
safe_path "$unitdir"
if [[ -e "$cron" || -L "$cron" ]]; then
    safe_path "$cron"
    [[ -f "$cron" && $(stat -c %h "$cron") == 1 && $(<"$cron") == "$legacy" ]] || {
        echo 'server-tools: unmanaged cron entry; inspect before migration' >&2; exit 1;
    }
fi
units=(server-tools-scheduler.service server-tools-maintenance.service server-tools-maintenance.timer)
# Validate all destinations before replacing anything.
for name in "${units[@]}"; do
    target="$unitdir/$name"
    if [[ -e "$target" || -L "$target" ]]; then
        safe_path "$target"
        [[ -f "$target" && $(stat -c %h "$target") == 1 ]] || exit 1
        grep -Fxq "$marker" "$target" || { echo "server-tools: unmanaged unit $name" >&2; exit 1; }
    fi
done
changed=0
for name in "${units[@]}"; do
    target="$unitdir/$name"
    if [[ -f "$target" ]] && cmp -s "$repo/bootstrap/systemd/$name" "$target" &&
        [[ $(stat -c '%u:%g:%a' "$target") == 0:0:644 ]]; then continue; fi
    tmp=$(mktemp "$unitdir/.server-tools.XXXXXX")
    install -o root -g root -m 644 "$repo/bootstrap/systemd/$name" "$tmp"
    mv -fT -- "$tmp" "$target"
    changed=1
done
if (( changed )); then systemctl daemon-reload; fi
# Preserve the old trigger until the new timer is active. launcher.lock
# serializes queued Cron/timer calls; there is no legacy scheduler in this checkout.
systemctl enable server-tools-maintenance.timer
systemctl start server-tools-maintenance.timer
systemctl is-active --quiet server-tools-maintenance.timer
rm -f -- "$cron"
# The ready stamp is published only after bootstrap and unit installation.
ready=/run/server-tools/locks/scheduler-ready
tmp=$(mktemp /run/server-tools/locks/.scheduler-ready.XXXXXX)
printf '%s %s\n' "$(< /var/lib/server-tools/public/branch)" "$(< /var/lib/server-tools/public/revision)" > "$tmp"
chmod 600 "$tmp"
mv -fT -- "$tmp" "$ready"
systemctl start --no-block server-tools-scheduler.service
