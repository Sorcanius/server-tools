#!/usr/bin/env bash
# Install only the framework-owned rule; leave other logrotate rules untouched.
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ $EUID == 0 ]] || exit 1
source_file=/opt/server-tools/config/logrotate.conf
target=/etc/logrotate.d/server-tools
for dir in /etc /etc/logrotate.d; do
    [[ -d "$dir" && ! -L "$dir" && $(stat -c %u "$dir") == 0 ]] || exit 1
    mode=$(stat -c %a "$dir")
    (( (8#$mode & 0022) == 0 )) || exit 1
done
if [[ -e "$target" || -L "$target" ]]; then
    [[ -f "$target" && ! -L "$target" && $(stat -c '%u:%h' "$target") == 0:1 ]] || exit 1
    grep -Fxq '# Managed by server-tools. Changes belong in the repository.' "$target" || {
        echo 'server-tools logrotate: existing unmanaged rule; manual review required' >&2
        exit 1
    }
    if cmp -s "$source_file" "$target" && [[ $(stat -c '%u:%g:%a' "$target") == 0:0:600 ]]; then exit 0; fi
fi
# Validate the candidate without rotating logs or writing a state file.
tmp=$(mktemp /etc/logrotate.d/.server-tools.XXXXXX)
trap 'rm -f -- "$tmp"' EXIT
install -o root -g root -m 600 "$source_file" "$tmp"
/usr/sbin/logrotate --debug --state /dev/null "$tmp" >/dev/null 2>&1 || {
    echo 'server-tools logrotate: candidate validation failed' >&2
    exit 1
}
mv -fT -- "$tmp" "$target"
echo 'server-tools logrotate: rule installed'
