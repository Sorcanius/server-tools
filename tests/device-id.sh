#!/usr/bin/env bash
# Offline, temporary directories only; root is needed for ownership checks.
set -Eeuo pipefail
repo=$(cd -- "$(dirname -- "$BASH_SOURCE")/.." && pwd)
source "$repo/lib/device-id.sh"
if (( EUID != 0 )); then
    echo 'SKIP: device identity initialization test requires root'
    exit 0
fi
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
mkdir "$root/config" "$root/state" "$root/config2" "$root/state2"
config="$root/config"
state="$root/state"
original="$config/device-id"
copy="$state/public/device-id"
_device_id_init "$config" "$state"
first=$(_device_id_read "$original")
_device_id_valid "$first"
[[ $(stat -c '%u:%g:%a:%h' "$original") == 0:0:600:1 ]]
[[ $(stat -c '%u:%g:%a:%h' "$copy") == 0:0:644:1 ]]
cmp -s "$original" "$copy"
inode=$(stat -c %i "$original")
_device_id_init "$config" "$state"
[[ $(_device_id_read "$original") == "$first" && $(stat -c %i "$original") == "$inode" ]]
echo 'OK generation and idempotence'
rm -f -- "$copy"
_device_id_init "$config" "$state"
cmp -s "$original" "$copy"
printf 'corrupt\n' > "$copy"
_device_id_init "$config" "$state"
cmp -s "$original" "$copy"
echo 'OK repair of public copy'
_device_id_init "$root/config2" "$root/state2"
[[ $(_device_id_read "$root/config2/device-id") != "$first" ]]
echo 'OK independent installations'
mv -- "$original" "$root/original"
if _device_id_init "$config" "$state"; then exit 1; fi
[[ ! -e "$original" ]]
mv -- "$root/original" "$original"
printf 'invalid\n' > "$original"
if _device_id_init "$config" "$state"; then exit 1; fi
[[ $(cat "$original") == invalid ]]
printf '%s\n' "$first" > "$original"
chmod 644 "$original"
if _device_id_init "$config" "$state"; then exit 1; fi
chmod 600 "$original"
rm -f -- "$copy"
ln -s "$original" "$copy"
if _device_id_init "$config" "$state"; then exit 1; fi
[[ -L "$copy" ]]
[[ $(_device_id_read "$original") == "$first" ]]
rm -f -- "$copy"
_device_id_init "$config" "$state"
cmp -s "$original" "$copy"
echo 'OK missing original, invalid identity, unsafe mode and symlink rejected'
_device_id_init "$config" "$state" regenerate
rotated=$(_device_id_read "$original")
[[ "$rotated" != "$first" ]]
cmp -s "$original" "$copy"
_device_id_init "$config" "$state"
[[ $(_device_id_read "$original") == "$rotated" ]]
echo 'OK explicit regeneration and stable subsequent initialization'
echo 'All device identity tests passed (temporary directories only).'
