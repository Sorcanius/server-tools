# monitoring-inventory

Erfasst eine bewusst kleine Hardware-/Virtualisierungsinventur. Liefert vergleichsweise selten benötigte Systemmerkmale ohne regelmäßiges umfassendes Hardware-Scanning.

## Betrieb und Aktivierung

| Einstellung | Zentraler Standard |
| --- | --- |
| Gruppe | `monitoring` |
| Cron-Zeitplan | `12 * * * *` |
| Ausführungsbenutzer | `server-tools` |
| Timeout | 15 s |
| Random-Delay (Fallback) | 0 s |
| Job-Run-Telemetrie | `false` |

Aktivierung und lokale Zeitplan-/Job-Overrides: [Job-Betrieb](../README.md#betrieb-und-konfiguration). Die tatsächliche Startzeit kann durch die automatische Startverzögerung abweichen. Die wirksamen Profilregeln stehen unter [Monitoring](../../docs/monitoring.md#monitoring-profiles-decision-2026-12-18). 

Einstieg: [`run.sh`](run.sh), installiert unter `/opt/server-tools/jobs/monitoring-inventory/run.sh`.

## Datenquelle und Verarbeitung

- `/proc/cpuinfo`: CPU-Modell (model name oder Hardware), nur in System-Sicht.
- `os.sched_getaffinity(0)`: Anzahl der für den Prozess verfügbaren logischen CPUs; nicht zwingend die gesamte Host-CPU-Zahl oder CPU-Quota.
- `os.sysconf("SC_PAGE_SIZE")`: Seitengröße in Bytes.
- `systemd-detect-virt`: Virtualisierung (1 s Timeout). Optional lesbares `/sys/class/dmi/id/product_name`: Hardwaremodell nur in System-Sicht.

Zusätzlich geschützte Launcher-Hash-Evidenz aus der Root-Wartung und statische SMART-Metadaten aus vorhandenen Abfragen. Keine zusätzliche Geräte- oder GitHub-Abfrage. Keine Paket-/Softwareinventur.

## Ausgabe und Auswertung

MQTT: `home/device/server-tools/monitoring-inventory/<category>/<fqdn>` (Schema 2, DB-Projektion Version 3 bei neuen Ereignissen). `cpu_model`, `logical_cpus`, `page_size_bytes`, `virtualization`, ggf. `hardware_model` sowie Scope, Boot-ID und Intervall. Zusätzliche Felder `launcher` und `smart_inventory`. Launcher-Abweichungen erzeugen Warning bzw. Error; fehlende oder veraltete Evidenz ist unbekannt. Details und Opt-outs: [Monitoring](../../docs/monitoring.md#launcher-inventory). Keine künstliche Hardwareidentität im Container.

## Diagnose und manuelle Ausführung

Lokale Datenerhebung ohne MQTT (auf dem installierten Zielsystem):

```bash
printf '{}\n' | sudo -u server-tools /usr/bin/python3 -I -B \
    /opt/server-tools/lib/monitoring-collect.py inventory | jq .
```

Echte einmalige Prüfung mit dem effektiven Job-Benutzer und Timeout; die erste Zeile zeigt nur die Ausführungsparameter, die zweite sendet die fachliche Meldung und Job-Run-Telemetrie. Auch bei deaktiviertem periodischem Job möglich, ohne ihn zu aktivieren:

```bash
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-inventory
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-inventory --apply
sudo tail -n 50 /var/log/server-tools/jobs/monitoring-inventory.log
```

Ein erfolgreicher Prüflauf bestätigt die Übertragung, nicht zwingend einen gesunden Messwert. Siehe [manuelle Prüfungen](../../scheduler/README.md#job-telemetrie).
