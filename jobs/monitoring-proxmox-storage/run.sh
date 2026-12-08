#!/usr/bin/env bash
set -Eeuo pipefail
[[ $EUID == 0 ]] || exit 1
exec /usr/bin/bash /opt/server-tools/jobs/monitoring-proxmox/run.sh storage
