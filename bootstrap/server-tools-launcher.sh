#!/usr/bin/env bash
set -Eeuo pipefail
umask 022
cd /
unset BASH_ENV ENV CDPATH GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_CONFIG_PARAMETERS GIT_CONFIG_COUNT GIT_CONFIG GIT_CONFIG_SYSTEM GIT_SSL_NO_VERIFY GIT_SSL_CAINFO GIT_SSL_CAPATH GIT_PROXY_COMMAND GIT_SSH GIT_SSH_VARIANT
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
export GIT_SSH_COMMAND='/usr/bin/ssh -F /dev/null -i /etc/server-tools/credentials/github.key -o IdentitiesOnly=yes -o IdentityAgent=none -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/etc/server-tools/credentials/github_known_hosts -o GlobalKnownHostsFile=/dev/null -o HostKeyAlgorithms=ssh-ed25519 -o ConnectTimeout=15'
export GIT_TERMINAL_PROMPT=0
readonly scheduler_runtime_version=1
readonly target=/opt/server-tools
readonly config_lib=/usr/local/lib/server-tools/config.py
readonly https_repo=https://github.com/Sorcanius/server-tools.git ssh_repo=git@github.com:Sorcanius/server-tools.git
readonly auth_file=/etc/server-tools/config/github.conf
read_auth(){
 local mode
 [[ -f "$auth_file" && ! -L "$auth_file" ]] || return 1
 mode=$(awk -F= '$1=="AUTH_METHOD" && NF==2 {v=$2} END {print v}' "$auth_file")
 case "$mode" in https|ssh) printf '%s\n' "$mode";; *) return 1;; esac
}
repo_for(){
 case "$1" in https) printf '%s\n' "$https_repo";; ssh) printf '%s\n' "$ssh_repo";; *) return 1;; esac
}

readonly state=/var/lib/server-tools/bootstrap runtime=/run/server-tools
die(){ echo "server-tools: $*" >&2; exit 1; }
[[ $EUID == 0 ]] || die "Root required"

safe_path(){
 local p=$1 owner m metadata
 while [[ "$p" != / ]]; do
  [[ -e "$p" && ! -L "$p" ]] || die "Unsafe owner or path: $p"
  metadata=$(stat -c '%u:%a' -- "$p") || die "Cannot inspect $p"
  IFS=: read -r owner m <<< "$metadata"
  [[ "$owner" == 0 ]] || die "Unsafe owner or path: $p"
  (( (8#$m & 0022) == 0 )) || die "Non-root writable path: $p"
  p=${p%/*}
  [[ -n "$p" ]] || p=/
 done
}
safe_tree(){
 local bad
 safe_path "$1"
 bad=$(find "$1" \( -type l -o ! -user root -o -perm /022 -o \( ! -type f ! -type d \) \) -print -quit) || die "Cannot inspect $1"
 [[ -z "$bad" ]] || die "Unsafe repository or framework entry: $bad"
}
git(){
 /usr/bin/git -c core.hooksPath=/dev/null -c core.fsmonitor=false -c http.sslVerify=true -c http.followRedirects=false -c protocol.file.allow=never -c protocol.ext.allow=never "$@"
}
# The timer checks deadlines once per minute; unchanged installations avoid
# the full launcher and Python parser until a sync or maintenance is due.
gate="$runtime/locks/maintenance-next"
maintenance_signature(){
 stat -c '%d:%i:%f:%u:%g' -- / /etc /etc/server-tools /etc/server-tools/config \
  /opt "$target" "$target/config" "$target/.git" /usr /usr/local /usr/local/lib \
  /usr/local/lib/server-tools /usr/local/sbin /var /var/lib /var/lib/server-tools \
  "$state" /run "$runtime" "$runtime/locks" /etc/systemd /etc/systemd/system &&
 stat -c '%d:%i:%f:%u:%g:%h:%s:%y:%z' -- "$auth_file" /etc/server-tools/config/sync.conf \
  "$target/config/sync.conf" "$target/.git/HEAD" "$config_lib" /usr/local/sbin/server-tools-launcher \
  "$state/last-success" "$state/last-attempt" "$state/last-attempt-branch" \
  "$runtime/locks/scheduler-ready" /etc/systemd/system/server-tools-scheduler.service \
  /etc/systemd/system/server-tools-maintenance.service /etc/systemd/system/server-tools-maintenance.timer
}
if [[ ${1:-} == --maintenance && -f "$gate" && ! -L "$gate" &&
      ! -e "$state/checkout-incomplete" && ! -L "$state/checkout-incomplete" &&
      ! -e /etc/cron.d/server-tools && ! -L /etc/cron.d/server-tools ]]; then
 safe_path "$gate"
 if [[ $(stat -c '%u:%g:%a:%h' "$gate") == 0:0:600:1 ]]; then
  mapfile -t gate_lines < "$gate"
  printf -v gate_now '%(%s)T' -1
  if [[ ${gate_lines[0]:-} =~ ^[0-9]{1,12}$ && ${gate_lines[1]:-} =~ ^[0-9]{1,12}$ ]] &&
     (( gate_now >= gate_lines[0] && gate_now < gate_lines[1] )); then
   if signature=$(maintenance_signature 2>/dev/null) &&
      [[ "$signature" == "$(printf '%s\n' "${gate_lines[@]:2}")" ]]; then exit 0; fi
  fi
 fi
fi
safe_path /opt
safe_path /usr/local/sbin/server-tools-launcher
safe_path /run
safe_path /var
safe_path /var/lib
safe_path /var/log
safe_path "$auth_file"
for p in /etc/server-tools /var/lib/server-tools /var/log/server-tools "$runtime"; do
 [[ ! -e "$p" && ! -L "$p" ]] || safe_path "$p"
done
for p in /etc/server-tools /var/lib/server-tools/scheduler /var/log/server-tools "$runtime/locks" "$state"; do
 [[ ! -e "$p" && ! -L "$p" ]] || safe_tree "$p"
done
if [[ -e "$target" || -L "$target" ]]; then safe_tree "$target"; fi
# Systemd always enters through the independent trusted launcher, including
# crash restarts. Do not import root checkout code before validating its tree.
if [[ ${1:-} == --run-scheduler ]]; then
 [[ -f "$runtime/locks/scheduler-ready" && ! -L "$runtime/locks/scheduler-ready" ]] || die "Scheduler not prepared"
 [[ -f "$runtime/locks/repository.lock" && ! -L "$runtime/locks/repository.lock" ]] || die "Repository lock unavailable"
 exec 8<"$runtime/locks/repository.lock"
 flock -n -s 8 || exit 1
 [[ ! -e "$state/checkout-incomplete" && ! -L "$state/checkout-incomplete" ]] || die "Incomplete checkout"
 safe_tree "$target"
 mode=$(read_auth) || die "Invalid GitHub authentication configuration"
 [[ "$(git -C "$target" remote get-url origin)" == "$(repo_for "$mode")" ]] || die "Unexpected remote"
 [[ -f "$target/scheduler/daemon.py" ]] || die "Scheduler unavailable"
 # The service is stopped by synchronization before checkout replacement.
 # The daemon takes its own shared lock around work, never while sleeping.
 exec 8>&-
 exec /usr/bin/python3 -I -B -S "$target/scheduler/daemon.py"
fi
install -d -m 755 -o root -g root "$runtime"
install -d -m 700 -o root -g root "$runtime/locks" "$state"
exec 9>"$runtime/locks/launcher.lock"
if ! flock -n 9; then
 # An overlapping periodic trigger is not a failure; the running launcher
 # owns maintenance. Explicit operator requests still report a busy lock.
 [[ ${1:-} == "" || ${1:-} == --maintenance ]] && exit 0
 die "Launcher busy; retry"
fi
if [[ ${1:-} != --check-config ]]; then rm -f -- "$gate"; fi
mode=$(read_auth) || die "Invalid GitHub authentication configuration"
repo=$(repo_for "$mode")
if [[ "$mode" == ssh ]]; then
 safe_path /etc/server-tools/credentials/github.key
 safe_path /etc/server-tools/credentials/github_known_hosts
else
 export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=credential.helper GIT_CONFIG_VALUE_0=
fi
case "${1:-}" in
 ""|--maintenance|--sync-now|--repair-sync|--check-config) ;;
 *) die "Unknown launcher argument" ;;
esac
exec 8<>"$runtime/locks/repository.lock"
# Never source a reporter from a partially updated or unsafe checkout.
report_framework(){
 # The root-owned bootstrap state was inspected above. In the common
 # no-incident case there is no recovery message or reporter to load.
 if [[ ${1:-} == framework_recovery && ${2:-} =~ ^[a-z][a-z-]*$ &&
       ! -e "$state/framework-events/$2.active" ]]; then return 0; fi
 [[ -f "$target/lib/framework-events.sh" && ! -e "$state/checkout-incomplete" ]] || return 0
 if flock -n -s 8; then
  (
   safe_tree "$target"
   [[ "$(git -C "$target" remote get-url origin 2>/dev/null || true)" == "$repo" ]] || exit 1
   source "$target/lib/framework-events.sh"
   "$@"
  ) || true
  flock -u 8
 fi
 return 0
}
# Only publish via a verified existing checkout, under its shared lock.
publish_config_diagnostic(){
 if [[ -n ${diagnostic:-} && -s "$diagnostic" && -f "$target/lib/mqtt.sh" && ! -e "$state/checkout-incomplete" ]]; then
  if flock -n -s 8; then
   safe_tree "$target"
   if [[ "$(git -C "$target" remote get-url origin 2>/dev/null || true)" == "$repo" ]]; then
    while IFS= read -r line; do
     if jq -e 'type=="object" and (.error_code|type=="string") and (.message|type=="string")' >/dev/null 2>&1 <<< "$line"; then
      if [[ -f "$target/lib/framework-events.sh" ]]; then
       ( source "$target/lib/framework-events.sh"; framework_failure config "$(jq -r .error_code <<< "$line")" "$(jq -r .message <<< "$line")" 1 "$line" ) || true
      else
       timeout 10 /usr/bin/bash -c 'source "$1"; mqtt_publish_event error server-tools-launcher "$(jq -r .message <<< "$2")" 1 "$2"' _ "$target/lib/mqtt.sh" "$line" 8>&- 9>&- || true
      fi
     fi
    done < "$diagnostic"
   fi
   flock -u 8
  fi
 fi
 return 0
}
# Do not cache a deadline across a concurrent change of local/default settings.
settings_stamp=$(stat -c '%d:%i:%f:%u:%g:%h:%s:%y:%z' -- /etc/server-tools/config/sync.conf "$target/config/sync.conf" "$auth_file" 2>/dev/null) || settings_stamp=
config_ok=1
branch=main
# A manually requested repair sync deliberately bypasses configuration only,
# never checkout, ownership, authentication or repository-lock checks.
if [[ ${1:-} == --repair-sync ]]; then
 interval=3600 retry=300 network=120
 branch=main
 echo "server-tools: explicit repair sync; ignoring sync.conf for this invocation" >&2
else
 diagnostic=$(mktemp "$state/.config-error.XXXXXX")
 trap 'rm -f -- "$diagnostic"' EXIT
 if [[ -e "$config_lib" || -L "$config_lib" ]]; then
  safe_path "$config_lib"
  [[ -f "$config_lib" && $(stat -c '%u:%g:%a:%h' "$config_lib") == 0:0:600:1 ]] || die "Unsafe installed configuration library"
  if ! branch=$(/usr/bin/python3 -I -B "$config_lib" launcher-branch --local /etc/server-tools/config/sync.conf 2>"$diagnostic"); then
   while IFS= read -r line; do
    if jq -e 'type=="object" and (.error_code|type=="string")' >/dev/null 2>&1 <<< "$line"; then
     printf 'server-tools launcher: %s\n' "$line" >&2
    else
     echo "server-tools launcher: configuration helper failed (unstructured diagnostic suppressed)" >&2
    fi
   done < "$diagnostic"
   if [[ ${1:-} != --check-config ]]; then publish_config_diagnostic; fi
   die "Invalid local branch configuration; use --repair-sync for explicit main recovery"
  fi
  case "$branch" in main|testing|development) ;; *) die "Invalid release channel" ;; esac
  if settings=$(/usr/bin/python3 -I -B "$config_lib" launcher-settings \
      --defaults "$target/config/sync.conf" --local /etc/server-tools/config/sync.conf 2>"$diagnostic"); then
   IFS=$'\t' read -r interval retry network <<< "$settings"
   if [[ ! $interval =~ ^[1-9][0-9]{0,5}$ || ! $retry =~ ^[1-9][0-9]{0,5}$ || ! $network =~ ^[1-9][0-9]{0,5}$ ]]; then
    config_ok=0
   fi
  else
   config_ok=0
  fi
 else
  die "Installed configuration library missing; use --repair-sync for explicit main recovery"
 fi
 # Only emit safe structured diagnostics, not raw Python exceptions.
 if [[ -s "$diagnostic" ]]; then
  while IFS= read -r line; do
   if jq -e 'type=="object" and (.error_code|type=="string")' >/dev/null 2>&1 <<< "$line"; then
    printf 'server-tools launcher: %s\n' "$line" >&2
   else
    echo "server-tools launcher: configuration helper failed (unstructured diagnostic suppressed)" >&2
   fi
  done < "$diagnostic"
 fi
 if [[ ${1:-} == --check-config ]]; then
  (( config_ok )) || exit 1
  printf 'interval_seconds=%s\nretry_seconds=%s\nnetwork_timeout_seconds=%s\nbranch=%s\n' "$interval" "$retry" "$network" "$branch"
  exit 0
 fi
 if (( ! config_ok )); then
  echo "server-tools: invalid sync configuration; automatic Git sync disabled; use --repair-sync for explicit recovery" >&2
 fi
fi
now=$(date +%s)
last=$(cat "$state/last-success" 2>/dev/null || echo 0)
attempt=$(cat "$state/last-attempt" 2>/dev/null || echo 0)
attempt_branch=$(cat "$state/last-attempt-branch" 2>/dev/null || true)
[[ $last =~ ^[0-9]{1,12}$ ]] || last=0
[[ $attempt =~ ^[0-9]{1,12}$ ]] || attempt=0
publish_config_diagnostic
if (( config_ok )) && [[ ${1:-} != --repair-sync ]]; then report_framework framework_recovery config; fi
if (( ! config_ok )) && [[ ${1:-} == --sync-now ]]; then
 die "Configuration invalid; correct sync.conf or use --repair-sync"
fi
[[ -e "$target" ]] || last=0
current_branch=$(git -C "$target" symbolic-ref --quiet --short HEAD 2>/dev/null || true)
# A deliberate channel change triggers an immediate sync regardless of interval.
[[ "$current_branch" == "$branch" && ! -e "$state/checkout-incomplete" ]] || last=0
sync_repo(){
 local stage rc
 sync_error=SYNC_FAILED
 if [[ -d "$target/.git" && ! -L "$target/.git" ]] &&
    [[ $(stat -c %u:%g "$target") == 0:0 ]] &&
    [[ $(git -C "$target" remote get-url origin 2>/dev/null) == "$repo" ]]; then
  timeout "$network" /usr/bin/git -c core.hooksPath=/dev/null -c core.fsmonitor=false -c http.sslVerify=true -c http.followRedirects=false -c protocol.file.allow=never -c protocol.ext.allow=never -C "$target" fetch --no-tags --prune "$repo" "+refs/heads/$branch:refs/remotes/origin/$branch" || { rc=$?; [[ $rc != 124 ]] || sync_error=SYNC_TIMEOUT; return "$rc"; }
  if [[ -d /run/systemd/system && -f /etc/systemd/system/server-tools-scheduler.service ]]; then
   safe_path /etc/systemd/system/server-tools-scheduler.service
   grep -Fxq '# Managed by server-tools.' /etc/systemd/system/server-tools-scheduler.service || return 1
   systemctl stop server-tools-scheduler.service || return 1
  fi
  rm -f -- "$runtime/locks/scheduler-ready"
  touch "$state/checkout-incomplete" || return 1
  # No dispatch until the complete checkout and its tracked content are verified.
  git -C "$target" checkout -f -B "$branch" "refs/remotes/origin/$branch" &&
  git -C "$target" reset --hard "refs/remotes/origin/$branch" &&
  git -C "$target" clean -ffdx &&
  git -C "$target" diff --quiet HEAD -- &&
  [[ "$(git -C "$target" rev-parse HEAD)" == "$(git -C "$target" rev-parse "refs/remotes/origin/$branch")" ]] || return 1
 else
  if [[ -e "$target" ]]; then
   [[ -d "$target" && -z $(ls -A "$target") ]] || { echo "Unsafe or damaged checkout; manual inspection required" >&2; return 1; }
   rmdir "$target" || return 1
  fi
  stage=$(mktemp -d /opt/.server-tools.XXXXXX) || return 1
  if timeout "$network" /usr/bin/git -c core.hooksPath=/dev/null -c http.sslVerify=true -c http.followRedirects=false -c protocol.file.allow=never -c protocol.ext.allow=never clone --no-tags --branch "$branch" --single-branch "$repo" "$stage"; then :; else rc=$?; [[ $rc != 124 ]] || sync_error=SYNC_TIMEOUT; rm -rf -- "$stage"; return "$rc"; fi
  chmod 755 "$stage"
  mv -T -- "$stage" "$target" || return 1
 fi
}
if (( config_ok )) && { [[ ${1:-} == --sync-now || ${1:-} == --repair-sync ]] || [[ "$current_branch" != "$branch" && "$attempt_branch" != "$branch" ]] || (( now-last >= interval && now-attempt >= retry )); }; then
 if flock -n -x 8; then
  printf '%s\n' "$now" > "$state/last-attempt"
  printf '%s\n' "$branch" > "$state/last-attempt-branch"
  if sync_repo; then
   safe_tree "$target"
   rm -f -- "$state/checkout-incomplete"
   date +%s > "$state/last-success"
   echo "server-tools: sync successful (branch=$branch)"
   flock -u 8
   report_framework framework_recovery sync
  else
   rc=$?
   flock -u 8
   report_framework framework_failure sync "$sync_error" "Git synchronization failed" "$rc"
   die "$sync_error: Sync failed; retry later"
  fi
 elif [[ ${1:-} == --sync-now || ${1:-} == --repair-sync ]]; then
  die "Repository busy"
 fi
fi
[[ ! -e "$state/checkout-incomplete" ]] || die "CHECKOUT_INVALID: incomplete synchronization; dispatch withheld"
[[ -d "$target" ]] || die "CHECKOUT_INVALID: Checkout unavailable"
safe_tree "$target"
[[ "$(git -C "$target" remote get-url origin)" == "$repo" ]] || die "CHECKOUT_INVALID: Unexpected remote"
[[ -f "$target/bootstrap/dispatch.sh" && -f "$target/bootstrap/apply-permissions.sh" ]] || die "CHECKOUT_INVALID: Dispatcher unavailable"
for entry in "$target/bootstrap/dispatch.sh" "$target/bootstrap/apply-permissions.sh"; do
 [[ $(stat -c '%u:%g' -- "$entry") == 0:0 ]] || chown root:root "$entry"
 [[ $(stat -c '%a' -- "$entry") == 755 ]] || chmod 755 "$entry"
done
flock -n -s 8 || exit 0
if [[ $(git -C "$target" symbolic-ref --quiet --short HEAD) != "$branch" ]]; then
 flock -u 8
 report_framework framework_failure branch BRANCH_MISMATCH "Selected branch not checked out" 1
 die "BRANCH_MISMATCH: dispatch withheld"
fi
flock -u 8
report_framework framework_recovery branch
# Retry outstanding sync recovery notifications even between regular fetches.
if (( last >= attempt )) && [[ "$current_branch" == "$branch" ]]; then report_framework framework_recovery sync; fi
# A deliberately selected older release can still use its own cron dispatcher.
# Remove only units/cron entries owned by this framework; never run both.
restore_legacy_trigger(){
 local name path cron=/etc/cron.d/server-tools
 local legacy='* * * * * root /usr/local/sbin/server-tools-launcher >> /var/log/server-tools/launcher.log 2>&1'
 local -a managed=()
 for name in server-tools-scheduler.service server-tools-maintenance.timer server-tools-maintenance.service; do
  path=/etc/systemd/system/$name
  if [[ -e "$path" || -L "$path" ]]; then
   safe_path "$path"
   [[ -f "$path" && $(stat -c %h "$path") == 1 ]] || return 1
   grep -Fxq '# Managed by server-tools.' "$path" || return 1
   managed+=("$path")
  fi
 done
 safe_path /etc/cron.d
 if [[ -e "$cron" || -L "$cron" ]]; then
  safe_path "$cron"
  [[ -f "$cron" && $(stat -c %h "$cron") == 1 && $(<"$cron") == "$legacy" ]] || return 1
 fi
 if (( ${#managed[@]} )); then
  systemctl disable --now server-tools-scheduler.service server-tools-maintenance.timer || return 1
  rm -f -- "${managed[@]}" "$runtime/locks/scheduler-ready"
  systemctl daemon-reload || return 1
 fi
 if [[ ! -e "$cron" && ! -L "$cron" ]]; then
  (umask 077; set -o noclobber; printf '%s\n' "$legacy" > "$cron") || return 1
 fi
 systemctl enable --now cron
}
if [[ ! -f "$target/scheduler/daemon.py" && -d /run/systemd/system && -e /etc/systemd/system/server-tools-scheduler.service ]]; then
 restore_legacy_trigger || die "Legacy trigger migration failed"
fi
flock -n -s 8 || exit 0
if /usr/bin/bash "$target/bootstrap/dispatch.sh" 9>&-; then
 flock -u 8
 report_framework framework_recovery dispatch
 # Record a deadline only after a successful pass. Local setting or unit
 # changes invalidate the shortcut. Retry failures without a cached deadline.
 if (( config_ok )) && [[ -f "$target/scheduler/daemon.py" && -f "$runtime/locks/scheduler-ready" ]]; then
  printf -v completed '%(%s)T' -1
  last=$(cat "$state/last-success" 2>/dev/null || echo 0)
  attempt=$(cat "$state/last-attempt" 2>/dev/null || echo 0)
  if [[ "$last" =~ ^[0-9]{1,12}$ && "$attempt" =~ ^[0-9]{1,12}$ ]] &&
     [[ -n "$settings_stamp" ]] &&
     [[ "$settings_stamp" == "$(stat -c '%d:%i:%f:%u:%g:%h:%s:%y:%z' -- /etc/server-tools/config/sync.conf "$target/config/sync.conf" "$auth_file" 2>/dev/null)" ]] &&
     signature=$(maintenance_signature 2>/dev/null); then
   next=$((last+interval))
   (( next >= attempt+retry )) || next=$((attempt+retry))
   (( next <= completed+3600 )) || next=$((completed+3600))
   tmp=$(mktemp "$runtime/locks/.maintenance-next.XXXXXX")
   printf '%s\n%s\n%s\n' "$completed" "$next" "$signature" > "$tmp"
   chmod 600 "$tmp"
   mv -fT -- "$tmp" "$gate"
  fi
 fi
else
 rc=$?
 flock -u 8
 report_framework framework_failure dispatch DISPATCH_FAILED "Dispatcher failed" "$rc"
 die "DISPATCH_FAILED: Dispatcher failed"
fi
