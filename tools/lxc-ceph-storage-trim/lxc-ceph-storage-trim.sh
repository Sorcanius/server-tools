#!/bin/bash
# Reclaim unused root filesystem blocks of one running Ceph-backed LXC.
# Usage: bash lxc-ceph-storage-trim.sh CTID
set -euo pipefail
export LC_ALL=C

if [[ $# != 1 || ! "$1" =~ ^[0-9]+$ ]]; then
    echo "Usage: $0 CTID" >&2
    exit 2
fi
CTID="$1"
if (( EUID != 0 )); then
    echo "Run as root on the Proxmox node hosting the container." >&2
    exit 1
fi
for cmd in pct rbd jq awk; do
    command -v "$cmd" >/dev/null || { echo "Missing command: $cmd" >&2; exit 1; }
done
CONFIG=$(pct config "$CTID")
[[ "$(pct status "$CTID")" == "status: running" ]] || {
    echo "Container must be running on this node." >&2
    exit 1
}
ROOTFS=$(awk '/^rootfs:/ {print $2}' <<< "$CONFIG")
VOLUME=${ROOTFS%%,*}
STORAGE=${VOLUME%%:*}
IMAGE=${VOLUME#*:}
POOL=$(awk -v id="$STORAGE" '
    /^[^[:space:]]/ { active=($1=="rbd:" && $2==id) }
    active && $1=="pool" { print $2; exit }
' /etc/pve/storage.cfg)
[[ -n "$POOL" && -n "$IMAGE" && "$VOLUME" == *:* ]] || {
    echo "Root filesystem is not on a configured RBD pool." >&2
    exit 1
}
# This tool supports the default local Ceph configuration, without RBD namespaces.
if awk -v id="$STORAGE" '
    /^[^[:space:]]/ { active=($1=="rbd:" && $2==id) }
    active && ($1=="namespace" || $1=="monhost" || $1=="username") { found=1 }
    END { exit !found }
' /etc/pve/storage.cfg; then
    echo "Custom Ceph connection or namespace detected; refusing ambiguous RBD lookup." >&2
    exit 1
fi
usage_bytes() {
    rbd du "$POOL/$IMAGE" --format json |
        jq -er '[.images[] | select(.snapshot == null) | .used_size] | add | select(type=="number")'
}
BEFORE=$(usage_bytes)
echo "Container: $CTID ($(sed -n 's/^hostname: //p' <<< "$CONFIG"))"
echo "Root volume: $POOL/$IMAGE"
awk -v b="$BEFORE" 'BEGIN {printf "RBD before: %.2f GiB\n", b/1073741824}'
echo "Only the root filesystem will be trimmed."
read -r -p "Execute TRIM on LXC $CTID? [y/N] " ANSWER
[[ "$ANSWER" == y || "$ANSWER" == Y ]] || { echo "Cancelled."; exit 0; }
# Proxmox's host-side trim works for unprivileged containers as well.
# Skip additional mount points to avoid touching other volumes.
pct fstrim "$CTID" --ignore-mountpoints 1
AFTER=$(usage_bytes)
FS_USED=$(pct exec "$CTID" -- df -B1 --output=used / | awk 'END {print $1}')
awk -v b="$BEFORE" -v a="$AFTER" -v fs="$FS_USED" '
BEGIN {
    g=1073741824
    printf "RBD before:       %10.2f GiB\n", b/g
    printf "RBD after:        %10.2f GiB\n", a/g
    printf "Net reclaimed:    %+10.2f GiB\n", (b-a)/g
    printf "Filesystem used:  %10.2f GiB\n", fs/g
    printf "Remaining diff:   %+10.2f GiB\n", (a-fs)/g
    if(fs>0) printf "Remaining diff:   %+10.2f %%\n", (a/fs-1)*100
}'
echo "Snapshot-held blocks, metadata and concurrent writes can affect the result."
