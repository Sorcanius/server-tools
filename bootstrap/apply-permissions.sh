#!/usr/bin/env bash
set -Eeuo pipefail

[[ $EUID == 0 ]] || { echo "server-tools permissions: root required" >&2; exit 1; }
exec /usr/bin/python3 -I -B /opt/server-tools/bootstrap/apply-permissions.py
