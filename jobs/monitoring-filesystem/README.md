# monitoring-filesystem

Überwacht Kapazität und Inode-Auslastung tatsächlich gemounteter Dateisysteme. Unabhängig vom Mount-Check; weder Reparatur noch Mounten oder Schreiben.

## Betrieb und Aktivierung

| Einstellung | Zentraler Standard |
| --- | --- |
| Gruppe | `monitoring` |
| Cron-Zeitplan | `1-59/5 * * * *` |
| Ausführungsbenutzer | `server-tools` |
| Timeout | 45 s |
| Random-Delay (Fallback) | 0 s |
| Job-Run-Telemetrie | `false` |

Aktivierung und lokale Zeitplan-/Job-Overrides: [Job-Betrieb](../README.md#betrieb-und-konfiguration). Die tatsächliche Startzeit kann durch die automatische Startverzögerung abweichen. Die wirksamen Profilregeln stehen unter [Monitoring](../../docs/monitoring.md#monitoring-profiles-decision-2026-12-18). 

Einstieg: [`run.sh`](run.sh), installiert unter `/opt/server-tools/jobs/monitoring-filesystem/run.sh`.

## Datenquelle und Berechnung

Der Collector liest `/proc/self/mountinfo` und filtert nach konfigurierten Dateisystemtypen. Je Mountpoint wird `stat -f -c '%S %b %f %a %c %d' -- <Mountpoint>` (2 s Timeout) ausgeführt. Kapazität, belegte und verfügbare Bytes sowie Inodes werden aus den zurückgegebenen Blockstatistiken berechnet. Die Prozentprüfung verwendet used/(used+available) bzw. used inodes/total inodes; reservierte Blöcke können daher Unterschiede zur reinen Gesamtgröße ergeben. Netzwerk-Dateisystemquellen werden nicht übertragen. Fehler einer Einzelabfrage ergeben eine partielle Beobachtung, ohne fiktive Kapazitätswerte.

## Konfiguration

Lokale Datei `/etc/server-tools/jobs/monitoring.conf`; der zentrale Default `filesystem_types` enthält ext2/3/4, xfs, btrfs, zfs, f2fs, overlay, vfat, exfat und ntfs3 (keine Netzwerktypen). Beispiel einer bewussten Auswahl:

```ini
filesystem_types='["ext4","xfs","zfs"]'
```

Die effektiven Grenzwerte werden aus `config/system-monitor-thresholds.conf` und dem lokalen Override `/etc/server-tools/jobs/system-monitor.conf` aufgelöst. Vergleiche erfolgen mit `>=`, `null` deaktiviert eine Stufe; siehe [Grenzwertkonfiguration](../system-monitor/README.md).

Metriken: `filesystem_used_percent`, `inode_used_percent`. Bei leeren Ergebnissen gilt `not_applicable`; keine Fstab-Prüfung. Bei blockierten Kernel-Operationen ist ein Prozess-Timeout nicht immer sofort wirksam.

## Ausgabe und Auswertung

MQTT: `home/device/server-tools/monitoring-filesystem/<category>/<fqdn>` (Schema 2, DB-Projektion Version 3 bei neuen Ereignissen). `filesystems`: je Mountpoint Typ, Quelle (soweit zulässig), read_only, Status, Byte- und Inode-Anzahlen. `violations` enthält die betroffene Metrik, den Ziel-Mountpoint, Messwert, Grenzwert und höchste erreichte Stufe.

Die höchste aktive Verletzung bestimmt die Kategorie; ohne Verletzung ist eine vollständige Beobachtung `info`, eine unvollständige `unknown`. `collection_status`, `scope`, `interval_seconds` und `violations` dienen zur Einordnung; fehlende Werte sind nicht als Nullmessung zu verstehen. Die Grenzwerte bzw. Zustandsregeln werden pro Beobachtung ausgewertet, ohne zeitliche Eskalation vor Ort.

## Diagnose und manuelle Ausführung

Lokale Datenerhebung ohne MQTT (auf dem installierten Zielsystem):

```bash
THRESHOLDS=$(sudo -u server-tools /usr/bin/python3 -I -B \
    /opt/server-tools/lib/system-monitor-config.py effective) &&
printf '%s\n' "$THRESHOLDS" | sudo -u server-tools /usr/bin/python3 -I -B \
    /opt/server-tools/lib/monitoring-collect.py filesystem | jq .
```

Echte einmalige Prüfung mit dem effektiven Job-Benutzer und Timeout; die erste Zeile zeigt nur die Ausführungsparameter, die zweite sendet die fachliche Meldung und Job-Run-Telemetrie. Auch bei deaktiviertem periodischem Job möglich, ohne ihn zu aktivieren:

```bash
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-filesystem
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-filesystem --apply
sudo tail -n 50 /var/log/server-tools/jobs/monitoring-filesystem.log
```

Ein erfolgreicher Prüflauf bestätigt die Übertragung, nicht zwingend einen gesunden Messwert. Siehe [manuelle Prüfungen](../../scheduler/README.md#job-telemetrie).
