#!/usr/bin/env bash
# Manual repair of an outdated installed Server Tools launcher.
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin

readonly checkout=/opt/server-tools
readonly manager=$checkout/bootstrap/manage-server-tools.sh
readonly launcher=/usr/local/sbin/server-tools-launcher
readonly helper=/usr/local/lib/server-tools/config.py

die() { printf 'launcher-repair: ERROR: %s\n' "$*" >&2; exit 1; }
log() { printf 'launcher-repair: %s\n' "$*"; }
usage() {
  printf 'Usage: bash %s [--dry-run|--apply]\n' "$0"
  printf 'Default: --dry-run. --apply explicitly updates the installed launcher and starts the dispatcher.\n'
}

mode=--dry-run
if (( $# > 1 )); then usage >&2; exit 2; fi
if (( $# == 1 )); then mode=$1; fi
case "$mode" in
  --dry-run|--apply) ;;
  -h|--help) usage; exit 0 ;;
  *) usage >&2; exit 2 ;;
esac

(( EUID == 0 )) || die 'Run as root.'
[[ -d "$checkout/.git" && ! -L "$checkout" ]] || die 'Expected a local Git checkout, not a symlink.'
[[ -f "$manager" && -f "$checkout/bootstrap/server-tools-launcher.sh" &&
   -f "$checkout/lib/config.py" && -f "$checkout/scheduler/daemon.py" ]] ||
  die 'Required bootstrap files or the new scheduler are missing.'
[[ -f "$launcher" && ! -L "$launcher" ]] || die 'Installed launcher missing or unsafe; manual inspection required.'

remote=$(git -C "$checkout" remote get-url origin) || die 'Cannot read Git remote.'
case "$remote" in
  https://github.com/Sorcanius/server-tools.git|git@github.com:Sorcanius/server-tools.git) ;;
  *) die "Unexpected Git remote: $remote" ;;
esac

effective=$(bash "$manager" check-config) || die 'Effective sync configuration is invalid.'
branch=$(printf '%s\n' "$effective" | sed -n 's/^branch=//p')
case "$branch" in
  main|testing|development) ;;
  *) die 'Cannot determine a valid configured branch.' ;;
esac
current=$(git -C "$checkout" symbolic-ref --quiet --short HEAD) ||
  die 'Detached or unreadable Git HEAD.'
[[ "$current" == "$branch" ]] ||
  die "Checked-out branch ($current) differs from configured branch ($branch)."

# Ignore permission-only changes made by the runtime; never discard content changes.
dirty=$(git -c core.fileMode=false -C "$checkout" status --porcelain --untracked-files=all) ||
  die 'Cannot inspect the working tree.'
if [[ -n "$dirty" ]]; then
  printf '%s\n' "$dirty" >&2
  die 'Content changes or untracked files found. Review before running a launcher that may sync.'
fi

revision=$(git -C "$checkout" rev-parse --short HEAD)
log "Checkout: $branch @ $revision"
log "Installed launcher: $(if cmp -s "$checkout/bootstrap/server-tools-launcher.sh" "$launcher"; then echo current; else echo outdated; fi)"
log "Installed helper: $(if cmp -s "$checkout/lib/config.py" "$helper"; then echo current; else echo outdated-or-missing; fi)"

if [[ "$mode" == --dry-run ]]; then
  log 'Dry run: no changes made. Use --apply to repair.'
  log 'The normal launcher may perform a scheduled Git sync when it runs; see bootstrap/README.md.'
  exit 0
fi

log 'Updating launcher and configuration helper using the supported bootstrap routine ...'
bash "$manager" launcher-update
log 'Starting the normal launcher/dispatcher (which may perform a due Git sync) ...'
"$launcher"
log 'Checking framework status ...'
bash "$manager" status
systemctl is-active --quiet server-tools-scheduler.service ||
  die 'Scheduler is not active after repair.'
systemctl is-active --quiet server-tools-maintenance.timer ||
  die 'Maintenance timer is not active after repair.'
log 'Repair completed: scheduler and maintenance timer are active.'
log 'Verify reception of a new heartbeat independently; it is not proven by service status.'
