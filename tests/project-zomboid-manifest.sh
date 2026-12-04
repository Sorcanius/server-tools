#!/usr/bin/env bash
set -Eeuo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
# Load production functions without reading a live device configuration.
sed '/^PZ_CONFIG=/,/^source "\$PZ_CONFIG"/d' "$repo/projects/project-zomboid/lib/common.sh" > "$tmp/common.sh"
source "$tmp/common.sh"
PZ_DEPOT_ID=123
PZ_STATE_DIR="$tmp/state"
mkdir "$PZ_STATE_DIR"
a='{"gid":"1234567890123456789","download":"100"}'
b='{"gid":"1234567890123456790","download":"100"}'
c='{"gid":"1234567890123456789","download":"101"}'
d='{"gid":"1234567890123456790","download":"101"}'
gid=1234567890123456789
[[ $(pz_manifest_status "$a" "$a" "$gid") == current ]]
for next in "$b" "$c" "$d"; do
    [[ $(pz_manifest_status "$next" "$a" "$gid") == update ]]
done
for bad in '' '100' '{"gid":1234567890123456789,"download":"100"}' '{"gid":"0","download":"100"}' '{"gid":"1","download":null}' "$a $a"; do
    if pz_manifest_status "$a" "$bad" "$gid" >/dev/null 2>&1; then exit 1; fi
    if pz_manifest_status "$bad" "$a" "$gid" >/dev/null 2>&1; then exit 1; fi
done
if pz_manifest_status "$a" "$a" 999 >/dev/null 2>&1; then exit 1; fi
pz_store_manifest_state "$a" "$gid"
[[ $(cat "$PZ_STATE_DIR/server-manifest") == "$a" ]]
[[ $(stat -c %a "$PZ_STATE_DIR/server-manifest") == 600 ]]
if pz_store_manifest_state "$b" "$gid"; then exit 1; fi
[[ $(cat "$PZ_STATE_DIR/server-manifest") == "$a" ]]
cat > "$tmp/app.acf" <<'ACF'
"AppState"
{
    "InstalledDepots"
    {
        "456"
        {
            "manifest" "9876543210987654321"
        }
        "123"
        {
            "manifest" "1234567890123456789"
            "size" "999"
        }
    }
    "Other"
    {
        "123"
        {
            "manifest" "111"
        }
    }
}
ACF
[[ $(pz_parse_installed_manifest "$tmp/app.acf") == "$gid" ]]
sed 's/"1234567890123456789"/"invalid"/' "$tmp/app.acf" > "$tmp/bad.acf"
if pz_parse_installed_manifest "$tmp/bad.acf" >/dev/null; then exit 1; fi
sed '/"manifest" "1234567890123456789"/d' "$tmp/app.acf" > "$tmp/bad.acf"
if pz_parse_installed_manifest "$tmp/bad.acf" >/dev/null; then exit 1; fi
sed '$d' "$tmp/app.acf" > "$tmp/bad.acf"
if pz_parse_installed_manifest "$tmp/bad.acf" >/dev/null; then exit 1; fi
echo "Project Zomboid manifest tests passed"
