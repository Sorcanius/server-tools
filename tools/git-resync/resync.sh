#!/bin/bash
bash /opt/server-tools/bootstrap/manage-server-tools.sh sync
bash /opt/server-tools/bootstrap/manage-server-tools.sh launcher-update
bash /opt/server-tools/bootstrap/manage-server-tools.sh status
