# heartbeat

Leichtgewichtiges Lebenszeichen: meldet regelmäßig, dass das Gerät den Job ausführen und ein MQTT-Ereignis erzeugen kann. Es ist keine Prüfung der CPU, Dienste oder allgemeinen Systemgesundheit.

## Betrieb und Aktivierung

| Einstellung | Zentraler Standard |
| --- | --- |
| Gruppe | `base` |
| Cron-Zeitplan | `* * * * *` |
| Ausführungsbenutzer | `server-tools` |
| Timeout | 60 s |
| Random-Delay (Fallback) | 0 s |
| Job-Run-Telemetrie | `false` |

Aktivierung und lokale Zeitplan-/Job-Overrides: [Job-Betrieb](../README.md#betrieb-und-konfiguration). Die tatsächliche Startzeit kann durch die automatische Startverzögerung abweichen. 

Einstieg: [`run.sh`](run.sh), installiert unter `/opt/server-tools/jobs/heartbeat/run.sh`.

## Datenquelle und Verarbeitung

- Erste Spalte von `/proc/uptime`: bisherige Systemlaufzeit, auf ganze Sekunden gekürzt.
- `/var/lib/server-tools/public/revision`: tatsächlich ausgecheckte Git-Revision (40 bis 64 Kleinbuchstaben/Hex-Zeichen); fehlende oder ungültige Revision verhindert die Meldung. Die öffentliche Branch-/Geräteidentität ergänzt das gemeinsame MQTT-Systemobjekt.
- `SERVER_TOOLS_JOB_INTERVAL_SECONDS`: vom Runner bereitgestelltes nominelles Intervall; direkte und unregelmäßige Läufe haben ggf. `null`. Kein gemessener Abstand zwischen zwei Heartbeats.

Die Gruppe `base` muss lokal aktiviert sein. Keine zusätzliche jobeigene Konfiguration oder Messhistorie.

## Ausgabe und Auswertung

MQTT: `home/device/server-tools/heartbeat/<category>/<fqdn>` (Schema 2, DB-Projektion Version 3 bei neuen Ereignissen). Die Kategorie ist `heartbeat`, die Meldung `System online`. `details` enthält `uptime_seconds`, `server_tools_commit`, `interval_seconds`; in `db` heißen diese `uptime_s`, `git_commit`, `interval_s`. Gemeinsame Systemfelder enthalten u. a. Geräte-ID und Zeitstempel.

Ausbleibende Meldungen sind an der Schnittstelle erkennbar, beweisen aber nicht, ob der Host ausgefallen, der Scheduler gestoppt oder der Transport gestört ist.

## Diagnose und manuelle Ausführung

Lokale Datenerhebung ohne MQTT (auf dem installierten Zielsystem):

```bash
cat /proc/uptime
sudo -u server-tools cat /var/lib/server-tools/public/revision
```

Echte einmalige Prüfung mit dem effektiven Job-Benutzer und Timeout; die erste Zeile zeigt nur die Ausführungsparameter, die zweite sendet die fachliche Meldung und Job-Run-Telemetrie. Auch bei deaktiviertem periodischem Job möglich, ohne ihn zu aktivieren:

```bash
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check heartbeat
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check heartbeat --apply
sudo tail -n 50 /var/log/server-tools/jobs/heartbeat.log
```

Ein erfolgreicher Prüflauf bestätigt die Übertragung, nicht zwingend einen gesunden Messwert. Siehe [manuelle Prüfungen](../../scheduler/README.md#job-telemetrie).
