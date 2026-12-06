#!/usr/bin/env bash
# Persistent, installation-scoped UUID. No hardware/network-derived identity.
_device_id_valid() {
    [[ "$1" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$ ]]
}

_device_id_read() {
    local file=$1 id
    [[ -f "$file" && ! -L "$file" ]] || return 1
    IFS= read -r id < "$file" || return 1
    _device_id_valid "$id" && cmp -s -- "$file" <(printf '%s\n' "$id") || return 1
    printf '%s\n' "$id"
}

_device_id_safe_dir() {
    local dir=$1 mode
    [[ -d "$dir" && ! -L "$dir" && $(stat -c %u -- "$dir") == 0 ]] || return 1
    mode=$(stat -c %a -- "$dir") || return 1
    (( (8#$mode & 0022) == 0 ))
}

# Root only, under the existing launcher lock. Parameters permit isolated tests.
# The private file is authoritative; the public file is only a readable copy.
_device_id_init() (
    local config=$1 state=$2 action=${3:-init} public original copy id tmp='' previous=''
    [[ $EUID == 0 ]] || exit 1
    case "$action" in init|regenerate) ;; *) exit 1 ;; esac
    public="$state/public"
    original="$config/device-id"
    copy="$public/device-id"
    umask 077
    _device_id_safe_dir "$config" && _device_id_safe_dir "$state" || exit 1
    if [[ -e "$public" || -L "$public" ]]; then
        _device_id_safe_dir "$public" || exit 1
    else
        install -d -o root -g root -m 755 -- "$public" || exit 1
    fi
    [[ ! -L "$copy" && ( ! -e "$copy" || -f "$copy" ) ]] || exit 1
    trap '[[ -z "$tmp" ]] || rm -f -- "$tmp"' EXIT
    if [[ -e "$original" || -L "$original" ]]; then
        [[ -f "$original" && ! -L "$original" && $(stat -c '%u:%g:%a:%h' -- "$original") == 0:0:600:1 ]] || exit 1
        id=$(_device_id_read "$original") || exit 1
        previous="$id"
    else
        # A surviving public copy indicates loss of the original, not a new install.
        # Never silently change that installation's identity.
        [[ ! -e "$copy" && "$action" == init ]] || exit 1
        id=""
    fi
    if [[ -z "$id" || "$action" == regenerate ]]; then
        IFS= read -r id < /proc/sys/kernel/random/uuid || exit 1
        _device_id_valid "$id" && [[ "$id" != "$previous" ]] || exit 1
        tmp=$(mktemp "$config/.device-id.XXXXXX") || exit 1
        printf '%s\n' "$id" > "$tmp" && chown root:root "$tmp" && chmod 600 "$tmp" || exit 1
        # Atomic rename under the launcher lock. Initial creation never clobbers.
        if [[ "$action" == regenerate ]]; then
            mv -fT -- "$tmp" "$original" || exit 1
        else
            mv -nT -- "$tmp" "$original" || exit 1
            [[ ! -e "$tmp" ]] || exit 1
        fi
        tmp=''
    fi
    if [[ -f "$copy" && $(stat -c '%u:%g:%a:%h' -- "$copy") == 0:0:644:1 ]] &&
        cmp -s -- "$original" "$copy"; then
        exit 0
    fi
    tmp=$(mktemp "$public/.device-id.XXXXXX") || exit 1
    printf '%s\n' "$id" > "$tmp" && chown root:root "$tmp" && chmod 644 "$tmp" && mv -fT -- "$tmp" "$copy" || exit 1
    tmp=''
)
