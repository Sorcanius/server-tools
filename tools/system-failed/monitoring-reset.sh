#!/usr/bin/env bash
# Manual operator override, decision 2026-12-21 (time not recorded).
# An explicit synthetic OK observation applies to one selected fault object.
# SMART reset added by decision 2026-12-24 (time not recorded).
# Interactive selection and additional isolated state resets: 2026-12-27.
# Additional manual checks: real observations, no repairs in diagnostic jobs.
# Registered one-shot job execution extended 2027-01-01 (time not recorded).
set -Eeuo pipefail
umask 077
# Increment the script version with each functional change.
readonly RESETTER_VERSION='1.2.0'
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C

usage() {
    cat <<'HELP'
Usage:
  sudo bash monitoring-reset.sh                 # guided menu
  bash monitoring-reset.sh --interactive
  bash monitoring-reset.sh --version
  bash monitoring-reset.sh service UNIT [active|inactive] [--apply]
  bash monitoring-reset.sh path ABSOLUTE_PATH [warning|error|critical] [--apply]
  bash monitoring-reset.sh smart DEVICE_PATH [--apply]
  bash monitoring-reset.sh raid ARRAY_NAME [--apply]
  bash monitoring-reset.sh system reboot-required [--apply]
  sudo bash monitoring-reset.sh reboot-diagnosis
  sudo bash monitoring-reset.sh check JOB_ID [--apply]
  sudo bash monitoring-reset.sh job JOB_ID [--apply]
  sudo bash monitoring-reset.sh mount-check [--apply]

With arguments, without --apply the proposed details are shown only.
With --apply (or explicit menu confirmation), root sends
one explicit manual OK observation for the selected local object, regardless
of its actual state or configuration. Defaults: active / warning.
The check command runs a real registered job once with lifecycle telemetry,
without changing its scheduler activation or schedule. Diagnostic jobs, including
mount-check, retain their non-repairing mode. Other jobs run their real workload
and may change the system (e.g. install/remove packages or restart services).
Use --apply only if the actual workload is intended.
The job command publishes an explicit technical failure reset for a registered
job, without executing it or asserting a successful run. Root is required to
read the job inventory.
The reboot-diagnosis command only displays local evidence; no MQTT publication.
Reset commands do not repair or change configuration. A later real fault can be reported again.
HELP
}

die() { echo "monitoring-reset: $*" >&2; exit 1; }
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)

# Include disabled jobs; validate via the trusted scheduler configuration.
job_inventory() {
    (( EUID == 0 )) || die 'Root required to read registered jobs'
    /usr/bin/python3 -I -B -S /opt/server-tools/scheduler/configuration.py read-job-inventory
}

registered_job() {
    local job=$1 inventory
    [[ "$job" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ && ${#job} -le 128 ]] || return 1
    inventory=$(job_inventory) || return 1
    jq -e --arg job "$job" 'type=="object" and has($job)' <<< "$inventory" >/dev/null
}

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
        job)
            [[ "$option_supplied" == false ]] || die 'Job reset accepts no additional option'
            registered_job "$target" || die 'Unknown or unavailable job'
            service=job-run
            details=$(jq -cn --arg target "$target" '
                {manual_reset:true,job_id:$target,run_status:"manual_reset",reason:"operator-override"}')
            message='Manual job failure reset (operator override; not a job run)'
            return 0
            ;;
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
    if [[ "$service" == job-run ]]; then
        registered_job "$target" || die 'Job registration changed; retry'
        job_lock="$runtime/job-$target.lock"
    else
        job_lock="$runtime/job-$service.lock"
    fi
    [[ ! -L "$job_lock" ]] || die 'Unsafe job lock'
    exec 9>"$job_lock" || die 'Unable to open job lock'
    flock -n 9 || die 'Job already running; retry'

    unset SERVER_TOOLS_JOB_ID SERVER_TOOLS_RUN_ID SERVER_TOOLS_SCHEDULED_AT SERVER_TOOLS_JOB_INTERVAL_SECONDS SERVER_TOOLS_RUN_TELEMETRY
    source /opt/server-tools/lib/output.sh || die 'Output library unavailable'
    output_ready || die 'Output configuration unavailable or disabled'
    event=$(output_build_event info "$service" "$message" 0 "$details") || die 'Unable to build event'
    output_publish_prepared "$event" || die 'Publication failed'
    printf 'Manual monitoring reset sent for %s (%s); broker acknowledged.\n' "$target" "$service"

)


# Only these jobs have a known non-repairing diagnostic contract.
# All other registered jobs are explicitly marked as potentially modifying.
CHECK_JOBS=(monitoring-cpu monitoring-memory monitoring-filesystem monitoring-io
    monitoring-proxmox monitoring-proxmox-storage mount-check monitoring-services
    monitoring-paths monitoring-smart monitoring-system monitoring-raid
    monitoring-inventory heartbeat)

diagnostic_job() {
    local candidate
    for candidate in "${CHECK_JOBS[@]}"; do
        [[ "$1" != "$candidate" ]] || return 0
    done
    return 1
}

# Preserve familiar diagnostic menu order, append other registered jobs.
check_menu_jobs() {
    local inventory candidate
    inventory=$(job_inventory) || return 1
    for candidate in "${CHECK_JOBS[@]}"; do
        if jq -e --arg job "$candidate" 'has($job)' <<< "$inventory" >/dev/null; then
            printf '%s\n' "$candidate"
        fi
    done
    while IFS= read -r candidate; do
        if ! diagnostic_job "$candidate"; then printf '%s\n' "$candidate"; fi
    done < <(jq -r 'keys[]' <<< "$inventory")
}

check_plan() {
    local job=$1 plan inventory diagnostic=false
    [[ "$job" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ && ${#job} -le 128 ]] || { echo "monitoring-reset: invalid job ID" >&2; return 2; }
    (( EUID == 0 )) || { echo "monitoring-reset: root required to read effective job settings" >&2; return 1; }
    inventory=$(job_inventory) || return 1
    diagnostic_job "$job" && diagnostic=true
    plan=$(/usr/bin/python3 -I -B -S /opt/server-tools/scheduler/configuration.py read) || return 1
    # Script identity comes exclusively from the validated registered inventory.
    # A disabled job remains eligible for an explicitly requested one-shot run.
    jq -ce --arg job "$job" --argjson inventory "$inventory" --argjson diagnostic "$diagnostic" '
        $inventory[$job] as $entry
        | .jobs[$job+".user"] as $user | .jobs[$job+".timeout"] as $timeout
        | .jobs[$job+".expected_duration_s"] as $expected
        | .activation_reasons[$job] as $reason
        | (.launch_tokens|has($job)) as $enabled
        | if ($entry|type) == "object" and ($entry.script|type) == "string"
             and ($entry.script|startswith("/opt/server-tools/"))
             and ($user|type) == "string" and ($timeout|type) == "string"
             and ($expected|type) == "string" and ($reason|type) == "string"
             and $entry.activation_reason == $reason and $entry.enabled == $enabled
          then {action:"run_check",job_id:$job,script:$entry.script,
                user:$user,timeout_s:($timeout|tonumber),enabled:$enabled,
                activation_reason:$reason,run_telemetry:true,
                execution_mode:(if $diagnostic then "diagnostic" else "registered_workload" end),
                repairs_allowed:($diagnostic|not),
                expected_duration_s:(if $expected=="null" then null else ($expected|tonumber) end),
                monitoring_profile:.monitoring_profile,
                failed_units:(if $job=="monitoring-system" then
                    (.jobs[$job+".failed_units"]|ascii_downcase|IN("true","yes","on","enabled","1"))
                    else true end)}
          else error("Registered job unavailable or settings changed") end
    ' <<< "$plan"
}

run_check() (
    local job=$1 preview=$2 current user timeout script expected diagnostic failed_units monitoring_profile run_id slot rc runtime=/run/server-tools/locks
    (( EUID == 0 )) || die 'Root required for --apply'
    [[ -d "$runtime" && ! -L "$runtime" && -f "$runtime/repository.lock" && ! -L "$runtime/repository.lock" ]] || die 'server-tools runtime unavailable'
    exec 8<>"$runtime/repository.lock" || die 'Unable to open repository lock'
    flock -s -w 10 8 || die 'Repository busy'
    [[ ! -e /var/lib/server-tools/bootstrap/checkout-incomplete && ! -L /var/lib/server-tools/bootstrap/checkout-incomplete ]] || die 'Checkout incomplete'
    current=$(check_plan "$job") || die 'Unable to validate check plan'
    [[ "$current" == "$preview" ]] || die 'Check settings changed; retry with new preview'
    user=$(jq -er '.user' <<< "$current") || die 'Check user unavailable'
    timeout=$(jq -er '.timeout_s' <<< "$current") || die 'Check timeout unavailable'
    script=$(jq -er '.script' <<< "$current") || die 'Job script unavailable'
    expected=$(jq -r '.expected_duration_s' <<< "$current") || die 'Job duration unavailable'
    diagnostic=$(jq -r '.execution_mode' <<< "$current")
    if [[ "$diagnostic" != diagnostic ]]; then
        printf 'Echte Job-Ausführung: Systemänderungen gemäß Jobfunktion möglich.\n' >&2
    fi
    failed_units=$(jq -r '.failed_units' <<< "$current") || die 'Check settings unavailable'
    monitoring_profile=$(jq -er '.monitoring_profile | select(IN("disabled","enabled","lxc","proxmox"))' <<< "$current") || die 'Check profile unavailable'
    slot=$(date +%s) || die 'Unable to read current time'
    IFS= read -r run_id < /proc/sys/kernel/random/uuid || die 'Unable to create run ID'
    # Existing runner locks, timeout, real run ID and lifecycle reporting.
    # No scheduler token or cron interval: intentional immediate manual run.
    if /usr/bin/bash /opt/server-tools/scheduler/run-job.sh "$job" \
        "$script" "$user" "$timeout" null 0 "" "$slot" "$run_id" true "$expected" "" true "$failed_units" "$monitoring_profile"; then
        printf 'Job %s erfolgreich ausgeführt; Lifecycle-Abschluss bestätigt. Fachlichen Zustand und Meldungen im Monitoring prüfen.\n' "$job"
    else
        rc=$?
        printf 'Prüflauf %s fehlgeschlagen, übersprungen oder Zustellung nicht bestätigt (Exit-Code %s).\n' "$job" "$rc" >&2
        exit "$rc"
    fi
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

# Local read-only reboot diagnosis (decision 2026-12-30).
reboot_diagnosis() {
    local marker=/run/reboot-required packages=/run/reboot-required.pkgs
    local kernel
    printf '\n=== Neustart-Diagnose ===\n'
    if [[ -e "$marker" ]]; then
        printf 'Server-Tools: reboot_required=true (Datei %s vorhanden)\n' "$marker"
        stat -c 'Letzte Änderung: %y' -- "$marker" || true
        cat -- "$marker" || true
    else
        printf 'Server-Tools: reboot_required=false (Datei %s fehlt)\n' "$marker"
    fi
    printf '\nAnfordernde Pakete:\n'
    if [[ -r "$packages" && -s "$packages" ]]; then
        sort -u -- "$packages" || true
    else
        printf 'Keine Paketliste verfügbar; genauer Auslöser nicht dokumentiert.\n'
    fi
    printf '\nLaufender Kernel: '
    uname -r
    if command -v systemd-detect-virt >/dev/null && systemd-detect-virt --container --quiet; then
        printf 'Container: laufender Kernel gehört zum Host.\n'
    else
        kernel=$(find /boot -maxdepth 1 -name 'vmlinuz-*' -printf '%f\n' 2>/dev/null | sort -V | tail -n 1) || kernel=
        printf 'Neuester Kernel laut /boot (Versionssortierung): %s\n' "${kernel:-nicht ermittelbar}"
    fi
    if command -v needrestart >/dev/null; then
        printf '\nneedrestart (nur Liste, keine Neustarts):\n'
        if ! NEEDRESTART_MODE=l timeout 60s needrestart -b -r l; then
            printf 'needrestart nicht vollständig ausführbar.\n' >&2
        fi
    else
        printf '\nneedrestart nicht installiert.\n'
    fi
    printf '\nKeine Rückstellung oder Neustarts ausgeführt.\n'
}

interactive() {
    local selection selected_target selected_option chosen_kind answer preview service message details check_job
    local -a args available_checks
    local available
    while :; do
        printf '\n=== Server-Tools: Monitoring zurücksetzen ===\n'
        choose "Welche Komponente?" \
            'CPU – echte Prüfung' \
            'RAM / Swap – echte Prüfung' \
            'Dateisystem-Auslastung – echte Prüfung' \
            'SMART – Laufwerk' \
            'systemd – überwachter Dienst' \
            'Pfadüberwachung' \
            'Mount-Check – Prüfung ohne Reparatur' \
            'Systemzustand – Neustart erforderlich' \
            'I/O – echte Prüfung' \
            'Linux md-RAID – Array' \
            'Proxmox – echte Prüfung' \
            'Proxmox Storage – echte Prüfung' \
            'Job-Ausführung – registrierten Job auswählen' \
            'Job-Ausführungsfehler – manuell zurücksetzen' || return 0
        check_job=
        case "$selection" in
            4) chosen_kind=smart;;
            5) chosen_kind=service;;
            6) chosen_kind=path;;
            8) chosen_kind=system;;
            10) chosen_kind=raid;;
            1) check_job=monitoring-cpu;;
            2) check_job=monitoring-memory;;
            3) check_job=monitoring-filesystem;;
            7) check_job=mount-check;;
            9) check_job=monitoring-io;;
            11) check_job=monitoring-proxmox;;
            12) check_job=monitoring-proxmox-storage;;
            13)
                if ! available=$(check_menu_jobs) || [[ -z "$available" ]]; then
                    printf 'Job-Inventur nicht verfügbar; keine Ausführung.\n'
                    continue
                fi
                mapfile -t available_checks <<< "$available"
                choose "Welcher Job soll einmalig ausgeführt werden?" "${available_checks[@]}" || continue
                check_job=${available_checks[selection-1]};;
            14) chosen_kind=job;;
        esac
        if [[ -n "$check_job" ]]; then
            if ! preview=$(check_plan "$check_job"); then
                printf 'Prüfjob nicht verfügbar; keine Ausführung.\n'
                continue
            fi
            jq . <<< "$preview" || continue
            if jq -e '.execution_mode=="diagnostic"' <<< "$preview" >/dev/null; then
                printf '\nEchte einmalige Prüfung, ohne Reparatur oder Änderung des Zeitplans.\n'
            else
                printf '\nEchte einmalige Job-Ausführung; Systemänderungen (z. B. Paketupdates oder Dienstneustarts) möglich. Zeitplan bleibt unverändert.\n'
            fi
            printf 'Jetzt ausführen? [j/N]: '
            IFS= read -r answer || return 0
            case "$answer" in
                j|J|ja|Ja|JA) run_check "$check_job" "$preview" || true;;
                *) printf 'Abgebrochen; keine Ausführung.\n';;
            esac
            continue
        fi
        if [[ "$chosen_kind" == job ]]; then
            local inventory
            local -a registered=()
            if ! inventory=$(job_inventory); then
                printf 'Job-Inventur nicht verfügbar; keine Rückstellung.\n'
                continue
            fi
            mapfile -t registered < <(jq -r 'keys[]' <<< "$inventory")
            (( ${#registered[@]} > 0 )) || continue
            choose "Welcher Job-Ausführungsfehler soll zurückgesetzt werden?" "${registered[@]}" || continue
            selected_target=${registered[selection-1]}
            selected_option=
        elif [[ "$chosen_kind" == system ]]; then
            choose "Welcher Systemzustand?" 'Neustart erforderlich – Ursache prüfen' 'Neustart erforderlich – Monitoring zurücksetzen' || continue
            if [[ "$selection" == 1 ]]; then
                reboot_diagnosis
                continue
            fi
            selected_target=reboot-required
            selected_option=
        else
            choose_target "$chosen_kind" || continue
        fi
        args=("$chosen_kind" "$selected_target")
        [[ -z "$selected_option" ]] || args+=("$selected_option")
        # Validate in a subshell so a bad manual value returns to the menu.
        if ! preview=$(prepare_reset "${args[@]}" && show_preview); then
            printf 'Ungültiges Ziel; keine Meldung gesendet.\n'
            continue
        fi
        # Publish exactly the payload the operator saw, not a second preview.
        service=$(jq -er '.service' <<< "$preview") || continue
        message=$(jq -er '.message' <<< "$preview") || continue
        details=$(jq -ec '.details' <<< "$preview") || continue
        printf '%s\n' "$preview"
        if [[ "$chosen_kind" == job ]]; then
            printf '\nNur den technischen Jobfehler zurücksetzen; keine Ausführung, kein erfolgreicher Lauf, keine Änderung der Meldepflicht.\n'
        else
            printf '\nDies bestätigt künstlich einen OK-Zustand, ohne Prüfung oder Reparatur.\n'
        fi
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

# Keep stdout machine-readable for JSON previews and internal calls.
if [[ $# == 1 && $1 == --version ]]; then
    printf '%s\n' "$RESETTER_VERSION"
    exit 0
fi
printf 'Server-Tools Monitoring-Resetter – Version %s\n' "$RESETTER_VERSION" >&2
if [[ ${1:-} == --help || ${1:-} == -h ]]; then usage; exit 0; fi
if (( $# == 0 )) || [[ $# == 1 && $1 == --interactive ]]; then
    interactive
    exit 0
fi
if [[ $1 == reboot-diagnosis ]]; then
    (( $# == 1 )) || { usage >&2; exit 2; }
    reboot_diagnosis
    exit 0
fi
if [[ $1 == mount-check ]]; then
    shift
    set -- check mount-check "$@"
fi
if [[ $1 == check ]]; then
    (( $# == 2 || $# == 3 )) || { usage >&2; exit 2; }
    [[ $# == 2 || $3 == --apply ]] || { usage >&2; exit 2; }
    check_job=$2
    preview=$(check_plan "$check_job") || exit $?
    if (( $# == 3 )); then
        run_check "$check_job" "$preview"
    else
        jq . <<< "$preview"
    fi
    exit $?
fi
prepare_reset "$@"
if [[ "$apply" == true ]]; then
    publish_reset "$target" "$service" "$message" "$details"
else
    show_preview
fi
