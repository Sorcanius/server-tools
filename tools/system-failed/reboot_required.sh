#!/bin/bash

export LC_ALL=C

echo "=== System ==="
echo "Hostname: $(hostname)"
echo "Virtualisierung: $(systemd-detect-virt)"
echo "Letzter Start: $(uptime -s)"
echo "Kernel: $(uname -r)"

echo
echo "=== Neustartanforderung ==="
if [ -f /run/reboot-required ]; then
    echo "Reboot required: JA"
    echo "Markierung vom: $(stat -c '%y' /run/reboot-required)"
else
    echo "Reboot required: NEIN"
fi

echo
echo "=== Auslösende Pakete und Abhängigkeiten ==="
if [ -s /run/reboot-required.pkgs ]; then
    while read -r pkg; do
        echo
        echo "--- $pkg ---"

        dpkg-query -W -f='Version: ${Version}\n' "$pkg"

        echo "Paketänderungen (dpkg):"
        zgrep -hE " (upgrade|install) ${pkg}(:[^ ]+)? " \
            /var/log/dpkg.log* 2>/dev/null | sort | tail -n 3

        echo "APT-Historie:"
        zcat -f /var/log/apt/history.log* 2>/dev/null |
            awk -v p="$pkg" '
                BEGIN { RS=""; FS="\n" }
                $0 ~ "(Upgrade|Install):.*[ ,]" p "[: ]" {
                    for (i=1;i<=NF;i++)
                        if ($i ~ /^(Start-Date|Commandline|Requested-By):/)
                            print $i
                }
            ' | tail -n 9

        echo "Direkte Abhängigkeiten:"
        apt-cache depends "$pkg"

        echo "Installierte Rückwärtsabhängigkeiten:"
        apt-cache rdepends --installed "$pkg"

        echo "Reboot-Logik des Pakets:"
        grep -n -C 2 -E 'reboot-required|notify-reboot-required' \
            "/var/lib/dpkg/info/${pkg}.postinst" 2>/dev/null

    done < <(sort -u /run/reboot-required.pkgs)
else
    echo "Keine auslösenden Pakete hinterlegt."
fi

echo
echo "=== Prozesse mit veralteten Komponenten ==="
printf '%-8s %-25s %-12s %-12s\n' \
    PID PROZESS PROGRAMM BIBLIOTHEK

count=0

for p in /proc/[0-9]*; do
    exe=$(readlink "$p/exe" 2>/dev/null)
    name=$(cat "$p/comm" 2>/dev/null)
    binary="OK"
    library="OK"

    [[ "$exe" == *" (deleted)" ]] && binary="VERALTET"

    grep -qsE '\.so[^ ]* \(deleted\)' "$p/maps" &&
        library="VERALTET"

    if [[ "$binary" == "VERALTET" ||
          "$library" == "VERALTET" ]]; then
        printf '%-8s %-25s %-12s %-12s\n' \
            "${p##*/}" "$name" "$binary" "$library"
        ((count+=1))
    fi
done

echo
echo "=== Bewertung ==="
echo "Betroffene Prozesse: $count"

if [ -f /run/reboot-required ]; then
    if (( count > 0 )); then
        echo "Neustart angefordert und technisch begründet."
    else
        echo "Neustart angefordert, aber keine alten Prozesse erkannt."
        echo "Kernel und weitere Ursachen gesondert prüfen."
    fi
elif (( count > 0 )); then
    echo "Keine Reboot-Markierung, aber alte Prozesse vorhanden."
    echo "Dienstneustarts oder Systemneustart prüfen."
else
    echo "Keine Hinweise auf einen notwendigen Neustart."
fi

echo
echo "=== Needrestart (falls installiert) ==="
if command -v needrestart >/dev/null 2>&1; then
    needrestart -b -r l
fi
