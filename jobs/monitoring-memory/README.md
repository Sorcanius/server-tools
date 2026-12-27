# monitoring-memory

Misst RAM, Swap, OOM-Kills und Memory-Pressure. Unterscheidet System- und Container-Sicht, damit regulärer Dateicache im Container nicht pauschal als Anwendungs-RAM gezählt wird.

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

Einstieg: [`run.sh`](run.sh), installiert unter `/opt/server-tools/jobs/monitoring-memory/run.sh`.

## Datenquelle und Berechnung

- System: `/proc/meminfo` (RAM = MemTotal − MemAvailable, Swap = SwapTotal − SwapFree), `/proc/vmstat` (OOM-Kills und Swap-Pages), `/proc/pressure/memory`.
- Verifizierter cgroup-v2-Container: `memory.current`, `memory.stat`, `memory.max`, `memory.swap.max`, `memory.swap.current`, `memory.events` und `memory.pressure` im sichtbaren cgroup-Root. RAM-Schätzung = max(0, memory.current − (file − shmem)). Normale Dateicaches werden herausgerechnet, Shared Memory einschließlich tmpfs bleibt enthalten. Bei fehlenden/inkonsistenten Cache-Zählern fällt die Berechnung gekennzeichnet auf current − inactive_file zurück (sofern verfügbar), sonst bleibt der Wert unbekannt.
- Kapazität stammt aus den cgroup-Limits; wenn diese fehlen, wird nur ein explizit per LXCFS virtualisiertes meminfo als Ersatz akzeptiert. Unsichtbare übergeordnete Limits werden nicht geschätzt.
- Swap-Pages und OOM-Kills sind kumulative Zähler; PSI enthält avg10/60/300 (%) und total (Mikrosekunden). Keine lokale Ratenberechnung oder Historie.

## Konfiguration

Die effektiven Grenzwerte werden aus `config/system-monitor-thresholds.conf` und dem lokalen Override `/etc/server-tools/jobs/system-monitor.conf` aufgelöst. Vergleiche erfolgen mit `>=`, `null` deaktiviert eine Stufe; siehe [Grenzwertkonfiguration](../system-monitor/README.md).

Grenzwerte: `ram_used_percent`, `swap_used_percent` (nur bei gültiger positiver Kapazität). RAM-Available im Container ist die rechnerische Differenz zur Kapazität, keine Freigabegarantie.

## Ausgabe und Auswertung

MQTT: `home/device/server-tools/monitoring-memory/<category>/<fqdn>` (Schema 2, DB-Projektion Version 3 bei neuen Ereignissen). `details`/`db`: RAM- und Swap-Kapazität/-Verbrauch in Bytes, `ram_current_bytes` (Brutto-cgroup-Verbrauch), `ram_cache_bytes` (gesamtes file inkl. Shared Memory), `oom_kill_count`, `swap_in_pages`, `swap_out_pages`, `memory_psi`, `memory_method`, Kapazitätsquelle. Zusätzliche cgroup-Zähler wie `ram_shmem_bytes`, `ram_file_cache_bytes`, `ram_working_set_bytes`, `memory_events` bleiben in `details`. Siehe [RAM-Messung](../../docs/monitoring.md#ram-measurement-decision-2026-12-24).

Die höchste aktive Verletzung bestimmt die Kategorie; ohne Verletzung ist eine vollständige Beobachtung `info`, eine unvollständige `unknown`. `collection_status`, `scope`, `interval_seconds` und `violations` dienen zur Einordnung; fehlende Werte sind nicht als Nullmessung zu verstehen. Die Grenzwerte bzw. Zustandsregeln werden pro Beobachtung ausgewertet, ohne zeitliche Eskalation vor Ort.

## Diagnose und manuelle Ausführung

Lokale Datenerhebung ohne MQTT (auf dem installierten Zielsystem):

```bash
THRESHOLDS=$(sudo -u server-tools /usr/bin/python3 -I -B \
    /opt/server-tools/lib/system-monitor-config.py effective) &&
printf '%s\n' "$THRESHOLDS" | sudo -u server-tools /usr/bin/python3 -I -B \
    /opt/server-tools/lib/monitoring-collect.py memory | jq .
```

Echte einmalige Prüfung mit dem effektiven Job-Benutzer und Timeout; die erste Zeile zeigt nur die Ausführungsparameter, die zweite sendet die fachliche Meldung und Job-Run-Telemetrie. Auch bei deaktiviertem periodischem Job möglich, ohne ihn zu aktivieren:

```bash
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-memory
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-memory --apply
sudo tail -n 50 /var/log/server-tools/jobs/monitoring-memory.log
```

Ein erfolgreicher Prüflauf bestätigt die Übertragung, nicht zwingend einen gesunden Messwert. Siehe [manuelle Prüfungen](../../scheduler/README.md#job-telemetrie).
