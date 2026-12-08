#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
source /opt/server-tools/lib/monitoring-run.sh
monitoring_run filesystem
