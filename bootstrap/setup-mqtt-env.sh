#!/usr/bin/env bash
set -Eeuo pipefail
[[ $EUID == 0 ]] || { echo "Root required" >&2; exit 1; }
exec /usr/bin/python3 -I /opt/server-tools/bootstrap/sync-env.py mqtt.env
