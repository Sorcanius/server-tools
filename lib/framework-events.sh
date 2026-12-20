#!/usr/bin/env bash
# Caller must hold a verified checkout lock; state directory is root-only.
# Rate-limit attempts (including broker failures) per stage; never mask errors.
_framework_repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
_framework_state=/var/lib/server-tools/bootstrap/framework-events
_framework_now() { date +%s; }
_framework_publish() {
    timeout 10 /usr/bin/bash -c '
        source "$1/lib/mqtt.sh"
        payload=$(mqtt_build_event "$2" server-tools-launcher "$3" "$4" "$5") || exit 1
        mqtt_publish_prepared "$payload"
    ' _ "$_framework_repo" "$@" 8>&- 9>&-
}
_framework_write() {
    local file=$1 value=$2 tmp
    tmp=$(mktemp "$_framework_state/.event.XXXXXX") || return 1
    if ! printf '%s\n' "$value" > "$tmp" || ! mv -fT -- "$tmp" "$file"; then
        rm -f -- "$tmp"; return 1
    fi
}
_framework_incident() {
    local severity=$1
    shift
    local stage=$1 code=$2 message=$3 rc=$4 details=${5:-'{}'} now previous file
    printf '%s server-tools framework: stage=%s error_code=%s exit_code=%s category=%s %s\n' "$(date --iso-8601=seconds)" "$stage" "$code" "$rc" "$severity" "$message" >&2
    [[ "$stage" =~ ^[a-z][a-z-]*$ && "$code" =~ ^[A-Z][A-Z_]*$ ]] || return 0
    install -d -o root -g root -m 700 "$_framework_state" || return 0
    file="$_framework_state/$stage.active"
    now=$(_framework_now) || return 0
    previous=$(cat "$file" 2>/dev/null || true)
    # A new incident code is different; identical incidents repeat after 900 s.
    if [[ ! -e "$_framework_state/$stage.recovery" && "$previous" =~ ^([A-Z_]+)\ ([0-9]{1,12})$ && "${BASH_REMATCH[1]}" == "$code" ]] &&
       (( now >= BASH_REMATCH[2] && now - BASH_REMATCH[2] < 900 )); then return 0; fi
    _framework_write "$file" "$code $now" || return 0
    rm -f -- "$_framework_state/$stage.recovery"
    details=$(jq -ce --arg code "$code" --arg stage "$stage" '. + {error_code:$code,stage:$stage}' <<< "$details") || return 0
    _framework_publish "$severity" "$message" "$rc" "$details" || true
    return 0
}
framework_failure() {
    _framework_incident error "$@"
}
framework_warning() {
    local warning_details=${4:-'{}'}
    _framework_incident warning "$1" "$2" "$3" 0 "$warning_details"
}
# The checkout is already verified and locked. Never open an installed
# component via an unsafe parent, symlink, hard link or special file.
_framework_launcher_matches() {
    local installed=$1 source=$2 expected_mode=$3 p owner mode
    p=${installed%/*}
    while [[ "$p" != / ]]; do
        [[ -d "$p" && ! -L "$p" ]] || return 1
        IFS=: read -r owner mode < <(stat -c '%u:%a' -- "$p") || return 1
        [[ "$owner" == 0 && "$mode" =~ ^[0-7]{1,4}$ ]] || return 1
        (( (8#$mode & 0022) == 0 )) || return 1
        p=${p%/*}; [[ -n "$p" ]] || p=/
    done
    [[ -f "$installed" && ! -L "$installed" &&
       $(stat -c '%u:%g:%a:%h' -- "$installed") == "0:0:$expected_mode:1" ]] || return 1
    cmp -s -- "$source" "$installed"
}
framework_launcher_status() {
    local launcher=$1 library=$2 mismatch=()
    if ! _framework_launcher_matches "$launcher" "$_framework_repo/bootstrap/server-tools-launcher.sh" 700; then
        mismatch+=("launcher")
    fi
    if ! _framework_launcher_matches "$library" "$_framework_repo/lib/config.py" 600; then
        mismatch+=("configuration library")
    fi
    if (( ${#mismatch[@]} )); then
        framework_warning launcher-version LAUNCHER_OUTDATED \
            "Installed component not current or not verifiable: ${mismatch[*]}; launcher-update required"
    else
        framework_recovery launcher-version
    fi
}
framework_recovery() {
    local stage=$1 file now previous code details retry
    [[ "$stage" =~ ^[a-z][a-z-]*$ ]] || return 0
    file="$_framework_state/$stage.active"
    [[ -f "$file" ]] || return 0
    previous=$(cat "$file") || return 0
    [[ "$previous" =~ ^([A-Z_]+)\ ([0-9]{1,12})$ ]] || return 0
    code=${BASH_REMATCH[1]}
    now=$(_framework_now) || return 0
    retry=$(cat "$_framework_state/$stage.recovery" 2>/dev/null || true)
    if [[ "$retry" =~ ^[0-9]{1,12}$ ]] && (( now >= retry && now-retry < 900 )); then return 0; fi
    [[ -f "$_framework_state/$stage.recovery" ]] || printf '%s server-tools framework: stage=%s recovered=%s\n' "$(date --iso-8601=seconds)" "$stage" "$code" >&2
    _framework_write "$_framework_state/$stage.recovery" "$now" || return 0
    details=$(jq -cn --arg stage "$stage" --arg code "$code" '{stage:$stage,error_code:"FRAMEWORK_RECOVERED",recovered_error_code:$code}') || return 0
    if _framework_publish success "Framework stage recovered" 0 "$details"; then
        rm -f -- "$file" "$_framework_state/$stage.recovery"
    fi
    return 0
}
