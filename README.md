# server-tools

Zentrale administrative Skripte für Debian-basierte Linux-Systeme.

## Erstinstallation (Debian, Raspberry Pi OS, Proxmox/LXC)

Bei einem öffentlichen Repository als root ausführen:

```bash
apt-get update && apt-get install -y curl ca-certificates
curl -fsSL https://raw.githubusercontent.com/Sorcanius/server-tools/main/bootstrap/manage-server-tools.sh -o /tmp/manage-server-tools.sh
bash /tmp/manage-server-tools.sh install
```

Bei einem privaten Repository [manage-server-tools.sh](https://github.com/Sorcanius/server-tools/blob/main/bootstrap/manage-server-tools.sh) im angemeldeten Browser als Raw-Datei herunterladen, auf das Zielgerät nach /tmp/manage-server-tools.sh übertragen und als root mit dem letzten Befehl starten.

Der Installer prüft anonymen HTTPS-Zugriff. Ist er möglich, stehen HTTPS (Standard, ohne Credentials) und SSH zur Auswahl. Andernfalls kann SSH eingerichtet werden; ein fehlgeschlagener HTTPS-Test beweist nicht, dass das Repository privat ist.

Für SSH den angezeigten öffentlichen Schlüssel unter [Settings → Deploy keys](https://github.com/Sorcanius/server-tools/settings/keys) hinzufügen, Gerätenamen als Titel verwenden, **Allow write access deaktiviert lassen** und im Terminal Enter drücken.

Der Modus steht lokal unter /etc/server-tools/config/github.conf. Ein Wechsel erfolgt ausschließlich ausdrücklich:

```bash
sudo /opt/server-tools/bootstrap/manage-server-tools.sh auth ssh
sudo /opt/server-tools/bootstrap/manage-server-tools.sh auth https
```

SSH funktioniert für Public und Private. HTTPS funktioniert nur bei anonym erreichbarem Repository. Bei einem Wechsel zu Private müssen HTTPS-Clients vorher auf SSH umgestellt werden. Es gibt keinen automatischen Fallback bei Authentifizierungsfehlern.

Der private Schlüssel liegt unter /etc/server-tools/credentials/github.key (root:root, 600). Nur github.key.pub an GitHub übertragen. Der GitHub-Hostschlüssel wird fest hinterlegt; unbekannte oder geänderte Hostschlüssel werden nicht akzeptiert. Bei legitimer Rotation muss github_known_hosts nach Prüfung lokal aktualisiert werden.

Die Installation richtet Grundpakete, Systembenutzer, Verzeichnisse, Checkout, Launcher und Cron ein.

MQTT-Zugangsdaten anschließend lokal bearbeiten:

```bash
nano /etc/server-tools/credentials/mqtt.env
```

Status und manueller Sync:

```bash
bash /opt/server-tools/bootstrap/manage-server-tools.sh status
bash /opt/server-tools/bootstrap/manage-server-tools.sh sync
cat /etc/cron.d/server-tools
tail -n 50 /var/log/server-tools/launcher.log
```

## Architektur

GitHub main ist die alleinige Source of Truth für /opt/server-tools. Lokale Änderungen und unversionierte Dateien (auch ignorierte Dateien und verschachtelte unversionierte Git-Repositories) werden beim Sync verworfen. Niemals lokale Daten im Checkout speichern.

Root besitzt den Checkout. Zugriff auf ausführbaren Code wird lokal nach Least-Privilege vergeben: privilegierte Dateien ausschließlich an root, nicht privilegierte Framework-Dateien gezielt an die Gruppe server-tools und anwendungsspezifische Dateien nur an das jeweilige Servicekonto. Git liefert den Code; bootstrap/apply-permissions.sh erzwingt nach jedem Sync die effektiven lokalen Besitzer und Modi. Der Systembenutzer server-tools erhält bevorzugt UID/GID 621, sonst das nächste freie Paar bis 999, ohne Login.

- bootstrap/: Installation und Verwaltung
- scheduler/: zentrale Jobsteuerung und Zeitpläne
- jobs/: generische periodische Aufgaben
- projects/: zusammengehörige, projektspezifische Komponenten
- services/: generische dauerhafte Dienste
- tools/: generische manuelle Werkzeuge
- lib/: gemeinsame Bibliotheken
- config/: zentrale Standardwerte

Lokale Pfade:
- /etc/server-tools/credentials/ — Zugangsdaten
- /etc/server-tools/config/ — lokale Overrides
- /etc/server-tools/scheduler/ — lokale Gruppenfreigaben
- /var/lib/server-tools/ — persistenter State
- /var/log/server-tools/ — Logs
- /run/server-tools/ — flüchtige Sperren

Cron ruft /usr/local/sbin/server-tools-launcher minütlich als root auf. Dieser unabhängige Launcher synchronisiert main standardmäßig alle 3600 Sekunden und startet bootstrap/dispatch.sh. Lokale Sync-Einstellungen haben Vorrang. Der Launcher aktualisiert sich nicht selbst. Unsichere oder unbekannte Checkouts werden nicht automatisch gelöscht.

## Stand

Scheduler-Basis, Dual-MQTT, Debian-Update, Mount-Check und die erste Project-Zomboid-Migration sind implementiert und für kontrollierte Tests vorgesehen.

Neue Job-Gruppen werden lokal immer als deaktiviert angelegt. Erst ein lokales Opt-in unter /etc/server-tools/scheduler/scheduler-groups.conf aktiviert Jobs auf einem Gerät.

Noch nicht vollständig umgesetzt sind unter anderem allgemeiner Vorlagenabgleich, die geplante zentrale Logrotation, Health-Checks und die spätere automatisierte Bereinigung der Altinstallationen. Siehe MIGRATION.md.


## Strukturregeln

Generische Funktionen, die auf vielen Systemen eingesetzt werden, bleiben in den allgemeinen Bereichen:

- `jobs/` für periodische Aufgaben wie Debian-Update oder Mount-Check.
- `tools/` für manuelle, systemunabhängige Werkzeuge wie Festplattenprüfungen.
- `services/` für generische dauerhaft laufende Dienste.

Geschlossene Systeme werden projektbezogen zusammengehalten:

```text
projects/<projekt>/
├── README.md
├── systemd/
├── update/
└── tools/
```

Projektbezogene Tools gehören in `projects/<projekt>/tools/`; generische Tools in `tools/`.

Dauerhafte Dienste werden weiterhin von systemd betrieben. server-tools versioniert und verteilt Unit-Dateien, orchestriert Updates/Start/Stop/Restart und führt periodische Jobs aus, ersetzt systemd aber nicht.

## Ausführungs- und Berechtigungsmodell

server-tools verwendet Least Privilege:

- Jobs und Werkzeuge, die Paketverwaltung, Mounts, systemd oder Raw-Blockgeräte verändern, laufen als root.
- Root-exklusive Framework-/Jobskripte werden nach jedem Sync lokal auf root:root mit Modus 700 gesetzt; zugehörige root-exklusive Konfigurationsdateien auf 600.
- Der installierte Launcher und die lokale Scheduler-/Git-Konfiguration werden ebenfalls root-only gehalten.
- Gemeinsame Bibliotheken und MQTT-Credentials können gezielt für den Systembenutzer server-tools freigegeben werden; MQTT-Credentials standardmäßig root:server-tools 640.
- Nicht privilegierte Framework-Komponenten sollen grundsätzlich als server-tools laufen.
- Anwendungsdienste mit eigenem Servicekonto behalten dieses Konto. Project Zomboid läuft deshalb weiterhin als steam; nur die dafür erforderlichen Start-/Konfigurationsdateien werden root:steam 750/640 freigegeben.
- Die Rechte werden zentral durch bootstrap/apply-permissions.sh nach dem Sync erneut durchgesetzt. Die .git-Metadaten des lokalen Checkouts sind root-only.

## Scheduler-Grundsätze

Cron startet nur den server-tools-Framework-Launcher. Fachliche Jobs werden nicht dauerhaft als eigene Cron-Einträge gepflegt.

Zeitpläne und Standard-Delays liegen zentral im Repository. Lokale Geräte dürfen definierte Werte unter `/etc/server-tools/scheduler/` überschreiben. Die lokale Konfiguration entscheidet außerdem, welche Job-Gruppen ein Gerät akzeptiert.

Aktuelle zentrale Defaults:

- Debian-Update: täglich 04:00 Uhr, zufälliger Delay bis 7200 s; dadurch effektiver Start zwischen 04:00 und 06:00 Uhr.
- Mount-Check: stündlich, zufälliger Delay bis 300 s.
- Heartbeat: alle fünf Minuten, ohne Random-Delay, als server-tools, Timeout 60 s.
- Project-Zomboid-Update: Wartungsfenster entsprechend dem bisherigen Betrieb; automatische Restarts nicht während der regulären Spielzeit.

Random-Delays gehören in Scheduler-/Konfiguration und nicht in die Fachskripte.

## MQTT-Migration

Bestehende produktive MQTT-Verträge werden während der Migration zunächst parallel weiter bedient. Das neue server-tools-Schema wird zusätzlich veröffentlicht, bis Node-RED vollständig umgestellt und geprüft ist.

Beide MQTT-Schemata verwenden dieselben lokalen Verbindungsdaten (`MQTT_HOST`, `MQTT_PORT`, `MQTT_USER`, `MQTT_PASSWORD`). Der MQTT-Benutzer benötigt Zugriff auf beide Topic-Bereiche:

- Legacy: `home/device/computer/#` (QoS 0).
- Neues Schema: `home/device/server-tools/#` (QoS 1).

Optional können `MQTT_LEGACY_ENABLED` und `MQTT_NEW_ENABLED` die Veröffentlichungen getrennt deaktivieren; beide sind standardmäßig aktiviert. Sie sind keine separaten Verbindungsdaten.

Der automatische ENV-Abgleich kommentiert alte Legacy-Verbindungsparameter als `# DEPRECATED:` aus. Gemeinsame Zugangsdaten vor dem ersten Publish prüfen; alte Verbindungsdaten werden nicht automatisch in neue Schlüssel übernommen.

Heartbeat verwendet ausschließlich das neue MQTT-Schema (QoS 1, ohne Retain). Topic: `home/device/server-tools/heartbeat/<fqdn>`. Details enthalten `uptime_seconds`, `server_tools_commit` und das Standardintervall `interval_seconds: 300`. Der Dispatcher stellt den Commit unter `/var/lib/server-tools/public/revision` root-owned und lesbar bereit; `.git` bleibt root-only. Bei lokal abweichendem Zeitplan muss die Empfängerüberwachung entsprechend angepasst werden. Empfohlener Offline-Timeout bei Standardintervall: 660 Sekunden. MQTT-Publish-Fehler werden wie bei anderen Jobs protokolliert; Empfang separat prüfen.

Keine echten Zugangsdaten gehören ins Repository. Das Umschalten erfolgt erst nach erfolgreichem Parallelbetrieb.

## Automatischer ENV-Vorlagenabgleich

Der Dispatcher gleicht bei jedem Lauf alle `config/*.env.example` mit gleichnamigen lokalen Dateien unter `/etc/server-tools/credentials/` ab. Neue Dateien werden angelegt, fehlende aktive Schlüssel mit Vorlagenwerten ergänzt, bestehende Werte und Kommentare erhalten. Nicht mehr in der Vorlage enthaltene aktive Schlüssel werden als `# DEPRECATED:` auskommentiert. Auskommentierte Zuweisungen in der Vorlage gelten als optionale gültige Schlüssel und werden nicht automatisch aktiviert. Dateien ohne Vorlage bleiben unverändert. Unterstützt werden einfache einzeilige Bash-Zuweisungen; komplexe oder mehrzeilige Dateien werden mit einer Warnung übersprungen. Der Abgleich wertet keine Zugangsdaten aus. Inhaltliche Änderungen erfolgen atomar, mit einem root-only Backup der vorherigen Version unter `credentials/.backups/<datei>.bak` (0600, eine Generation). Die aktive Datei bleibt root:server-tools 0640. Unveränderte Inhalte werden nicht neu geschrieben. Python 3 gehört zu den Framework-Abhängigkeiten.
