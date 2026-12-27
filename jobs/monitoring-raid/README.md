# monitoring-raid

Liest den Zustand vorhandener Linux-md-Software-RAID-Arrays. Erkennt degradierte oder nicht aktive Arrays; kein Test, Rebuild oder Reparaturversuch.

## Betrieb und Aktivierung

| Einstellung | Zentraler Standard |
| --- | --- |
| Gruppe | `monitoring` |
| Cron-Zeitplan | `3-59/5 * * * *` |
| Ausführungsbenutzer | `server-tools` |
| Timeout | 15 s |
| Random-Delay (Fallback) | 0 s |
| Job-Run-Telemetrie | `false` |

Aktivierung und lokale Zeitplan-/Job-Overrides: [Job-Betrieb](../README.md#betrieb-und-konfiguration). Die tatsächliche Startzeit kann durch die automatische Startverzögerung abweichen. Die wirksamen Profilregeln stehen unter [Monitoring](../../docs/monitoring.md#monitoring-profiles-decision-2026-12-18). 

Einstieg: [`run.sh`](run.sh), installiert unter `/opt/server-tools/jobs/monitoring-raid/run.sh`.

## Datenquelle und Verarbeitung

Der Collector listet `/sys/block/md*/md/` auf und liest `level`, `array_state`, `sync_action`, `degraded`, `raid_disks`. Ein positiver degraded-Zähler oder der Zustand inactive/clear/suspended führt bei vollständig gelesenen Kernfeldern zu error. Fehlende Kernfelder führen zu partial; ohne Array oder außerhalb der System-Sicht (Container) gilt not_applicable.

## Konfiguration

Keine gerätebezogene Liste; Linux-md wird in der sichtbaren System-Sicht automatisch erkannt. Profil lxc deaktiviert RAID standardmäßig. Kein ZFS-, Hardware-RAID- oder Ceph-Gesundheitscheck.

## Ausgabe und Auswertung

MQTT: `home/device/server-tools/monitoring-raid/<category>/<fqdn>` (Schema 2, DB-Projektion Version 3 bei neuen Ereignissen). `arrays` mit Name, RAID-Level, Array-Status, Synchronisationsaktion, degraded und raid_disks; `violations` enthält `raid_state` für betroffene Arrays. Ohne Arrays eine leere Liste (im Container null).

Die höchste aktive Verletzung bestimmt die Kategorie; ohne Verletzung ist eine vollständige Beobachtung `info`, eine unvollständige `unknown`. `collection_status`, `scope`, `interval_seconds` und `violations` dienen zur Einordnung; fehlende Werte sind nicht als Nullmessung zu verstehen. Die Grenzwerte bzw. Zustandsregeln werden pro Beobachtung ausgewertet, ohne zeitliche Eskalation vor Ort.

## Diagnose und manuelle Ausführung

Lokale Datenerhebung ohne MQTT (auf dem installierten Zielsystem):

```bash
printf '{}\n' | sudo -u server-tools /usr/bin/python3 -I -B \
    /opt/server-tools/lib/monitoring-collect.py raid | jq .
cat /proc/mdstat
```

Echte einmalige Prüfung mit dem effektiven Job-Benutzer und Timeout; die erste Zeile zeigt nur die Ausführungsparameter, die zweite sendet die fachliche Meldung und Job-Run-Telemetrie. Auch bei deaktiviertem periodischem Job möglich, ohne ihn zu aktivieren:

```bash
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-raid
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-raid --apply
sudo tail -n 50 /var/log/server-tools/jobs/monitoring-raid.log
```

Ein erfolgreicher Prüflauf bestätigt die Übertragung, nicht zwingend einen gesunden Messwert. Siehe [manuelle Prüfungen](../../scheduler/README.md#job-telemetrie).
