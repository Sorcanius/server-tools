# monitoring-cpu

Ermittelt CPU-Auslastung, Warteanteile und CPU-Druck. Die Messung erfolgt über Änderungen kumulativer Zähler zwischen zwei Läufen, nicht durch einen aktiven Lasttest oder einen zusätzlichen Sleep.

## Betrieb und Aktivierung

| Einstellung | Zentraler Standard |
| --- | --- |
| Gruppe | `monitoring` |
| Cron-Zeitplan | `* * * * *` |
| Ausführungsbenutzer | `server-tools` |
| Timeout | 15 s |
| Random-Delay (Fallback) | 0 s |
| Job-Run-Telemetrie | `false` |

Aktivierung und lokale Zeitplan-/Job-Overrides: [Job-Betrieb](../README.md#betrieb-und-konfiguration). Die tatsächliche Startzeit kann durch die automatische Startverzögerung abweichen. Die wirksamen Profilregeln stehen unter [Monitoring](../../docs/monitoring.md#monitoring-profiles-decision-2026-12-18). 

Einstieg: [`run.sh`](run.sh), installiert unter `/opt/server-tools/jobs/monitoring-cpu/run.sh`.

## Datenquelle und Berechnung

- System: aggregierte CPU-Ticks aus `/proc/stat`, Load Average (1/5/15 Minuten), PSI aus `/proc/pressure/cpu`. Nutzung = (Gesamtdelta minus idle, iowait und steal) / Gesamtdelta × 100; iowait und steal werden separat ausgegeben. Die 5-Minuten-Last wird zur Grenzwertprüfung durch die CPU-Kapazität geteilt.
- Container mit verifiziertem sichtbaren cgroup-v2-Root: `/sys/fs/cgroup/cpu.stat` (usage_usec), `cpu.max`, `cpuset.cpus.effective`, `cpu.pressure`. Kapazität ist das Minimum aus CPU-Set-Größe und ggf. CPU-Quota. Nutzung = Δusage_usec / (verstrichene Sekunden × 1.000.000 × Kapazität) × 100. Host-Load, iowait und steal bleiben hier unbelegt.
- Der Collector [collect.py](collect.py) hält genau eine flüchtige Referenz in `/run/server-tools/monitoring-cpu/reference.json`. Boot-ID, Scope, Kapazität und monotone Zeit sichern die Vergleichbarkeit. Erstlauf, inkompatible Referenz, zurückgesetzte Zähler oder Fehler ergeben unbekannte Auslastung; eine gültige neue Referenz ermöglicht den Folgelauf.

## Konfiguration

Die effektiven Grenzwerte werden aus `config/system-monitor-thresholds.conf` und dem lokalen Override `/etc/server-tools/jobs/system-monitor.conf` aufgelöst. Vergleiche erfolgen mit `>=`, `null` deaktiviert eine Stufe; siehe [Grenzwertkonfiguration](../system-monitor/README.md).

Metriken: `cpu_usage_percent`, `cpu_iowait_percent`, `cpu_steal_percent`, `cpu_load_normalized_5m` (Faktor, nicht Prozent).

## Ausgabe und Auswertung

MQTT: `home/device/server-tools/monitoring-cpu/<category>/<fqdn>` (Schema 2, DB-Projektion Version 3 bei neuen Ereignissen). Details: u. a. `cpu_capacity_cores`, `sample_duration_s`, `cpu_usage_percent`, `cpu_iowait_percent`, `cpu_steal_percent`, Load, `cpu_ticks` oder `cpu_usage_usec`, `cpu_psi` und `effective_thresholds`. In `db` heißen die drei Prozentwerte `cpu_usage_pct`, `cpu_iowait_pct`, `cpu_steal_pct`; Grenzwerte im Detailobjekt bleiben dort, erreichte Schwellen stehen auch in `violations`.

Die höchste aktive Verletzung bestimmt die Kategorie; ohne Verletzung ist eine vollständige Beobachtung `info`, eine unvollständige `unknown`. `collection_status`, `scope`, `interval_seconds` und `violations` dienen zur Einordnung; fehlende Werte sind nicht als Nullmessung zu verstehen. Die Grenzwerte bzw. Zustandsregeln werden pro Beobachtung ausgewertet, ohne zeitliche Eskalation vor Ort.

## Diagnose und manuelle Ausführung

Auch der lokale Collector verändert die flüchtige Referenz und damit den nächsten Messabstand. Als Job-Benutzer ausführen; für zwei vergleichbare Messungen einen geeigneten zeitlichen Abstand lassen. Nicht parallel zum regulären Lauf testen.

Lokale Datenerhebung ohne MQTT (auf dem installierten Zielsystem):

```bash
THRESHOLDS=$(sudo -u server-tools /usr/bin/python3 -I -B \
    /opt/server-tools/lib/system-monitor-config.py effective) &&
printf '%s\n' "$THRESHOLDS" | sudo -u server-tools /usr/bin/python3 -I -B \
    /opt/server-tools/jobs/monitoring-cpu/collect.py | jq .
```

Echte einmalige Prüfung mit dem effektiven Job-Benutzer und Timeout; die erste Zeile zeigt nur die Ausführungsparameter, die zweite sendet die fachliche Meldung und Job-Run-Telemetrie. Auch bei deaktiviertem periodischem Job möglich, ohne ihn zu aktivieren:

```bash
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-cpu
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-cpu --apply
sudo tail -n 50 /var/log/server-tools/jobs/monitoring-cpu.log
```

Ein erfolgreicher Prüflauf bestätigt die Übertragung, nicht zwingend einen gesunden Messwert. Siehe [manuelle Prüfungen](../../scheduler/README.md#job-telemetrie).
