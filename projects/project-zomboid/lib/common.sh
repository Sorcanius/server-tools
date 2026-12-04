#!/usr/bin/env bash
set -Eeuo pipefail

PZ_CONFIG=/opt/server-tools/projects/project-zomboid/config.conf
[[ -r "$PZ_CONFIG" ]] || { echo "project-zomboid: missing config $PZ_CONFIG" >&2; return 1 2>/dev/null || exit 1; }
source "$PZ_CONFIG"

pz_send_console() {
    local command=${1:?command required}
    [[ -p "$PZ_CONTROL_FIFO" && ! -L "$PZ_CONTROL_FIFO" ]] || { echo "project-zomboid: control FIFO missing: $PZ_CONTROL_FIFO" >&2; return 1; }
    if (( EUID == 0 )); then
        /usr/sbin/runuser -u steam -- /usr/bin/timeout 10 /usr/bin/bash -c '[[ -p "$1" && ! -L "$1" ]] || exit 1; printf "%s\\n" "$2" > "$1"' _ "$PZ_CONTROL_FIFO" "$command"
    else
        printf '%s\n' "$command" > "$PZ_CONTROL_FIFO"
    fi
}

pz_countdown_5m() {
    pz_send_console 'servermsg "Servershutdown in 5 Minutes"'
    sleep 120
    pz_send_console 'servermsg "Servershutdown in 3 Minutes"'
    sleep 60
    pz_send_console 'servermsg "Servershutdown in 2 Minutes"'
    sleep 60
    pz_send_console 'servermsg "Servershutdown in 1 Minute"'
    sleep 30
    pz_send_console 'servermsg "Servershutdown in 30 Seconds"'
    sleep 30
}

# Accept exactly one JSON object. Steam manifest IDs must remain strings:
# converting them to floating point would lose precision.
pz_validate_manifest() {
    jq -ces 'if length == 1 and (.[0] | type == "object")
        and (.[0].gid | type == "string" and test("^[1-9][0-9]*$"))
        and (.[0].download | type == "string" and test("^[0-9]+$"))
        then .[0] | {gid,download} else error("Invalid manifest") end'
}

pz_online_manifest() {
    curl -fsS --max-time 30 "$PZ_MANIFEST_API_BASE/$PZ_APP_ID" |
        jq -ce --arg app "$PZ_APP_ID" --arg depot "$PZ_DEPOT_ID" '.data[$app].depots[$depot].manifests.public' |
        pz_validate_manifest
}

# SteamCMD writes this VDF file in the install directory. Parse only the
# InstalledDepots block and the configured depot, never a similarly named key.
pz_parse_installed_manifest() {
    LC_ALL=C awk -v depot="$PZ_DEPOT_ID" '
        {
            line=$0
            sub(/^[[:space:]]+/, "", line)
            sub(/[[:space:]]+$/, "", line)
            if (line == "") next
            if (line == "{") {
                depth++
                if (pending == "depots") deps=depth
                if (pending == "depot") target=depth
                pending=""
                next
            }
            if (pending != "") { bad=1; pending="" }
            if (line == "}") {
                if (depth == target && target) { target=0; closed++ }
                if (depth == deps && deps) deps=0
                depth--
                if (depth < 0) bad=1
                next
            }
            if (depth == 1 && line == "\"InstalledDepots\"") {
                if (++sections > 1) bad=1
                pending="depots"
            } else if (deps && depth == deps && line == "\"" depot "\"") {
                if (++matches > 1) bad=1
                pending="depot"
            } else if (target && depth == target && line ~ /^"manifest"[[:space:]]+/) {
                if (++ids > 1 || line !~ /^"manifest"[[:space:]]+"[1-9][0-9]*"$/) bad=1
                sub(/^"manifest"[[:space:]]+"/, "", line)
                sub(/"$/, "", line)
                gid=line
            }
        }
        END {
            if (bad || depth != 0 || pending != "" || sections != 1 ||
                matches != 1 || closed != 1 || ids != 1) exit 1
            printf "%s\n", gid
        }
    ' "$1"
}

pz_installed_manifest() {
    local acf="$PZ_INSTALL_DIR/steamapps/appmanifest_$PZ_APP_ID.acf"
    # The game directory is writable by steam. Read it with that identity.
    if (( EUID == 0 )); then
        /usr/sbin/runuser -u steam -- /usr/bin/timeout 5 /usr/bin/bash -c \
            'source /opt/server-tools/projects/project-zomboid/lib/common.sh; pz_installed_manifest'
    else
        [[ -f "$acf" && ! -L "$acf" ]] || return 1
        pz_parse_installed_manifest "$acf"
    fi
}

pz_read_manifest_state() {
    local state_file="$PZ_STATE_DIR/server-manifest"
    if (( EUID == 0 )); then
        /usr/sbin/runuser -u steam -- /usr/bin/timeout 5 /usr/bin/bash -c \
            '[[ -f "$1" && ! -L "$1" ]] && head -c 4096 -- "$1"' _ "$state_file" |
            pz_validate_manifest
    else
        [[ -f "$state_file" && ! -L "$state_file" ]] || return 1
        head -c 4096 -- "$state_file" | pz_validate_manifest
    fi
}

# Called only by the starter after a successful SteamCMD update.
pz_store_manifest_state() (
    local online="$1" installed_gid="$2" tmp gid
    online=$(pz_validate_manifest <<< "$online") || return 1
    gid=$(jq -er '.gid' <<< "$online") || return 1
    [[ "$gid" == "$installed_gid" ]] || return 1
    [[ -d "$PZ_STATE_DIR" && ! -L "$PZ_STATE_DIR" && -w "$PZ_STATE_DIR" ]] || return 1
    umask 077
    tmp=$(mktemp "$PZ_STATE_DIR/.server-manifest.XXXXXX") || return 1
    trap 'rm -f -- "$tmp"' EXIT
    printf '%s\n' "$online" > "$tmp" && mv -T -- "$tmp" "$PZ_STATE_DIR/server-manifest"
)

# Return a decision only with a valid baseline for the actual installed depot.
# A missing or stale baseline must not trigger an automatic restart.
pz_manifest_status() {
    local online state installed_gid="$3" online_gid state_gid online_download state_download
    online=$(pz_validate_manifest <<< "$1") || return 1
    state=$(pz_validate_manifest <<< "$2") || return 1
    online_gid=$(jq -er '.gid' <<< "$online") || return 1
    state_gid=$(jq -er '.gid' <<< "$state") || return 1
    online_download=$(jq -er '.download' <<< "$online") || return 1
    state_download=$(jq -er '.download' <<< "$state") || return 1
    [[ "$installed_gid" == "$state_gid" ]] || return 1
    if [[ "$online_gid" != "$installed_gid" || "$online_download" != "$state_download" ]]; then
        printf '%s\n' update
    else
        printf '%s\n' current
    fi
}
