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
framework_failure() {
    local stage=$1 code=$2 message=$3 rc=$4 details=${5:-'{}'} now previous file
    printf '%s server-tools framework: stage=%s error_code=%s exit_code=%s %s\n' "$(date --iso-8601=seconds)" "$stage" "$code" "$rc" "$message" >&2
    [[ "$stage" =~ ^[a-z][a-z-]*$ && "$code" =~ ^[A-Z][A-Z_]*$ ]] || return 0
    install -d -o root -g root -m 700 "$_framework_state" || return 0
    file="$_framework_state/$stage.active"
    now=$(_framework_now) || return 0
    previous=$(cat "$file" 2>/dev/null || true)
    # A new error code is a different incident; identical errors repeat after 900 s.
    if [[ ! -e "$_framework_state/$stage.recovery" && "$previous" =~ ^([A-Z_]+)\ ([0-9]{1,12})$ && "${BASH_REMATCH[1]}" == "$code" ]] &&
       (( now >= BASH_REMATCH[2] && now - BASH_REMATCH[2] < 900 )); then return 0; fi
    _framework_write "$file" "$code $now" || return 0
    rm -f -- "$_framework_state/$stage.recovery"
    details=$(jq -ce --arg code "$code" --arg stage "$stage" '. + {error_code:$code,stage:$stage}' <<< "$details") || return 0
    _framework_publish error "$message" "$rc" "$details" || true
    return 0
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
