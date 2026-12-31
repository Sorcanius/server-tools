# monitoring-system

Überwacht systemweite systemd-Fehler, Neustartbedarf, Uptime und (wo anwendbar) Zeitsynchronisation. Ergänzt die gezielte Dienstüberwachung, ohne Maßnahmen am System vorzunehmen.

## Betrieb und Aktivierung

| Einstellung | Zentraler Standard |
| --- | --- |
| Gruppe | `monitoring` |
| Cron-Zeitplan | `2-59/5 * * * *` |
| Ausführungsbenutzer | `server-tools` |
| Timeout | 15 s |
| Random-Delay (Fallback) | 0 s |
| Job-Run-Telemetrie | `false` |

Aktivierung und lokale Zeitplan-/Job-Overrides: [Job-Betrieb](../README.md#betrieb-und-konfiguration). Die tatsächliche Startzeit kann durch die automatische Startverzögerung abweichen. Die wirksamen Profilregeln stehen unter [Monitoring](../../docs/monitoring.md#monitoring-profiles-decision-2026-12-18). 

Einstieg: [`run.sh`](run.sh), installiert unter `/opt/server-tools/jobs/monitoring-system/run.sh`.

## Datenquelle und Verarbeitung

- `systemctl is-system-running` (2 s) und `systemctl list-units --state=failed --no-legend --plain --no-pager --full` (3 s): Systemzustand, Anzahl und Namen fehlgeschlagener Units.
- `timedatectl show -p NTPSynchronized --value` (2 s): nur auf Systemen, nicht im Container. `/run/reboot-required`: Existenz und Änderungszeit des Neustartmarkers, validierte Paketliste aus /run/reboot-required.pkgs; `/proc/uptime`: Uptime in ganzen Sekunden.
- Failed Units bzw. degraded (ohne konkrete Namensliste) führen zu error, ein vorhandener Neustartmarker zu warning. Keine lokale Störungsmeldung allein wegen fehlender NTP-Synchronisation. Kein Neustart oder reset-failed.

## Konfiguration

Das Profil lxc deaktiviert standardmäßig beide pauschalen systemd-Abfragen; gezielt konfigurierte Services werden davon unabhängig geprüft. Override in `/etc/server-tools/scheduler/jobs.local.conf`:

```ini
monitoring-system.failed_units=false
```

Der Runner übergibt die effektive Einstellung über `SERVER_TOOLS_FAILED_UNITS`; direkte Collector-Aufrufe ohne Variable prüfen standardmäßig Failed Units. Uptime und Reboot-Marker werden weiterhin erhoben.

## Ausgabe und Auswertung

MQTT: `home/device/server-tools/monitoring-system/<category>/<fqdn>` (Schema 2, DB-Projektion Version 3 bei neuen Ereignissen). `systemd_state`, `failed_units`, `failed_unit_names`, `time_synchronized`, `reboot_required`, `reboot_evidence` (Markerzeit, Paketnamen oder null), `uptime_s`; deaktivierte pauschale Prüffelder sind null, nicht künstlich fehlerfrei. `violations` enthält `failed_units` bzw. `reboot_required`.

Die höchste aktive Verletzung bestimmt die Kategorie; ohne Verletzung ist eine vollständige Beobachtung `info`, eine unvollständige `unknown`. `collection_status`, `scope`, `interval_seconds` und `violations` dienen zur Einordnung; fehlende Werte sind nicht als Nullmessung zu verstehen. Die Grenzwerte bzw. Zustandsregeln werden pro Beobachtung ausgewertet, ohne zeitliche Eskalation vor Ort.

## Diagnose und manuelle Ausführung

Lokale Datenerhebung ohne MQTT (auf dem installierten Zielsystem):

```bash
printf '{}\n' | sudo -u server-tools /usr/bin/python3 -I -B \
    /opt/server-tools/lib/monitoring-collect.py system | jq .
# Ohne pauschale systemd-Abfragen (z. B. LXC):
printf '{}\n' | sudo -u server-tools env SERVER_TOOLS_FAILED_UNITS=false \
    /usr/bin/python3 -I -B /opt/server-tools/lib/monitoring-collect.py system | jq .
```

Echte einmalige Prüfung mit dem effektiven Job-Benutzer und Timeout; die erste Zeile zeigt nur die Ausführungsparameter, die zweite sendet die fachliche Meldung und Job-Run-Telemetrie. Auch bei deaktiviertem periodischem Job möglich, ohne ihn zu aktivieren:

```bash
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-system
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-system --apply
sudo tail -n 50 /var/log/server-tools/jobs/monitoring-system.log
```

Ein erfolgreicher Prüflauf bestätigt die Übertragung, nicht zwingend einen gesunden Messwert. Siehe [manuelle Prüfungen](../../scheduler/README.md#job-telemetrie).
