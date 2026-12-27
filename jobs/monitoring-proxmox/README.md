# monitoring-proxmox

Erfasst den laufenden Proxmox-Cluster-/Node- und Gastzustand, HA sowie optional Ceph-Gesundheit. Ein Beobachter kann dieselben Cluster-Ziele wie andere Nodes sehen; seine Geräte-ID ist nicht die Identität des Ziel-Clusters.

## Betrieb und Aktivierung

| Einstellung | Zentraler Standard |
| --- | --- |
| Gruppe | `monitoring` |
| Cron-Zeitplan | `* * * * *` |
| Ausführungsbenutzer | `root` |
| Timeout | 55 s |
| Random-Delay (Fallback) | 0 s |
| Job-Run-Telemetrie | `false` |

Aktivierung und lokale Zeitplan-/Job-Overrides: [Job-Betrieb](../README.md#betrieb-und-konfiguration). Die tatsächliche Startzeit kann durch die automatische Startverzögerung abweichen. Die wirksamen Profilregeln stehen unter [Monitoring](../../docs/monitoring.md#monitoring-profiles-decision-2026-12-18). 

Einstieg: [`run.sh`](run.sh), installiert unter `/opt/server-tools/jobs/monitoring-proxmox/run.sh`.

## Datenquelle und Verarbeitung

Der [Collector](collect.py) läuft im Modus fast und verwendet lokale `pvesh get <Pfad> --output-format json`-Abfragen:

| API-Pfad | Daten |
| --- | --- |
| /cluster/status | Cluster-ID/Name, Quorum, aktuelle Node-Mitgliedschaft |
| /cluster/resources | Node-Ressourcen, QEMU-/LXC-Gäste, CPU/RAM/Disk, kumulative I/O-/Netzzähler, Uptime und Gastzuordnung |
| /cluster/ha/status/current | HA-Manager-/LRM-/Servicezustände; veraltete LRM-Nodes werden gefiltert |
| /cluster/tasks | Ausgewählte Gast-/Migration-/Replikations-/Backup-Aufgaben |

Aufgaben: laufende bzw. jüngere relevante Tasks im Sieben-Tage-Fenster, maximal 100 nach Start sortiert; wiederholte Snapshots, kein vollständiges Task-Archiv. Bei aktiviertem Ceph zusätzlich /cluster/ceph/status, `ceph osd tree -f json`, `ceph osd perf -f json` (Health-Checks, OSD/Host-Zuordnung, commit/apply latency in ms, PG-/Kapazitäts-/I/O-Daten).

Kein Quorum: critical. Offline-Node und HA-Service error: error; HA-Soll started/Ist stopped: warning. Nicht verwaltete gestoppte Gäste sind nicht automatisch Störungen. Nicht stummgeschaltete Ceph-Warnungen/-Fehler werden mit warning/error gemeldet. Keine Migrations-, HA-, Gast- oder Ceph-Änderungen.

## Konfiguration und Voraussetzungen

Proxmox-Host mit `/usr/bin/pvesh` und `/etc/pve`, root; regulär über `monitoring=proxmox` aktiviert. Auf Nicht-PVE-Systemen kein regulärer PVE-Versand; manueller Prüflauf meldet ggf. not_applicable oder eine fehlerhafte Umgebung. Keine PVE-Pakete/Remote-API-Zugangsdaten eingerichtet. Die CLI-Abfragen sind lesend und je Aufruf auf sechs Sekunden begrenzt.

`/etc/server-tools/jobs/monitoring.conf`:
```ini
proxmox_cluster_id=""
proxmox_ceph="auto"
```

Leere cluster_id verwendet den Clusternamen bzw. lokalen Node bei Standalone. Nur bei Bedarf eine stabile, eindeutige und bei allen Beobachtern des Clusters identische ID lokal setzen. proxmox_ceph akzeptiert auto/enabled/disabled (auto über /etc/pve/ceph.conf); Ceph-Abfragen erfolgen nur im Fast-Job.

## Ausgabe und Auswertung

MQTT: `home/device/server-tools/monitoring-proxmox/<category>/<fqdn>` (Schema 2, DB-Projektion Version 3 bei neuen Ereignissen). `cluster_id`, `cluster_name`, `scope`, `quorate`, `nodes`, `guests`, `ha`, `tasks`, `tasks_truncated`, `ceph` und `component_status` sowie `violations`; Arrays/Objekte sind in `db` JSON-Text. Verletzungen nennen Metrik, Ziel, Wert, Stufe und ggf. Node. Fehlende Teilabfragen sind gekennzeichnet; 80.000 Byte Collector-Größenlimit erzeugt `PAYLOAD_TOO_LARGE` statt still abgeschnittener Topologie. Keine lokale Historie. Storage-/Backup-Konfiguration separat in [monitoring-proxmox-storage](../monitoring-proxmox-storage/README.md).

## Diagnose und manuelle Ausführung

Lokale Datenerhebung ohne MQTT (auf dem installierten Zielsystem):

```bash
sudo /usr/bin/python3 -I -B /opt/server-tools/jobs/monitoring-proxmox/collect.py fast | jq .
sudo pvesh get /cluster/status --output-format json
```

Echte einmalige Prüfung mit dem effektiven Job-Benutzer und Timeout; die erste Zeile zeigt nur die Ausführungsparameter, die zweite sendet die fachliche Meldung und Job-Run-Telemetrie. Auch bei deaktiviertem periodischem Job möglich, ohne ihn zu aktivieren:

```bash
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-proxmox
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-proxmox --apply
sudo tail -n 50 /var/log/server-tools/jobs/monitoring-proxmox.log
```

Ein erfolgreicher Prüflauf bestätigt die Übertragung, nicht zwingend einen gesunden Messwert. Siehe [manuelle Prüfungen](../../scheduler/README.md#job-telemetrie).
