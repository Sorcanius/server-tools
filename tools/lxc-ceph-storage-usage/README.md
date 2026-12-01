# LXC Ceph Storage Usage

Manuelles, rein lesendes Proxmox-Werkzeug zum Vergleich der Dateisystembelegung laufender lokaler LXC-Container mit der RBD-Allokation auf Ceph.

## Verwendung

Als root auf dem jeweiligen Proxmox-Node ausführen:

```bash
bash /opt/server-tools/tools/lxc-ceph-storage-usage/lxc-ceph-storage-usage.sh
```

Optional einen anderen Ceph-Pool angeben (Standard: ServerCluster):

```bash
bash /opt/server-tools/tools/lxc-ceph-storage-usage/lxc-ceph-storage-usage.sh <pool>
```

Voraussetzungen: Proxmox VE, Zugriff auf den lokalen Ceph-Cluster, `pct`, `rbd`, `jq`, `awk`, `sort`. Die Storage-ID wird anhand von /etc/pve/storage.cfg dem explizit konfigurierten RBD-Pool zugeordnet.

## Ausgabe

| Spalte | Bedeutung |
| --- | --- |
| CTID / Hostname | Container-ID und Hostname |
| Disk GiB | Provisionierte RBD-Größe |
| FS GiB | Aktuell belegter Speicher im Root-Dateisystem (df) |
| RBD GiB | Allokierter Speicher des RBD-Images ohne separat ausgewiesene Snapshots (rbd du) |
| Diff GiB | RBD-Belegung minus Dateisystembelegung |
| Diff % | (RBD-Belegung / Dateisystembelegung - 1) × 100 |

Die Tabelle ist nach absoluter Mehrbelegung absteigend sortiert und enthält Gesamtsummen. Beispiel: 60 GiB provisioniert, 30 GiB im Dateisystem belegt, 45 GiB RBD-Allokation ergeben +15 GiB bzw. +50 %. Bei Replikationsfaktor 3 entspricht das rechnerisch etwa 45 GiB zusätzlicher Rohbelegung. Die physische Schätzung im Skript setzt fest size=3 voraus.

## Einschränkungen

- Nur laufende Container auf dem aktuellen Node; für den gesamten Cluster auf jedem Node ausführen.
- Nur Root-Dateisysteme im ausgewählten RBD-Pool; zusätzliche Mountpoints und separat ausgewiesene Snapshots werden nicht berücksichtigt.
- Die Differenz ist kein garantierter TRIM-Gewinn: Dateisystem-Metadaten, RBD-Objektgranularität, Snapshots und laufende Schreibvorgänge beeinflussen die Messung.
- Ohne gültiges RBD fast-diff können Abfragen langsam und I/O-intensiv sein.
- Standardmäßiger lokaler Ceph-Zugriff wird vorausgesetzt; externe Cluster und RBD-Namespaces werden nicht gesondert aufgelöst.
- Kein TRIM, keine Änderungen an Container oder Storage, kein Scheduler-Job.

## Bereinigung

Für einen ausgewählten Container anschließend das separate [LXC Ceph Storage TRIM](../lxc-ceph-storage-trim/README.md)-Werkzeug verwenden und die Analyse bei Bedarf wiederholen.
