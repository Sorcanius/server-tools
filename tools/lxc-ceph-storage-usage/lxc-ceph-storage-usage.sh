#!/bin/bash
# Compare local running LXC root filesystem usage with Ceph RBD allocation.
# Read-only; no TRIM. Usage: bash lxc-ceph-storage-usage.sh [pool]
set -uo pipefail
export LC_ALL=C
POOL="${1:-ServerCluster}"
for cmd in pct rbd jq awk sort; do
    command -v "$cmd" >/dev/null || { echo "Missing command: $cmd" >&2; exit 1; }
done
RESULT=$(mktemp) || exit 1
trap 'rm -f "$RESULT"' EXIT
LIST=$(pct list) || exit 1
while read -r CTID STATUS REST; do
    [[ "$CTID" =~ ^[0-9]+$ ]] || continue
    if [[ "$STATUS" != running ]]; then
        echo "Skip $CTID: stopped" >&2
        continue
    fi
    CONFIG=$(pct config "$CTID") || continue
    ROOTFS=$(awk '/^rootfs:/ {print $2}' <<< "$CONFIG")
    VOLUME=${ROOTFS%%,*}
    IMAGE=${VOLUME#*:}
    STORAGE=${VOLUME%%:*}
    # Resolve storage ID to its configured RBD pool; reject other storage types.
    STORAGE_POOL=$(awk -v id="$STORAGE" '
        /^[^[:space:]]/ { active=($1=="rbd:" && $2==id) }
        active && $1=="pool" { print $2; exit }
    ' /etc/pve/storage.cfg)
    if [[ -z "$IMAGE" || "$STORAGE_POOL" != "$POOL" ]]; then
        echo "Skip $CTID: rootfs not in selected RBD pool" >&2
        continue
    fi
    echo "Checking LXC $CTID ..." >&2
    FS_USED=$(pct exec "$CTID" -- df -B1 --output=used / | awk 'END {print $1}') || continue
    RBD_JSON=$(rbd du "$POOL/$IMAGE" --format json) || continue
    RBD_USED=$(jq -er '[.images[] | select(.snapshot == null) | .used_size] | add' <<< "$RBD_JSON") || continue
    RBD_SIZE=$(jq -er '[.images[] | select(.snapshot == null) | .provisioned_size] | add' <<< "$RBD_JSON") || continue
    if ! [[ "$FS_USED" =~ ^[0-9]+$ && "$RBD_USED" =~ ^[0-9]+$ && "$RBD_SIZE" =~ ^[0-9]+$ ]]; then
        echo "Skip $CTID: invalid measurement" >&2
        continue
    fi
    NAME=$(sed -n 's/^hostname: //p' <<< "$CONFIG")
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$CTID" "$NAME" "$RBD_SIZE" "$FS_USED" "$RBD_USED" "$((RBD_USED-FS_USED))" >> "$RESULT"
done <<< "$LIST"
if [[ ! -s "$RESULT" ]]; then
    echo "No successful measurements." >&2
    exit 1
fi
printf '%-6s %-26s %12s %12s %12s %12s %12s\n' CTID Hostname 'Disk GiB' 'FS GiB' 'RBD GiB' 'Diff GiB' 'Diff %'
sort -t $'\t' -k6,6nr "$RESULT" | awk -F '\t' '
BEGIN { gib=1073741824 }
{
    pct=($4>0) ? sprintf("%+.2f%%",($5/$4-1)*100) : "n/a"
    printf "%-6s %-26s %12.2f %12.2f %12.2f %+12.2f %12s\n",$1,$2,$3/gib,$4/gib,$5/gib,$6/gib,pct
    a+=$3; b+=$4; c+=$5; d+=$6
}
END {
    for(i=0;i<110;i++) printf "-"
    printf "\n"
    pct=(b>0) ? sprintf("%+.2f%%",(c/b-1)*100) : "n/a"
    printf "%-6s %-26s %12.2f %12.2f %12.2f %+12.2f %12s\n","","GESAMT",a/gib,b/gib,c/gib,d/gib,pct
    printf "\nEstimated net raw difference at replication size=3: %+.2f GiB\n",d/gib*3
}'
# Snapshot usage is excluded; differences include metadata and are not
# necessarily fully reclaimable by TRIM. Only local running rootfs volumes.
