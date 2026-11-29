#!/usr/bin/env bash
set -Eeuo pipefail
umask 022
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/usr/games

source /opt/server-tools/projects/project-zomboid/lib/common.sh

command -v steamcmd >/dev/null 2>&1 || { echo "project-zomboid: steamcmd not found" >&2; exit 1; }
[[ -x "$PZ_INSTALL_DIR/start-server.sh" ]] || { echo "project-zomboid: start-server.sh missing in $PZ_INSTALL_DIR" >&2; exit 1; }

steamcmd +runscript "$PZ_STEAM_RUNSCRIPT"

# Reapply heap settings after Steam validation; preserve other JVM options.
command -v jq >/dev/null 2>&1 || { echo "project-zomboid: jq not found" >&2; exit 1; }
java_xms=1g
java_xmx=6g
java_config="$PZ_INSTALL_DIR/ProjectZomboid64.json"
echo "Configuring Java memory: Xms=$java_xms, Xmx=$java_xmx"
tmp_config=$(mktemp "${java_config}.XXXXXX")
trap 'rm -f -- "$tmp_config"' EXIT
jq -e --arg xms "-Xms$java_xms" --arg xmx "-Xmx$java_xmx" '
    if (.vmArgs | type) != "array" then error("vmArgs must be an array")
    else .vmArgs |= (map(select((startswith("-Xms") or startswith("-Xmx")) | not)) + [$xms, $xmx])
    end
' "$java_config" > "$tmp_config"
chmod --reference="$java_config" "$tmp_config"
mv -f -- "$tmp_config" "$java_config"
trap - EXIT

if [[ -d "$PZ_STATE_DIR" && -w "$PZ_STATE_DIR" ]]; then
    if manifest=$(pz_online_manifest 2>/dev/null) && [[ "$manifest" =~ ^[0-9]+$ ]]; then
        tmp=$(mktemp "$PZ_STATE_DIR/.server-manifest.XXXXXX")
        printf '%s\n' "$manifest" > "$tmp"
        mv -f "$tmp" "$PZ_STATE_DIR/server-manifest"
    else
        echo "project-zomboid: warning: could not refresh online manifest state" >&2
    fi
else
    echo "project-zomboid: warning: state directory not writable: $PZ_STATE_DIR" >&2
fi

echo "Starting Project Zomboid Server..."
cd "$PZ_INSTALL_DIR"
exec "$PZ_INSTALL_DIR/start-server.sh" -servername "$PZ_SERVER_NAME" < "$PZ_CONTROL_FIFO"
