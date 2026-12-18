#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
systemctl --system list-units --all --state=failed --no-pager --plain --full
