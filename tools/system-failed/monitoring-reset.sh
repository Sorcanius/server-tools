#!/usr/bin/env bash
# Manual operator override, decision 2026-12-21 (time not recorded).
# An explicit synthetic OK observation applies to one selected fault object.
# SMART reset added by decision 2026-12-24 (time not recorded).
# Interactive selection and additional isolated state resets: 2026-12-27.
# It is not a measurement, does not repair anything, and does not change config.
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C

usage() {
    cat <<'HELP'
Usage:
  sudo bash monitoring-reset.sh                 # guided menu
  bash monitoring-reset.sh --interactive
  bash monitoring-reset.sh service UNIT [active|inactive] [--apply]
  bash monitoring-reset.sh path ABSOLUTE_PATH [warning|error|critical] [--apply]
  bash monitoring-reset.sh smart DEVICE_PATH [--apply]
  bash monitoring-reset.sh raid ARRAY_NAME [--apply]
  bash monitoring-reset.sh system reboot-required [--apply]

With arguments, without --apply the proposed details are shown only.
With --apply (or explicit menu confirmation), root sends
one explicit manual OK observation for the selected local object, regardless
of its actual state or configuration. Defaults: active / warning.
No repair or configuration change. A later real fault can be reported again.
HELP
}

die() { echo "monitoring-reset: $*" >&2; exit 1; }
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)

prepare_reset() {
    if (( $# < 2 || $# > 4 )); then usage >&2; exit 2; fi
    kind=$1
    target=$2
    shift 2
    apply=false
    option=
    option_supplied=false
    if (( $# )) && [[ $1 != --apply ]]; then option=$1; option_supplied=true; shift; fi
    if (( $# )) && [[ $1 == --apply ]]; then apply=true; shift; fi
    (( $# == 0 )) || { usage >&2; exit 2; }

    case "$kind" in
        service)
            unit_pattern='^[A-Za-z0-9_.@:\\-]+\.service$'
            [[ "$target" =~ $unit_pattern && "$target" != -* ]] || die 'Invalid service unit'
            expected=${option:-active}
            case "$expected" in active) sub=running;; inactive) sub=dead;; *) die 'Invalid expected state';; esac
            service=monitoring-services
            details=$(jq -cn --arg target "$target" --arg expected "$expected" --arg sub "$sub" '
                {manual_reset:true,collection_status:"ok",interval_seconds:null,violations:[],
                 services:[{name:$target,expected:$expected,active:$expected,sub:$sub,load:"loaded",status:"ok"}]}')
            ;;
        path)
            [[ "$target" == /* && ${#target} -le 1024 && ! "$target" =~ [[:cntrl:]] ]] || die 'Invalid absolute path'
            severity=${option:-warning}
            case "$severity" in warning|error|critical) ;; *) die 'Invalid configured severity';; esac
            service=monitoring-paths
            details=$(jq -cn --arg target "$target" --arg severity "$severity" '
                {manual_reset:true,collection_status:"ok",interval_seconds:null,violations:[],
                 paths:[{path:$target,configured_severity:$severity,status:"ok",exists:true}]}')
            ;;
        smart)
            [[ "$option_supplied" == false ]] || die 'SMART reset accepts no additional option'
            # Match the configured SMART path syntax. Do not resolve aliases or
            # require the device to exist: an old target may no longer be present.
            [[ "$target" =~ ^/dev/[A-Za-z0-9_.+:/-]+$ && "$target/" != *"/../"* ]] || die 'Invalid SMART device path'
            service=monitoring-smart
            # Only assert the fields needed for health and sector recovery.
            # These values are an operator override, not actual SMART measurements.
            details=$(jq -cn --arg target "$target" '
                {manual_reset:true,collection_status:"ok",interval_seconds:null,violations:[],
                 disks:[{device:$target,status:"ok",passed:true,nvme_critical_warning:0,pending:0,uncorrectable:0}]}')
            ;;
        raid)
            [[ "$option_supplied" == false ]] || die 'RAID reset accepts no additional option'
            [[ "$target" =~ ^md[A-Za-z0-9_.-]+$ ]] || die 'Invalid Linux md array name'
            service=monitoring-raid
            details=$(jq -cn --arg target "$target" '
                {manual_reset:true,collection_status:"ok",interval_seconds:null,violations:[],
                 arrays:[{name:$target,array_state:"active",degraded:0}]}')
            ;;
        system)
            [[ "$option_supplied" == false && "$target" == reboot-required ]] || die 'Only reboot-required can be reset independently'
            service=monitoring-system
            details=$(jq -cn '
                {manual_reset:true,collection_status:"ok",interval_seconds:null,violations:[],
                 reboot_required:false}')
            ;;
        *) usage >&2; exit 2;;
    esac

    message='Manual monitoring reset (operator override; not a measurement)'
}

show_preview() {
    jq -n --arg service "$service" --arg message "$message" --argjson details "$details" \
        '{service:$service,category:"info",exit_code:0,message:$message,details:$details}'
}

publish_reset() (
    local target=$1 service=$2 message=$3 details=$4
    (( EUID == 0 )) || die 'Root required for --apply'
    runtime=/run/server-tools/locks
    [[ -d "$runtime" && ! -L "$runtime" && -f "$runtime/repository.lock" && ! -L "$runtime/repository.lock" ]] || die 'server-tools runtime unavailable'
    exec 8<>"$runtime/repository.lock" || die 'Unable to open repository lock'
    flock -s -w 10 8 || die 'Repository busy'
    [[ ! -e /var/lib/server-tools/bootstrap/checkout-incomplete && ! -L /var/lib/server-tools/bootstrap/checkout-incomplete ]] || die 'Checkout incomplete'
    job_lock="$runtime/job-$service.lock"
    [[ ! -L "$job_lock" ]] || die 'Unsafe job lock'
    exec 9>"$job_lock" || die 'Unable to open job lock'
    flock -n 9 || die 'Monitoring job already running; retry'

    unset SERVER_TOOLS_JOB_ID SERVER_TOOLS_RUN_ID SERVER_TOOLS_SCHEDULED_AT SERVER_TOOLS_JOB_INTERVAL_SECONDS SERVER_TOOLS_RUN_TELEMETRY
    source /opt/server-tools/lib/output.sh || die 'Output library unavailable'
    output_ready || die 'Output configuration unavailable or disabled'
    event=$(output_build_event info "$service" "$message" 0 "$details") || die 'Unable to build event'
    output_publish_prepared "$event" || die 'Publication failed'
    printf 'Manual monitoring reset sent for %s (%s); broker acknowledged.\n' "$target" "$service"

)

# Return one indexed value. Exact string comparisons prevent arithmetic
# interpretation of user input. EOF always cancels without publication.
choose() {
    local prompt=$1
    shift
    local answer index label
    selection=
    while :; do
        printf '%s\n' "$prompt"
        index=1
        for label in "$@"; do
            printf '  %d) %s\n' "$index" "$label"
            index=$((index + 1))
        done
        printf '  0) Zurück / Beenden\nAuswahl: '
        IFS= read -r answer || return 1
        [[ "$answer" != 0 ]] || return 1
        for ((index=1; index<=$#; index++)); do
            if [[ "$answer" == "$index" ]]; then
                selection=$index
                return 0
            fi
        done
        printf 'Ungültige Auswahl.\n'
    done
}

choose_target() {
    local kind=$1 json row target option
    local -a rows=() labels=()
    if json=$(/usr/bin/python3 -I -B "$script_dir/reset-targets.py" "$kind"); then
        mapfile -t rows < <(jq -c '.[]' <<< "$json")
        for row in "${rows[@]}"; do
            target=$(jq -r '.target' <<< "$row")
            option=$(jq -r '.option' <<< "$row")
            labels+=("$target${option:+ ($option)}")
        done
    else
        printf 'Automatische Zielauswahl nicht verfügbar; manuelle Eingabe bleibt möglich.\n'
    fi
    if (( ${#rows[@]} == 0 )); then
        printf 'Keine konfigurierten bzw. vorhandenen Ziele gefunden.\n'
    fi
    labels+=("Ziel manuell eingeben (auch entfernte Objekte)")
    choose "Welches Objekt soll zurückgesetzt werden?" "${labels[@]}" || return 1
    if (( selection <= ${#rows[@]} )); then
        row=${rows[selection-1]}
        selected_target=$(jq -r '.target' <<< "$row")
        selected_option=$(jq -r '.option' <<< "$row")
    else
        printf 'Exakter Objektname (0 = zurück): '
        IFS= read -r selected_target || return 1
        [[ -n "$selected_target" && "$selected_target" != 0 ]] || return 1
        selected_option=
        case "$kind" in
            service)
                choose "Welcher Sollzustand?" active inactive || return 1
                case "$selection" in 1) selected_option=active;; 2) selected_option=inactive;; esac
                ;;
            path)
                choose "Welche konfigurierte Fehlerstufe?" warning error critical || return 1
                case "$selection" in 1) selected_option=warning;; 2) selected_option=error;; 3) selected_option=critical;; esac
                ;;
        esac
    fi
}

interactive() {
    local selection selected_target selected_option chosen_kind answer preview service message details
    local -a args
    while :; do
        printf '\n=== Server-Tools: Monitoring zurücksetzen ===\n'
        choose "Welche Komponente?" \
            'CPU (noch kein gezielter Reset)' \
            'RAM / Swap (noch kein gezielter Reset)' \
            'Dateisystem-Auslastung (noch kein gezielter Reset)' \
            'SMART – Laufwerk' \
            'systemd – überwachter Dienst' \
            'Pfadüberwachung' \
            'Mount-Check (noch kein gezielter Reset)' \
            'Systemzustand – Neustart erforderlich' \
            'I/O (kein gezielter Reset)' \
            'Linux md-RAID – Array' \
            'Proxmox (noch kein gezielter Reset)' \
            'Proxmox Storage (noch kein gezielter Reset)' \
            'Job-Ausführung (noch kein gezielter Reset)' || return 0
        case "$selection" in
            4) chosen_kind=smart;;
            5) chosen_kind=service;;
            6) chosen_kind=path;;
            8) chosen_kind=system;;
            10) chosen_kind=raid;;
            1|2|3)
                printf 'Ein gezielter Reset ohne erfundene Messwerte benötigt eine eigene Auswertungsschnittstelle. Keine Meldung gesendet.\n'
                continue;;
            7|13)
                printf 'Ein einzelnes Objekt kann nicht sicher durch ein künstliches Job-Ergebnis zurückgesetzt werden. Keine Meldung gesendet.\n'
                continue;;
            9|11|12)
                printf 'Für diese Komponente ist kein isolierter Reset im vorhandenen Vertrag vorhanden. Keine Meldung gesendet.\n'
                continue;;
        esac
        if [[ "$chosen_kind" == system ]]; then
            choose "Welcher Systemzustand?" 'Neustart erforderlich (reboot_required)' || continue
            selected_target=reboot-required
            selected_option=
        else
            choose_target "$chosen_kind" || continue
        fi
        args=("$chosen_kind" "$selected_target")
        [[ -z "$selected_option" ]] || args+=("$selected_option")
        # Validate in a subshell so a bad manual value returns to the menu.
        if ! preview=$(/usr/bin/bash "$script_dir/monitoring-reset.sh" "${args[@]}"); then
            printf 'Ungültiges Ziel; keine Meldung gesendet.\n'
            continue
        fi
        # Publish exactly the payload the operator saw, not a second preview.
        service=$(jq -er '.service' <<< "$preview") || continue
        message=$(jq -er '.message' <<< "$preview") || continue
        details=$(jq -ec '.details' <<< "$preview") || continue
        printf '%s\n' "$preview"
        printf '\nDies bestätigt künstlich einen OK-Zustand, ohne Prüfung oder Reparatur.\n'
        printf 'Rückstellung jetzt senden? [j/N]: '
        IFS= read -r answer || return 0
        case "$answer" in
            j|J|ja|Ja|JA)
                if publish_reset "$selected_target" "$service" "$message" "$details"; then
                    :
                else
                    printf 'Rückstellung fehlgeschlagen bzw. nicht bestätigt.\n' >&2
                fi;;
            *) printf 'Abgebrochen; keine Meldung gesendet.\n';;
        esac
    done
}

if [[ ${1:-} == --help || ${1:-} == -h ]]; then usage; exit 0; fi
if (( $# == 0 )) || [[ $# == 1 && $1 == --interactive ]]; then
    interactive
    exit 0
fi
prepare_reset "$@"
if [[ "$apply" == true ]]; then
    publish_reset "$target" "$service" "$message" "$details"
else
    show_preview
fi
