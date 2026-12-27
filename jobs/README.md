# jobs

Generische periodische Aufgaben für Debian-basierte Linux-Systeme. Jede aktive
Job-ID unter `jobs/` besitzt eine eigene Betriebsanleitung im jeweiligen
Verzeichnis. Geschlossene projektspezifische Systeme gehören nach
`projects/<projekt>/`.

## Job-Übersicht

| Job / Anleitung | Zweck | Zentraler Zeitplan | Benutzer |
| --- | --- | --- | --- |
| [debian-update](debian-update/README.md) | Paketaktualisierung und Bereinigung | täglich 04:00 | root |
| [heartbeat](heartbeat/README.md) | Lebenszeichen und Revision | jede Minute | server-tools |
| [mount-check](mount-check/README.md) | Zusätzliche fstab-Mounts prüfen und ggf. reparieren | stündlich, Minute 0 | root |
| [pv-forecast](pv-forecast/README.md) | PV-Ertragsprognose aus Wetterdaten | alle 30 min | server-tools |
| [monitoring-cpu](monitoring-cpu/README.md) | CPU, Load und CPU-Pressure | jede Minute | server-tools |
| [monitoring-memory](monitoring-memory/README.md) | RAM, Swap, OOM, Memory-Pressure | jede Minute | server-tools |
| [monitoring-services](monitoring-services/README.md) | Erwartete Zustände gewählter systemd-Dienste | jede Minute | server-tools |
| [monitoring-io](monitoring-io/README.md) | Netzwerk-/Block-I/O, RBD-Mapping und I/O-Pressure | jede Minute | server-tools |
| [monitoring-filesystem](monitoring-filesystem/README.md) | Dateisystem- und Inode-Auslastung | alle 5 min, Offset 1 | server-tools |
| [monitoring-paths](monitoring-paths/README.md) | Erwartete Pfade/Marker | alle 5 min, Offset 0 | server-tools |
| [monitoring-system](monitoring-system/README.md) | Systemd, Rebootbedarf, Zeitstatus, Uptime | alle 5 min, Offset 2 | server-tools |
| [monitoring-raid](monitoring-raid/README.md) | Linux-md-RAID-Zustand | alle 5 min, Offset 3 | server-tools |
| [monitoring-smart](monitoring-smart/README.md) | SMART ausgewählter Geräte | Minute 7 und 37 | root |
| [monitoring-inventory](monitoring-inventory/README.md) | Hardware-/Virtualisierungsinventur | täglich 03:12 | server-tools |
| [monitoring-proxmox](monitoring-proxmox/README.md) | Cluster, Nodes, Gäste, HA, Tasks, Ceph | jede Minute | root |
| [monitoring-proxmox-storage](monitoring-proxmox-storage/README.md) | Storage-, Backup- und Replikationszustand/-konfiguration | alle 5 min, Offset 4 | root |

[system-monitor](system-monitor/README.md) ist kein eigener ausführbarer Job,
sondern dokumentiert die gemeinsame Grenzwertkonfiguration.
Der separat eingeordnete Scheduler-Job
[project-zomboid-update](../projects/project-zomboid/update/README.md)
gehört zum entsprechenden Projekt und nicht zu `jobs/`.

## Betrieb und Konfiguration

Zeitplan, Ausführungsbenutzer, Timeout, Fallback-Random-Delay und
Job-Run-Telemetrie stehen zentral in [config/jobs.conf](../config/jobs.conf).
Die Angaben oben sind zentrale nominelle Slots, keine garantierten Startzeiten.
Die Fachskripte enthalten keinen eigenen Start-Delay. Standardmäßig verteilt
der Scheduler Starts über den automatischen gerätebezogenen Offset; bei
`automatic_delay_enabled=false` in der lokalen scheduler.conf gelten die
numerischen Fallback-Delays, sofern kein aktiver Job-Override existiert.

1. Lokale Gruppenfreigabe in `/etc/server-tools/scheduler/scheduler-groups.conf`
   als root bearbeiten. Neue Gruppen sind standardmäßig deaktiviert. Beispiele:
   `base=enabled` (Heartbeat, Mount-Check, Debian-Update),
   `monitoring=lxc` (alternativ enabled, proxmox, disabled),
   `pv-forecast=enabled` bei passender lokaler PV-Konfiguration.
2. Job-Konfiguration, wo erforderlich, unter `/etc/server-tools/jobs/`
   bearbeiten. Keine Gerätepfade, Zugangsdaten oder Overrides in den
   versionierten Checkout schreiben.
3. Einzelne Jobs bei Bedarf in `/etc/server-tools/scheduler/jobs.local.conf`
   überschreiben, z. B.:

```ini
debian-update.enabled=false
monitoring-io.schedule=*/2 * * * *
```

Eine deaktivierte Gruppe bleibt gesperrt. Bei SMART, Services, Pfaden und
Mount-Check verhindert nachweislich leere Zielkonfiguration die periodische
Ausführung, auch mit enabled=true. Ungültig ist nicht gleich leer. Details:
[Scheduler](../scheduler/README.md),
[Monitoring](../docs/monitoring.md),
[Konfigurationsstandard](../docs/configuration-standard.md).

## Datenfluss und Fehlerdiagnose

Der Scheduler startet Jobskripte in getrennten Units mit Timeout, definiertem
Ausführungsbenutzer und Job-Sperre. Fachliche Daten stammen aus den jeweiligen
lokalen Quellen oder, bei explizit konfigurierten Jobs, aus deren Schnittstellen.
Die gemeinsame MQTT-/Output-Bibliothek erzeugt ein Ereignis unter
`home/device/server-tools/<service>/<category>/<fqdn>`,
mit `schema_version: 2`, `system` (u. a. Geräte-ID und Zeit),
`service`, `details` und `db` (bei neuen Ereignissen db_version 3).
`db` ist die definierte flache Projektion für Empfänger, kein direkter
Datenbank-Schreibzugriff; freigegebene Arrays/Objekte sind darin als JSON-Text
enthalten. MQTT: QoS 1, kein Retain. Verbindung und Output-Freigabe
in der lokalen `/etc/server-tools/credentials/mqtt.env`.
Reguläre Heartbeat- und Monitoring-Läufe mit abgeschaltetem Output senden
nichts; best-effort-Versand garantiert keinen Broker- oder Empfängerfolg.
Für manuelle Prüfläufe mit bestätigter Zustellung siehe unten.

Die fachliche Ereigniskategorie ist vom Skript-Exitcode zu unterscheiden:
Ein erfolgreich gesammelter Messwert kann eine warning/error/critical
enthalten, ohne dass der Collector-Prozess fehlschlägt. Unbekannte oder
nicht anwendbare Werte sind keine bestätigte gesunde Nullmessung.
Der separate Service `job-run` berichtet technische Ausführung, wenn
aktiviert (Default bei Heartbeat und Monitoring false); `config-snapshot`
meldet die effektive Soll-Konfiguration, nicht den fachlichen Zustand.
Details: [MQTT-Vertrag](../README.md#mqtt-nachrichtenformat) und
[Job-Telemetrie](../scheduler/README.md#job-telemetrie).

```bash
sudo /opt/server-tools/bootstrap/manage-server-tools.sh status
sudo systemctl status server-tools-scheduler.service --no-pager
sudo /usr/bin/python3 -I -B /opt/server-tools/scheduler/configuration.py read-job-inventory | jq .
sudo tail -n 50 /var/log/server-tools/jobs/heartbeat.log
```

Job-Inventur zeigt u. a. enabled und activation_reason, keine erfolgreiche
Ausführung. Job-Log: `/var/log/server-tools/jobs/<job>.log`.
Bei einem fehlenden Log zuerst Aktivierung und tatsächliche Ausführung prüfen.

## Manuelle Prüfung

Auf dem Zielsystem mit installiertem Checkout kann eine echte, einmalige
Prüfung für Heartbeat, Monitoring und Mount-Check gestartet werden:

```bash
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check heartbeat
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check heartbeat --apply
```

Ohne --apply wird nur die Vorschau angezeigt. Mit --apply läuft der echte
Job mit effektiven Einstellungen, Sperre und bestätigtem MQTT-Versand
einschließlich Job-Telemetrie, auch bei deaktiviertem periodischen Job.
Mount-Check repariert dabei nicht, CPU aktualisiert seine flüchtige Referenz.
Der namensähnliche manuelle Reset einzelner Störungen (z. B. service, path,
smart, raid) sendet dagegen ausdrücklich einen synthetischen Operator-Override
und ist keine echte Messung. Unveränderte Gruppenfreigaben und Zeitpläne.
Debian-Update und PV-Forecast nutzen eigene Befehle in ihren Anleitungen.
Lokale Collector-Aufrufe ohne MQTT stehen in den jeweiligen Job-Verzeichnissen;
sie umgehen Scheduler-Sperren und sollten nicht parallel zu laufenden Jobs
ausgeführt werden.
