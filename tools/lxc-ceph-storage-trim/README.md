# LXC Ceph Storage TRIM

Manuelles Proxmox-Werkzeug zum Freigeben ungenutzter Blöcke im Ceph-RBD-Root-Dateisystem eines ausgewählten laufenden LXC-Containers. Es vergleicht die RBD-Allokation vor und nach TRIM.

## Verwendung

Als root auf dem Proxmox-Node ausführen, auf dem der gewünschte Container läuft. Die Container-ID ist verpflichtend:

```bash
bash /opt/server-tools/tools/lxc-ceph-storage-trim/lxc-ceph-storage-trim.sh 131
```

131 ist eine Beispiel-ID. Das Skript ermittelt das Root-Volume und den zugehörigen RBD-Pool aus der Proxmox-Konfiguration. Vorausgesetzt werden `pct`, `rbd`, `jq`, `awk`, lokaler Standard-Ceph-Zugriff und ein laufender Container. Externe Ceph-Verbindungen, explizite alternative Benutzer und RBD-Namespaces werden abgelehnt.

## Ablauf

1. Container-ID, root-Rechte, Voraussetzungen, Laufzustand und RBD-Zuordnung prüfen.
2. Aktuelle RBD-Allokation auslesen.
3. Container und Root-Volume anzeigen.
4. Sicherheitsabfrage mit y oder Y bestätigen (Standard: Abbruch).
5. TRIM über den Proxmox-Host ausführen:
   ```bash
   pct fstrim 131 --ignore-mountpoints 1
   ```
6. RBD-Allokation erneut messen und Ergebnis ausgeben.

`--ignore-mountpoints 1` beschränkt den Vorgang auf das Root-Dateisystem; zusätzliche konfigurierte Mountpoints werden nicht getrimmt.

## Ausgabe

- RBD before / after: RBD-Allokation vor und nach TRIM in GiB.
- Net reclaimed: Differenz der beiden RBD-Messungen.
- Filesystem used: aktuell belegter Speicher des Root-Dateisystems.
- Remaining diff: verbleibende Mehrbelegung in GiB und Prozent relativ zur Dateisystembelegung.

## Sicherheit und Einschränkungen

- Kein Löschen vorhandener Dateien, keine Verkleinerung der virtuellen Disk, kein Löschen von Snapshots.
- Kein geplanter Neustart; das Skript arbeitet am laufenden Container.
- Kein automatischer Scheduler-Job.
- TRIM und RBD-Abfragen können zusätzliche Storage-Last erzeugen.
- Snapshots können Blöcke weiterhin belegen. Metadaten, RBD-Objektgranularität, verzögerte Freigaben und parallele Schreibvorgänge beeinflussen das Messergebnis. Die gemessene Differenz ist nicht zwingend vollständig rückgewinnbar.
- Die Funktion setzt Discard-Unterstützung des Storage- und Dateisystempfads voraus. Bei Fehlern nicht blind wiederholen, sondern die Ursache prüfen.

## Vorherige Analyse

Mit [LXC Ceph Storage Usage](../lxc-ceph-storage-usage/README.md) lässt sich vor der Bereinigung feststellen, welche laufenden Container die höchste Mehrbelegung aufweisen.
