#!/usr/bin/env bash
set -Eeuo pipefail
umask 022
cd /
unset BASH_ENV ENV CDPATH GIT_DIR GIT_WORK_TREE GIT_CONFIG GIT_CONFIG_COUNT GIT_CONFIG_PARAMETERS GIT_CONFIG_SYSTEM GIT_SSL_NO_VERIFY GIT_SSL_CAINFO GIT_SSL_CAPATH GIT_PROXY_COMMAND GIT_SSH GIT_SSH_VARIANT
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
export GIT_CONFIG_COUNT=3 GIT_CONFIG_KEY_0=http.sslVerify GIT_CONFIG_VALUE_0=true GIT_CONFIG_KEY_1=http.followRedirects GIT_CONFIG_VALUE_1=false GIT_CONFIG_KEY_2=core.hooksPath GIT_CONFIG_VALUE_2=/dev/null
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
export GIT_SSH_COMMAND='/usr/bin/ssh -F /dev/null -i /etc/server-tools/credentials/github.key -o IdentitiesOnly=yes -o IdentityAgent=none -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/etc/server-tools/credentials/github_known_hosts -o GlobalKnownHostsFile=/dev/null -o HostKeyAlgorithms=ssh-ed25519 -o ConnectTimeout=15'
export GIT_TERMINAL_PROMPT=0
readonly target=/opt/server-tools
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

readonly account=server-tools launcher=/usr/local/sbin/server-tools-launcher
readonly config_dir=/usr/local/lib/server-tools
die(){ echo "server-tools: $*" >&2; exit 1; }
require_root(){ [[ $EUID == 0 ]] || die "Root required"; }
safe_path(){
 local p=$1 m
 while [[ "$p" != / ]]; do
  [[ -e "$p" && ! -L "$p" && $(stat -c %u -- "$p") == 0 ]] || die "Unsafe path: $p"
  m=$(stat -c %a -- "$p")
  (( (8#$m & 0022) == 0 )) || die "Non-root writable path: $p"
  p=$(dirname -- "$p")
 done
}
safe_checkout(){
 local bad
 safe_path "$target"
 bad=$(find "$target" \( -type l -o ! -user root -o -perm /022 -o \( ! -type f ! -type d \) \) -print -quit) || die "Checkout inspection failed"
 [[ -z "$bad" ]] || die "Unsafe checkout entry: $bad"
}
check_local(){
 for p in /opt /etc /var /var/lib /var/log /run /usr/local/sbin; do safe_path "$p"; done
 for p in /etc/server-tools /etc/server-tools/config /etc/server-tools/credentials /var/lib/server-tools /var/log/server-tools /run/server-tools /run/server-tools/locks "$launcher"; do
  [[ ! -e "$p" && ! -L "$p" ]] || safe_path "$p"
 done
 if [[ -e "$target" || -L "$target" ]]; then safe_checkout; fi
}
install_base(){
 # Bootstrap list is intentionally independent of the checkout.
 local p missing=()
 for p in git curl jq mosquitto-clients cron util-linux ca-certificates openssh-client python3; do
  [[ $(dpkg-query -W -f='${db:Status-Status}' "$p" 2>/dev/null || true) == installed ]] || missing+=("$p")
 done
 if (( ${#missing[@]} )); then apt-get update; DEBIAN_FRONTEND=noninteractive apt-get install -y "${missing[@]}"; fi
}
setup_account(){
 local n
 if id "$account" >/dev/null 2>&1; then
  [[ $(id -gn "$account") == "$account" && $(id -u "$account") != 0 && $(getent passwd "$account" | cut -d: -f7) == /usr/sbin/nologin ]] || die "Existing service account inconsistent"
  return
 fi
 getent group "$account" >/dev/null && die "Unexpected existing group"
 for ((n=621;n<=999;n++)); do
  if ! getent passwd "$n" >/dev/null && ! getent group "$n" >/dev/null; then
   groupadd --system --gid "$n" "$account"
   useradd --system --uid "$n" --gid "$n" --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin "$account"
   return
  fi
 done
 die "No free UID/GID from 621 to 999"
}
setup_dirs(){
 install -d -o root -g root -m 755 /etc/server-tools /var/lib/server-tools /var/log/server-tools /run/server-tools
 install -d -o root -g root -m 700 /etc/server-tools/config /etc/server-tools/scheduler /var/lib/server-tools/bootstrap /var/log/server-tools/jobs
 install -d -o root -g "$account" -m 750 /etc/server-tools/credentials
 install -d -o "$account" -g "$account" -m 750 /var/lib/server-tools/mqtt
}
setup_github(){
 local repo=$ssh_repo
 local key=/etc/server-tools/credentials/github.key
 local hosts=/etc/server-tools/credentials/github_known_hosts
 local answer
 [[ ! -L "$key" && ! -L "$key.pub" && ! -L "$hosts" ]] || die "Unexpected credential symlink"
 if [[ ! -e "$key" ]]; then
  [[ ! -e "$key.pub" ]] || die "Public key exists but private key is missing"
  (umask 077; ssh-keygen -q -t ed25519 -N '' -C "server-tools@$(hostname)" -f "$key")
 fi
 chown root:root "$key"
 chmod 600 "$key"
 if [[ ! -e "$key.pub" ]]; then
  (umask 077; ssh-keygen -y -f "$key" > "$key.pub")
 fi
 chown root:root "$key.pub"
 chmod 644 "$key.pub"
 # Pinned public host key from https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints
 if [[ ! -e "$hosts" ]]; then
  (umask 077; set -o noclobber; printf '%s\n' 'github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl' > "$hosts")
 fi
 chown root:root "$hosts"
 chmod 600 "$hosts"
 until timeout 30 git ls-remote --exit-code "$repo" refs/heads/main >/dev/null; do
  echo "GitHub access not available. Add this PUBLIC key as a read-only Deploy Key:"
  echo "https://github.com/Sorcanius/server-tools/settings/keys"
  cat "$key.pub"
  if ! read -r -p "Press Enter to retry, or q to quit: " answer </dev/tty; then
   die "Interactive terminal required to register the Deploy Key"
  fi
  [[ "$answer" != q && "$answer" != Q ]] || die "Installation paused; rerun after registering the key"
 done
}
choose_auth(){
 local answer
 if [[ -e "$auth_file" ]]; then
  read_auth || die "Invalid GitHub authentication configuration"
  return
 fi
 if timeout 30 git -c credential.helper= ls-remote --exit-code "$https_repo" refs/heads/main >/dev/null 2>&1; then
  echo "Public HTTPS access available." >&2
  echo "[1] HTTPS (public, no credentials) [2] SSH (deploy key)" >&2
  if [[ -t 0 ]]; then
   read -r -p "Select [1]: " answer </dev/tty
  else
   answer=1
  fi
  case "$answer" in ""|1) echo https;; 2) echo ssh;; *) die "Invalid selection";; esac
 else
  echo "Anonymous HTTPS unavailable (private repository or network failure)." >&2
  if ! read -r -p "Configure SSH? [y/N] " answer </dev/tty; then die "Use an interactive terminal"; fi
  case "$answer" in y|Y|yes) echo ssh;; *) die "Installation paused";; esac
 fi
}
verify_auth(){
 case "$1" in
  ssh) setup_github ;;
  https) timeout 30 git -c credential.helper= ls-remote --exit-code "$https_repo" refs/heads/main >/dev/null || die "Anonymous HTTPS access failed" ;;
  *) die "Expected https or ssh" ;;
 esac
}
save_auth(){
 local tmp
 tmp=$(mktemp /etc/server-tools/config/.github.conf.XXXXXX)
 printf '%s\n' '# Authentication method: https (public) or ssh (public/private).' "AUTH_METHOD=$1" > "$tmp"
 chmod 600 "$tmp"
 mv -T -- "$tmp" "$auth_file"
}
change_auth(){
 require_root
 check_local
 local mode="${1:-}" old remote
 case "$mode" in https|ssh) ;; *) die "Usage: $0 auth {https|ssh}";; esac
 [[ -d "$target/.git" && ! -L "$target" && ! -L "$target/.git" && $(stat -c %u:%g "$target") == 0:0 ]] || die "Unsafe or missing checkout"
 old=$(read_auth) || die "Invalid current authentication configuration"
 remote=$(git -C "$target" remote get-url origin)
 [[ "$remote" == "$(repo_for "$old")" ]] || die "Unexpected remote"
 verify_auth "$mode"
 install -d -o root -g root -m 755 /run/server-tools
 install -d -o root -g root -m 700 /run/server-tools/locks
 (
  flock -n -x 9 || die "Launcher busy; retry"
  flock -n -x 8 || die "Repository busy; retry"
  git -C "$target" remote set-url origin "$(repo_for "$mode")"
  if ! save_auth "$mode"; then
   git -C "$target" remote set-url origin "$remote"
   die "Could not save authentication configuration"
  fi
 ) 9>/run/server-tools/locks/launcher.lock 8<>/run/server-tools/locks/repository.lock
 echo "Authentication changed to $mode. Existing SSH keys are preserved."
 "$launcher" --sync-now
}
update_launcher(){
 require_root
 check_local
 install -d -o root -g root -m 755 /run/server-tools
 install -d -o root -g root -m 700 /run/server-tools/locks
 (
  flock -x 9
  flock -s 8
  safe_checkout
  [[ -f "$target/bootstrap/server-tools-launcher.sh" && -f "$target/lib/config.py" ]] || die "Launcher sources unavailable"
  safe_path /usr/local/lib
  if [[ -e "$config_dir" || -L "$config_dir" ]]; then
   safe_path "$config_dir"
   [[ -d "$config_dir" ]] || die "Invalid installed library directory"
  fi
  install -d -o root -g root -m 700 "$config_dir"
  if [[ -e "$config_dir/config.py" || -L "$config_dir/config.py" ]]; then
   safe_path "$config_dir/config.py"
   [[ -f "$config_dir/config.py" && $(stat -c %h "$config_dir/config.py") == 1 ]] || die "Invalid installed library"
  fi
  /usr/bin/bash -n "$target/bootstrap/server-tools-launcher.sh"
  /usr/bin/python3 -I -B -c 'import sys; compile(open(sys.argv[1], "rb").read(), sys.argv[1], "exec")' "$target/lib/config.py"
  tmp_launcher=$(mktemp /usr/local/sbin/.server-tools-launcher.XXXXXX)
  tmp_library=$(mktemp "$config_dir/.config.XXXXXX")
  trap 'rm -f -- "$tmp_launcher" "$tmp_library"' EXIT
  install -o root -g root -m 600 "$target/lib/config.py" "$tmp_library"
  install -o root -g root -m 700 "$target/bootstrap/server-tools-launcher.sh" "$tmp_launcher"
  # Publish the compatible helper first; both replacements are atomic.
  mv -fT -- "$tmp_library" "$config_dir/config.py"
  mv -fT -- "$tmp_launcher" "$launcher"
 ) 9>/run/server-tools/locks/launcher.lock 8<>/run/server-tools/locks/repository.lock
 echo "Launcher and configuration library updated: $launcher"
}
install_all(){
 local mode repo
 require_root
 check_local
 [[ ! -L /opt && ! -L "$target" ]] || die "Unsafe checkout path"
 install_base
 setup_account
 setup_dirs
 mode=$(choose_auth)
 verify_auth "$mode"
 repo=$(repo_for "$mode")
 if [[ ! -d "$target/.git" ]]; then
  [[ ! -e "$target" || ( -d "$target" && -z $(ls -A "$target") ) ]] || die "Target not empty"
  git clone --branch main --single-branch "$repo" "$target"
 fi
 [[ $(stat -c %u:%g "$target") == 0:0 && ! -L "$target/.git" ]] || die "Unsafe repository owner"
 [[ $(git -C "$target" remote get-url origin) == "$repo" ]] || die "Unexpected remote"
 save_auth "$mode"
 if [[ ! -e "$launcher" ]]; then
  update_launcher
 fi
 "$launcher" --sync-now
 echo "Installation finished. Configure /etc/server-tools/credentials/mqtt.env"
}
show_status(){
 require_root
 check_local
 local rc=0 name value
 echo "=== Effective configuration ==="
 "$launcher" --check-config || rc=1
 echo "=== Checkout ==="
 git -C "$target" status --short --branch || rc=1
 git -C "$target" log -1 --oneline || rc=1
 echo "=== Synchronization state ==="
 for name in last-success last-attempt last-attempt-branch; do
  value=$(cat "/var/lib/server-tools/bootstrap/$name" 2>/dev/null || true)
  if [[ "$name" != last-attempt-branch && "$value" =~ ^[0-9]{1,12}$ ]]; then
   value=$(date -u -d "@$value" --iso-8601=seconds)
  fi
  printf '%s=%s\n' "$name" "${value:-unknown}"
 done
 for name in bootstrap/server-tools-launcher.sh lib/config.py; do
  if [[ "$name" == bootstrap/* ]]; then value=$launcher; else value=$config_dir/config.py; fi
  if cmp -s "$target/$name" "$value"; then
   printf '%s=up-to-date\n' "$name"
  else
   printf '%s=update-required-or-missing\n' "$name"
   rc=1
  fi
 done
 if [[ -e /var/lib/server-tools/bootstrap/checkout-incomplete ]]; then echo "checkout-incomplete=true"; rc=1; fi
 echo "=== Active framework incidents ==="
 for name in /var/lib/server-tools/bootstrap/framework-events/*.active; do
  [[ -f "$name" ]] || continue
  printf "%s: " "$(basename "$name")"; cat "$name"; rc=1
 done
 echo "=== Runtime ==="
 systemctl is-active server-tools-scheduler.service || rc=1
 systemctl is-active server-tools-maintenance.timer || rc=1
 [[ -f /run/server-tools/locks/scheduler-ready ]] || { echo "Scheduler preparation missing"; rc=1; }
 if [[ -e /etc/cron.d/server-tools || -L /etc/cron.d/server-tools ]]; then
  echo "Unexpected legacy cron entry"; rc=1
 fi
 return "$rc"
}
uninstall_framework(){
 require_root
 check_local
 local action="${1:---dry-run}"
 case "$action" in --dry-run|--apply) ;; *) die "Use uninstall --dry-run or --apply";; esac
 echo "Remove framework scheduler/maintenance units, obsolete cron entry, installed launcher/helper, managed logrotate rule and checkout."
 echo "Preserve /etc/server-tools, /var/lib/server-tools, /var/log/server-tools, service account, packages and external services."
 [[ "$action" == --apply ]] || return 0
 install -d -o root -g root -m 700 /run/server-tools/locks
 (
  flock -n -x 9 || die "Launcher busy; retry"
  flock -n -x 8 || die "Repository busy; retry"
  safe_checkout
  [[ "$(git -C "$target" remote get-url origin)" == "$https_repo" || "$(git -C "$target" remote get-url origin)" == "$ssh_repo" ]] || die "Unexpected remote"
  if [[ -e /etc/logrotate.d/server-tools || -L /etc/logrotate.d/server-tools ]]; then
   safe_path /etc/logrotate.d/server-tools
   grep -Fxq '# Managed by server-tools. Changes belong in the repository.' /etc/logrotate.d/server-tools || die "Unmanaged logrotate rule"
  fi
  local name path
  local -a managed=()
  for name in server-tools-scheduler.service server-tools-maintenance.timer server-tools-maintenance.service; do
   path=/etc/systemd/system/$name
   if [[ -e "$path" || -L "$path" ]]; then
    safe_path "$path"
    [[ -f "$path" && $(stat -c %h "$path") == 1 ]] || die "Invalid unit $name"
    grep -Fxq '# Managed by server-tools.' "$path" || die "Unmanaged unit $name"
    managed+=("$path")
   fi
  done
  if (( ${#managed[@]} )); then
   systemctl disable --now server-tools-scheduler.service server-tools-maintenance.timer
   rm -f -- "${managed[@]}"
   systemctl daemon-reload
  fi
  rm -f -- /run/server-tools/locks/scheduler-ready /run/server-tools/locks/maintenance-next
  rm -f -- /etc/cron.d/server-tools
  rm -f -- "$launcher" "$config_dir/config.py" /etc/logrotate.d/server-tools
  rm -rf -- "$target"
 ) 9>/run/server-tools/locks/launcher.lock 8<>/run/server-tools/locks/repository.lock
 echo "Framework removed; local data preserved"
}
regenerate_device_id(){
 require_root
 [[ "${1:-}" == --apply ]] || die "Use regenerate-device-id --apply on an isolated clone; stop all MQTT senders first"
 check_local
 install -d -o root -g root -m 700 /run/server-tools/locks
 (
  flock -n -x 9 || die "Launcher busy; retry"
  flock -n -x 8 || die "Repository busy; retry"
  safe_checkout
  [[ -f "$target/lib/device-id.sh" ]] || die "Device identity helper unavailable"
  source "$target/lib/device-id.sh"
  _device_id_init /etc/server-tools /var/lib/server-tools regenerate || die "Device identity regeneration failed; inspect local files"
 ) 9>/run/server-tools/locks/launcher.lock 8<>/run/server-tools/locks/repository.lock
 echo "New device identity created. Check network and sender configuration before restarting services."
}
case "${1:-help}" in
 install|auto) install_all ;;
 auth) change_auth "${2:-}" ;;
 launcher-update) update_launcher ;;
 regenerate-device-id) regenerate_device_id "${2:-}" ;;
 sync) require_root; "$launcher" --sync-now ;;
 repair-sync) require_root; "$launcher" --repair-sync ;;
 check-config) require_root; "$launcher" --check-config ;;
 status|health-check) show_status ;;
 uninstall) uninstall_framework "${2:---dry-run}" ;;
 help|-h|--help) echo "Usage: $0 {install|auto|sync|repair-sync|check-config|launcher-update|status|health-check|regenerate-device-id --apply|uninstall|help|auth https|auth ssh}" ;;
 *) die "Unknown action" ;;
esac
