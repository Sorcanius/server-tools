#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ $EUID == 0 ]] || { echo "Root required" >&2; exit 1; }

repo=/opt/server-tools
# A full bootstrap pass owns readiness. The resident scheduler waits until
# the configuration/identity/permissions are prepared again.
rm -f -- /run/server-tools/locks/scheduler-ready
source "$repo/lib/framework-events.sh"
framework_step() {
    local stage=$1 code=$2 message=$3 rc
    shift 3
    if "$@"; then framework_recovery "$stage"; return 0; else rc=$?; fi
    framework_failure "$stage" "$code" "$message" "$rc"
    return "$rc"
}
framework_step permissions PERMISSION_FAILED "Permission enforcement failed" "$repo/bootstrap/apply-permissions.sh"
source "$repo/lib/device-id.sh"
framework_step device-identity DEVICE_ID_INIT_FAILED "Device identity initialization failed" _device_id_init /etc/server-tools /var/lib/server-tools
# Publish actual checkout metadata before dependency/configuration work, so
# non-root senders do not depend on sync.conf or on later dispatch success.
publish_checkout_metadata() (
    local public=/var/lib/server-tools/public p mode branch revision
    for p in /var/lib/server-tools "$public"; do
        [[ ! -L "$p" ]] || exit 1
        if [[ -e "$p" ]]; then
            [[ -d "$p" && $(stat -c %u -- "$p") == 0 ]] || exit 1
            mode=$(stat -c %a -- "$p") || exit 1
            (( (8#$mode & 0022) == 0 )) || exit 1
        fi
    done
    if [[ ! -d "$public" || $(stat -c '%u:%g:%a' -- "$public") != 0:0:755 ]]; then
        install -d -o root -g root -m 755 "$public" || exit 1
    fi
    branch=$(git -C "$repo" symbolic-ref --quiet --short HEAD) || exit 1
    case "$branch" in main|testing|development) ;; *) exit 1;; esac
    revision=$(git -C "$repo" rev-parse HEAD) || exit 1
    [[ "$revision" =~ ^[0-9a-f]{40,64}$ ]] || exit 1
    publish_value() (
        local target=$1 value=$2 tmp
        if [[ -f "$target" && ! -L "$target" &&
              $(stat -c '%u:%g:%a:%h' -- "$target") == 0:0:644:1 ]] &&
              cmp -s -- "$target" <(printf '%s\n' "$value"); then
            exit 0
        fi
        tmp=$(mktemp "$public/.metadata.XXXXXX") || exit 1
        trap 'rm -f -- "$tmp"' EXIT
        printf '%s\n' "$value" > "$tmp" && chmod 644 "$tmp" && mv -fT -- "$tmp" "$target"
    )
    publish_value "$public/branch" "$branch" && publish_value "$public/revision" "$revision"
)
framework_step checkout-metadata CHECKOUT_METADATA_FAILED "Checkout metadata publication failed" publish_checkout_metadata
# The parent launcher already owns launcher.lock and passes the shared
# repository lock. Do not call manage-server-tools.sh (would lock recursively).
# Preserve the existing cheap comparison on the common unchanged path;
# neither an updater process nor extra Git commands are needed in that case.
if _framework_launcher_matches /usr/local/sbin/server-tools-launcher "$repo/bootstrap/server-tools-launcher.sh" 700 &&
   _framework_launcher_matches /usr/local/lib/server-tools/config.py "$repo/lib/config.py" 600; then
    framework_recovery launcher-update
    framework_recovery launcher-version
else
    if ! framework_step launcher-update LAUNCHER_UPDATE_FAILED "Automatic launcher update failed" \
        /usr/bin/python3 -I -B "$repo/bootstrap/launcher-update.py" automatic; then
        framework_launcher_status /usr/local/sbin/server-tools-launcher /usr/local/lib/server-tools/config.py
        /usr/bin/python3 -I -B "$repo/lib/monitoring_inventory.py" launcher || true
        exit 1
    fi
    framework_launcher_status /usr/local/sbin/server-tools-launcher /usr/local/lib/server-tools/config.py
fi
# Publish protected hash-only evidence for the unprivileged inventory job.
/usr/bin/python3 -I -B "$repo/lib/monitoring_inventory.py" launcher || true
# The helper records metadata only; missing/changed files, checkout changes,
# failed maintenance and periodic revalidation all force a full pass.
maintenance=$(/usr/bin/python3 -I -B "$repo/bootstrap/maintenance.py" check) || maintenance=
if [[ "$maintenance" != current ]]; then
    maintenance_ok=1
    packages=()
    missing=()
    while IFS= read -r p; do
        [[ $p =~ ^[a-z0-9][a-z0-9.+-]*$ ]] || continue
        packages+=("$p")
    done < "$repo/config/base-packages.conf"
    declare -A installed=()
    if (( ${#packages[@]} )); then
        # dpkg-query may return nonzero when some requested packages are absent.
        package_status=$(dpkg-query -W -f='${binary:Package}\t${db:Status-Status}\n' "${packages[@]}" 2>/dev/null || true)
        while IFS=$'\t' read -r p status; do
            [[ "$status" == installed && -n "$p" ]] || continue
            installed[${p%%:*}]=1
        done <<< "$package_status"
        for p in "${packages[@]}"; do
            [[ -v installed[$p] ]] || missing+=("$p")
        done
    fi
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
        maintenance_ok=0
    fi

    # Bootstrap configuration lifecycle uses the common library; the independent
    # installed launcher still reads its settings without depending on the checkout.
    if ! /usr/bin/python3 -I -B "$repo/lib/config.py" sync \
        --defaults "$repo/config/sync.conf" \
        --local /etc/server-tools/config/sync.conf --gid 0 --mode 600; then
        echo "server-tools: sync.conf reconciliation failed; leaving independent jobs available" >&2
        maintenance_ok=0
    fi

    if ! framework_step credentials CONFIG_SYNC_FAILED "Credential configuration synchronization failed" /usr/bin/python3 -I -B "$repo/bootstrap/sync-env.py"; then
        echo "server-tools: credential configuration unavailable; independent jobs remain available" >&2
        maintenance_ok=0
    fi
    # Optional monitoring config must not prevent unrelated jobs from running.
    if ! /usr/bin/python3 -I -B "$repo/lib/system-monitor-config.py" sync; then
        echo "server-tools: system-monitor configuration sync failed" >&2
        maintenance_ok=0
    fi

    # The previous monitoring threshold sync provisions the trusted jobs directory.
    if ! /usr/bin/python3 -I -B "$repo/lib/config.py" sync \
        --defaults "$repo/config/monitoring.conf" \
        --local /etc/server-tools/jobs/monitoring.conf --gid "$(getent group server-tools | cut -d: -f3)" --mode 640; then
        echo "server-tools: monitoring configuration sync failed" >&2
        maintenance_ok=0
    fi
    # Optional PV configuration is managed with the common configuration lifecycle.
    if ! /usr/bin/python3 -I -B "$repo/jobs/pv-forecast/forecast.py" sync; then
        echo "server-tools: pv-forecast configuration sync failed" >&2
        maintenance_ok=0
    fi

    framework_step scheduler-config CONFIG_SYNC_FAILED "Scheduler configuration synchronization failed" /usr/bin/python3 -I -B "$repo/scheduler/configuration.py" sync

    framework_step permissions PERMISSION_FAILED "Permission enforcement failed" "$repo/bootstrap/apply-permissions.sh"
    if (( maintenance_ok )) && [[ "$maintenance" =~ ^[0-9a-f]{64}$ ]]; then
        /usr/bin/python3 -I -B "$repo/bootstrap/maintenance.py" record "$maintenance" || true
    fi
else
    # Successful maintenance can still have outstanding recovery notifications.
    framework_recovery dependency
    framework_recovery logrotate
    framework_recovery credentials
    framework_recovery scheduler-config
fi
framework_step scheduler SCHEDULER_FAILED "Scheduler service setup failed" /usr/bin/bash "$repo/bootstrap/install-runtime.sh"
# Independent jobs remain available even if optional reconciliation failed.
if [[ ${maintenance_ok:-1} == 0 ]]; then exit 1; fi
