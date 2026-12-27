#!/usr/bin/env bash
set -Eeuo pipefail
umask 022
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

[[ $EUID == 0 ]] || { echo "mount-check: root required" >&2; exit 1; }
source /opt/server-tools/lib/output.sh
source /opt/server-tools/lib/monitoring-run.sh
publish_mode=scheduled
[[ "${SERVER_TOOLS_MANUAL_CHECK:-false}" != true ]] || publish_mode=manual

FSTAB=/etc/fstab
CHECK_TIMEOUT=5
REPAIR_TIMEOUT=30
RECHECK_WAIT=2
FINAL_RC=0
msg=""
REPAIRED=()
FAILED=()
MOUNTPOINTS=()
category=unknown
reason=check_failed

check_mount() {
    local mountpoint=$1
    mountpoint -q "$mountpoint" || return 1
    timeout "$CHECK_TIMEOUT" stat "$mountpoint" >/dev/null 2>&1 || return 2
    return 0
}

repair_mount() {
    local mountpoint=$1 current_rc=$2 unit
    echo "Reparaturversuch: $mountpoint"
    if (( current_rc == 1 )); then
        timeout "$REPAIR_TIMEOUT" mount "$mountpoint" >/dev/null 2>&1
        return $?
    fi
    if (( current_rc == 2 )); then
        unit=$(systemd-escape --path --suffix=mount "$mountpoint")
        systemctl reset-failed "$unit" >/dev/null 2>&1 || true
        timeout "$REPAIR_TIMEOUT" systemctl restart "$unit" >/dev/null 2>&1
        return $?
    fi
    return 1
}

# findmnt returns 1 for an empty result as well as some errors.
# Retain diagnostics instead of hiding failures inside process substitution.
if [[ ! -r "$FSTAB" ]]; then
    FINAL_RC=3
    reason=fstab_unreadable
    msg="UNKNOWN: $FSTAB nicht lesbar"
fi

if (( FINAL_RC == 0 )); then
    if targets=$(findmnt --fstab --tab-file "$FSTAB" --noheadings --raw --output TARGET,FSTYPE,OPTIONS 2>&1); then
        while read -r target fstype options; do
            [[ -n "$target" && "$target" != / ]] || continue
            if [[ "$fstype" == swap ]]; then
                printf 'Überspringe: %s (swap)\n' "$target"
                continue
            fi
            [[ "$target" != none ]] || continue
            if [[ ",$options," == *,noauto,* ]]; then
                printf 'Überspringe: %s (noauto)\n' "$target"
                continue
            fi
            # findmnt --raw escapes unsafe characters (e.g. spaces) as \xNN.
            printf -v target '%b' "$target"
            MOUNTPOINTS+=("$target")
        done <<< "$targets"
    else
        findmnt_rc=$?
        if (( findmnt_rc != 1 )) || [[ -n "$targets" ]] || grep -qE '^[[:space:]]*[^#[:space:]]' "$FSTAB"; then
            FINAL_RC=3
            reason=fstab_read_failed
            msg="UNKNOWN: $FSTAB konnte nicht ausgewertet werden"
            echo "$targets" >&2
        fi
    fi
fi

if (( FINAL_RC != 0 )); then
    category=unknown
elif (( ${#MOUNTPOINTS[@]} == 0 )); then
    category=info
    reason=no_mountpoints
    msg="OK: Keine zu prüfenden Mountpoints konfiguriert"
else
    for MOUNTPOINT in "${MOUNTPOINTS[@]}"; do
        echo "Prüfe: $MOUNTPOINT"
        set +e
        check_mount "$MOUNTPOINT"
        RC=$?
        set -e
        if (( RC == 0 )); then
            echo "  OK"
            continue
        fi
        (( RC == 1 )) && echo "  FEHLER: nicht gemountet" || echo "  FEHLER: Mount hängt oder ist nicht erreichbar"
        if [[ "$publish_mode" == manual ]]; then
            FAILED+=("$MOUNTPOINT")
            if (( RC > FINAL_RC )); then FINAL_RC=$RC; fi
            continue
        fi
        set +e
        repair_mount "$MOUNTPOINT" "$RC"
        set -e
        sleep "$RECHECK_WAIT"
        set +e
        check_mount "$MOUNTPOINT"
        AFTER_RC=$?
        set -e
        if (( AFTER_RC == 0 )); then
            echo "  OK: Reparatur erfolgreich"
            REPAIRED+=("$MOUNTPOINT")
        else
            echo "  CRITICAL: Reparatur fehlgeschlagen"
            FAILED+=("$MOUNTPOINT")
            if (( AFTER_RC > FINAL_RC )); then FINAL_RC=$AFTER_RC; fi
        fi
    done

    if (( ${#FAILED[@]} == 0 )); then
        FINAL_RC=0
        if (( ${#REPAIRED[@]} == 0 )); then
            category=success
            reason=all_reachable
            msg="OK: Alle Mountpoints gemountet und erreichbar"
        else
            category=warning
            reason=mountpoints_repaired
            REPAIRED_TEXT=$(IFS=', '; echo "${REPAIRED[*]}")
            msg="OK: Mountpoints repariert: $REPAIRED_TEXT"
        fi
    else
        category=error
        reason=mountpoints_failed
        FAILED_TEXT=$(IFS=', '; echo "${FAILED[*]}")
        case "$FINAL_RC" in
            1) msg="CRITICAL: Mountpoints nicht gemountet: $FAILED_TEXT" ;;
            2) msg="CRITICAL: Mountpoints hängen oder sind nicht erreichbar: $FAILED_TEXT" ;;
            *) FINAL_RC=3; msg="UNKNOWN: Fehler bei Mountpoints: $FAILED_TEXT" ;;
        esac
    fi
fi

echo "$msg"
repaired_json=$(printf '%s\n' "${REPAIRED[@]:-}" | jq -Rsc 'split("\n")|map(select(length>0))')
failed_json=$(printf '%s\n' "${FAILED[@]:-}" | jq -Rsc 'split("\n")|map(select(length>0))')
details=$(jq -cn --argjson repaired "$repaired_json" --argjson failed "$failed_json" --argjson legacy_status "$FINAL_RC" --argjson checked "${#MOUNTPOINTS[@]}" --arg reason "$reason" '{repaired:$repaired,failed:$failed,legacy_status:$legacy_status,checked:$checked,reason:$reason}')

if [[ "$publish_mode" == manual ]]; then
    output_ready || { echo "mount-check: output unavailable" >&2; exit 1; }
fi
monitoring_publish "$publish_mode" "$category" "mount-check" "$msg" "$FINAL_RC" "$details"
exit "$FINAL_RC"
