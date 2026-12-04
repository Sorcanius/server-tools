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

# Persist a baseline only if the API describes the installed depot.
# A stale API or a release during SteamCMD must not be recorded as installed.
if online=$(pz_online_manifest 2>/dev/null) &&
    installed_gid=$(pz_installed_manifest 2>/dev/null) &&
    pz_store_manifest_state "$online" "$installed_gid"; then
    echo "project-zomboid: installed manifest baseline recorded"
else
    echo "project-zomboid: warning: manifest baseline could not be verified; automatic update check requires a valid baseline" >&2
fi

echo "Starting Project Zomboid Server..."
cd "$PZ_INSTALL_DIR"
exec "$PZ_INSTALL_DIR/start-server.sh" -servername "$PZ_SERVER_NAME" < "$PZ_CONTROL_FIFO"
