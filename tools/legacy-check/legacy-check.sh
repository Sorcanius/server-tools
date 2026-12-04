#!/usr/bin/env bash
set -Eeuo pipefail
[[ $EUID == 0 ]] || { echo "legacy-check: root required" >&2; exit 2; }
exec /usr/bin/python3 -I -B /opt/server-tools/tools/legacy-check/legacy-check.py "$@"
