# monitoring-proxmox-storage

Erfasst Storage-Verfügbarkeit und Kapazitätsdaten sowie Backup- und Replikationskonfiguration des Proxmox-Clusters. Trennt langsamer veränderliche Konfiguration von den minütlichen Clusterbeobachtungen.

## Betrieb und Aktivierung

| Einstellung | Zentraler Standard |
| --- | --- |
| Gruppe | `monitoring` |
| Cron-Zeitplan | `4-59/5 * * * *` |
| Ausführungsbenutzer | `root` |
| Timeout | 45 s |
| Random-Delay (Fallback) | 0 s |
| Job-Run-Telemetrie | `false` |

Aktivierung und lokale Zeitplan-/Job-Overrides: [Job-Betrieb](../README.md#betrieb-und-konfiguration). Die tatsächliche Startzeit kann durch die automatische Startverzögerung abweichen. Die wirksamen Profilregeln stehen unter [Monitoring](../../docs/monitoring.md#monitoring-profiles-decision-2026-12-18). 

Einstieg: [`run.sh`](run.sh), installiert unter `/opt/server-tools/jobs/monitoring-proxmox-storage/run.sh`.

## Datenquelle und Verarbeitung

`run.sh` delegiert an [monitoring-proxmox/run.sh](../monitoring-proxmox/run.sh) mit Modus storage; derselbe [Collector](../monitoring-proxmox/collect.py) nutzt lesende `pvesh get <Pfad> --output-format json`-Abfragen:

| API-Pfad | Daten |
| --- | --- |
| /cluster/status | Cluster-Identität, Quorum, aktuelle Mitgliedschaft |
| /cluster/resources | Storage-Zeilen mit Node, Status, Typ, shared, disk/maxdisk, content |
| /cluster/backup | Backup-Jobs, Aktivierung, Zeitplan, Ziel-Storage, Gast-/Pool-Auswahl, Modus und nächste Ausführung (falls geliefert) |
| /cluster/replication | Replikationsjob, Gast, Node/Ziel, Typ, Zeitplan und Disable-Flag |

Storage eines aktuellen Cluster-Nodes im Zustand unavailable/offline/error erzeugt error; fehlendes Quorum critical. Keine Auslastungsschwellen, keine Prüfung der Vollständigkeit einzelner Sicherungen; insbesondere werden keine Backups oder Replication-Jobs gestartet. Keine Ceph-Abfragen in diesem Modus. Für laufende HA-/Gast-/Ceph-Daten siehe [monitoring-proxmox](../monitoring-proxmox/README.md).

Stündlich zusätzlich HA-Ressourcen und Regeln aus /cluster/ha/resources und /cluster/ha/rules, ohne Affinitätsverletzungen oder Platzierung zu bewerten. Felder `ha_configuration` und `ha_config_observed_epoch_s`; Opt-out `proxmox_ha_config=disabled`. [Feldvertrag](../../docs/monitoring.md#ha-configuration-and-reboot-evidence).

## Konfiguration und Voraussetzungen

Proxmox-Host mit `/usr/bin/pvesh` und `/etc/pve`, root; regulär über `monitoring=proxmox` aktiviert. Auf Nicht-PVE-Systemen kein regulärer PVE-Versand; manueller Prüflauf meldet ggf. not_applicable oder eine fehlerhafte Umgebung. Keine PVE-Pakete/Remote-API-Zugangsdaten eingerichtet. Die CLI-Abfragen sind lesend und je Aufruf auf sechs Sekunden begrenzt.

`/etc/server-tools/jobs/monitoring.conf`:
```ini
proxmox_cluster_id=""
proxmox_ceph="auto"
```

Leere cluster_id verwendet den Clusternamen bzw. lokalen Node bei Standalone. Nur bei Bedarf eine stabile, eindeutige und bei allen Beobachtern des Clusters identische ID lokal setzen. proxmox_ceph akzeptiert auto/enabled/disabled (auto über /etc/pve/ceph.conf); Ceph-Abfragen erfolgen nur im Fast-Job.

## Ausgabe und Auswertung

MQTT: `home/device/server-tools/monitoring-proxmox-storage/<category>/<fqdn>` (Schema 2, DB-Projektion Version 3 bei neuen Ereignissen). `cluster_id`, `cluster_name`, `scope`, `quorate`, `storages`, `backup_jobs`, `replication`, `component_status`, `collection_status` und `violations` (`storage_availability`, `quorum`). Arrays/Objekte in `db` als JSON-Text. Fehlende Teilabfragen bleiben unknown/partial; 80.000 Byte Collector-Größenlimit erzeugt `PAYLOAD_TOO_LARGE` statt abgeschnittener Daten. Keine lokale Historie.

## Diagnose und manuelle Ausführung

Lokale Datenerhebung ohne MQTT (auf dem installierten Zielsystem):

```bash
sudo /usr/bin/python3 -I -B /opt/server-tools/jobs/monitoring-proxmox/collect.py storage | jq .
sudo pvesh get /cluster/resources --output-format json
```

Echte einmalige Prüfung mit dem effektiven Job-Benutzer und Timeout; die erste Zeile zeigt nur die Ausführungsparameter, die zweite sendet die fachliche Meldung und Job-Run-Telemetrie. Auch bei deaktiviertem periodischem Job möglich, ohne ihn zu aktivieren:

```bash
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-proxmox-storage
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-proxmox-storage --apply
sudo tail -n 50 /var/log/server-tools/jobs/monitoring-proxmox-storage.log
```

Ein erfolgreicher Prüflauf bestätigt die Übertragung, nicht zwingend einen gesunden Messwert. Siehe [manuelle Prüfungen](../../scheduler/README.md#job-telemetrie).
