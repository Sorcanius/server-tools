# server-tools

Zentrale administrative Skripte für Debian-basierte Linux-Systeme.

## Erstinstallation (Debian, Raspberry Pi OS, Proxmox/LXC)

Bei einem öffentlichen Repository als root ausführen:

```bash
apt-get update && apt-get install -y curl ca-certificates
umask 077
curl --proto '=https' -fsS https://raw.githubusercontent.com/Sorcanius/server-tools/main/bootstrap/manage-server-tools.sh -o /root/manage-server-tools.sh
bash /root/manage-server-tools.sh install
```

Bei einem privaten Repository [manage-server-tools.sh](https://github.com/Sorcanius/server-tools/blob/main/bootstrap/manage-server-tools.sh) im angemeldeten Browser als Raw-Datei herunterladen, auf das Zielgerät nach /root/manage-server-tools.sh übertragen und als root mit dem letzten Befehl starten.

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

Der in /etc/server-tools/config/sync.conf ausgewählte GitHub-Branch (Standard main; außerdem testing und development) ist die alleinige Source of Truth für /opt/server-tools. Lokale Änderungen und unversionierte Dateien (auch ignorierte Dateien und verschachtelte unversionierte Git-Repositories) werden beim Sync verworfen. Niemals lokale Daten im Checkout speichern.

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

Cron ruft /usr/local/sbin/server-tools-launcher minütlich als root auf. Dieser unabhängige Launcher synchronisiert den ausgewählten Branch standardmäßig alle 3600 Sekunden und startet bootstrap/dispatch.sh. Lokale Sync-Einstellungen haben Vorrang. Der Launcher aktualisiert sich nicht selbst. Unsichere oder unbekannte Checkouts werden nicht automatisch gelöscht.

## Release-Kanäle und Framework-Prüfung

`development` dient der Entwicklung, `testing` der Integration und `main` der Freigabe. Die Branch-Auswahl erfolgt lokal in `sync.conf`. `status` bzw. `health-check` zeigt Konfiguration, Checkout, Sync-Zeitstempel, Launcher-Abgleich und Cron-Status. Siehe [bootstrap/README.md](bootstrap/README.md) und [Framework-Checkliste](docs/framework-checklist.md).

## Stand

Scheduler-Basis, MQTT, Debian-Update, Mount-Check und die erste Project-Zomboid-Migration sind implementiert und für kontrollierte Tests vorgesehen.

Neue Job-Gruppen werden lokal immer als deaktiviert angelegt. Erst ein lokales Opt-in unter /etc/server-tools/scheduler/scheduler-groups.conf aktiviert Jobs auf einem Gerät.

Die Framework-Basis umfasst gemeinsamen Konfigurationsabgleich, Logrotation, Health-Check und strukturierte Fehlerdiagnostik. Integrationsprüfung und Freigabe siehe docs/framework-checklist.md; die Bereinigung von Altinstallationen bleibt eine getrennte Migration.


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
- Privilegierte Framework-/Jobskripte werden nach jedem Sync gemäß Berechtigungsrichtlinie auf root:root mit Modus 755 gesetzt (Ausführung privilegierter Operationen erfordert root); zugehörige root-exklusive Konfigurationsdateien auf 600.
- Der installierte Launcher und die lokale Scheduler-/Git-Konfiguration werden ebenfalls root-only gehalten.
- Gemeinsame Bibliotheken und MQTT-Credentials können gezielt für den Systembenutzer server-tools freigegeben werden; MQTT-Credentials standardmäßig root:server-tools 640.
- Nicht privilegierte Framework-Komponenten sollen grundsätzlich als server-tools laufen.
- Anwendungsdienste mit eigenem Servicekonto behalten dieses Konto. Project Zomboid läuft deshalb weiterhin als steam; nur die dafür erforderlichen Start-/Konfigurationsdateien werden root:steam 750/640 freigegeben.
- Die Rechte werden zentral durch bootstrap/apply-permissions.sh nach dem Sync erneut durchgesetzt. Die .git-Metadaten des lokalen Checkouts sind root-only.

## Konfigurationsstandard

Der verbindliche Soll-Standard für lokale Konfigurationen, Standardwerte, automatische Dateipflege, Backups, Validierung und Fehlermeldungen steht unter [docs/configuration-standard.md](docs/configuration-standard.md). Die Migration der bisherigen Mechanismen auf diesen Standard ist teilweise umgesetzt; die folgenden Abschnitte beschreiben den bisherigen Implementierungsstand.

## Scheduler-Grundsätze

Cron startet nur den server-tools-Framework-Launcher. Fachliche Jobs werden nicht dauerhaft als eigene Cron-Einträge gepflegt.

Zeitpläne und Standard-Delays liegen zentral im Repository. Lokale Geräte dürfen definierte Werte unter `/etc/server-tools/scheduler/` überschreiben. Die lokale Konfiguration entscheidet außerdem, welche Job-Gruppen ein Gerät akzeptiert.

Aktuelle zentrale Defaults:

- Debian-Update: täglich 04:00 Uhr, zufälliger Delay bis 7200 s; dadurch effektiver Start zwischen 04:00 und 06:00 Uhr.
- Mount-Check: stündlich, zufälliger Delay bis 300 s.
- Heartbeat: jede Minute (60 s), ohne Random-Delay, als server-tools, Ausführungs-Timeout 60 s. Aktive lokale Zeitplan-Overrides bleiben erhalten.
- Project-Zomboid-Update: alle 30 Minuten rund um die Uhr (Minute 25 und 55), ohne Random-Delay, Ausführungs-Timeout 1800 s. Bei erkannten Updates sind kontrollierte Restarts zu jeder Tageszeit möglich; Betreiber können den Zeitplan lokal einschränken.

Random-Delays gehören in Scheduler-/Konfiguration und nicht in die Fachskripte.

## MQTT- und Datenbankschnittstelle

Alle server-tools-Sender verwenden das Ereignisformat `schema_version: 2` unter `home/device/server-tools/<service>/<category>/<fqdn>`. Legacy-Publishing aus diesem Repository entfällt. Alte externe Skripte und Node-RED-Empfänger müssen separat geprüft werden.

- `system`: dauerhafte `device_id`, Hostname, FQDN, Benutzer, IP, MAC, OS, Kernel, Architektur und Ereigniszeit (UTC/lokal).
- `service.name`: repositoryweit eindeutiger, stabiler Komponentenname (Kleinbuchstaben, Zahlen, Bindestriche); erste Topic-Ebene nach `server-tools`. Unabhängig von der Einordnung als Job, Service, Tool oder Projekt. SQL-Tabellenname durch Ersetzen von Bindestrichen mit Unterstrichen.
- `details`: unveränderte fachliche Daten inklusive category, message und exit_code.
- Zulässige Ereigniskategorien: `critical`, `error`, `warning`, `success`, `heartbeat`, `info`, `unknown`, `debug`. `debug` ist für technische Diagnoseinformationen vorgesehen. Bestehende Sender und ihre Kategorien bleiben unverändert.
- `db`: ausschließlich freigegebene, flache SQL-Spaltennamen ohne redundante Strukturpräfixe. Der [Datenbankvertrag](docs/database-contract.md) definiert V3: ausschließlich skalare DB-Werte, freigegebene Arrays/Objekte als JSON-Strings mit SQL-Zieltyp TEXT; native fachliche Strukturen in details bleiben erhalten. Die gemeinsame Bibliothek erzeugt V3 einschließlich `device_id`; ältere vorbereitete V2-Ereignisse werden unverändert veröffentlicht, V1 wird aus dem ursprünglichen Envelope auf V2 projiziert. Empfänger und bestehende Tabellen separat prüfen.
- `db.time` ist der UTC-Ereigniszeitpunkt aus `system.timestamp_utc` als ISO-8601-String, in SQL als timestamptz speichern; nicht durch Empfangszeit ersetzen. Service und MQTT-Schemaversion bleiben außerhalb von db.
- MQTT QoS 1 ohne Retain für Jobs, Heartbeat und Disk-Check. Pi-hole behält seinen persistenten QoS-0-Publisher und kennzeichnet den Zielstream in `details.target` / `db.target`.
- Disk-Check speichert vollständige MQTT-Ereignisse lokal vor dem Publish und behält bei Wiederholung event_id und Zeitstempel. QoS 1 kann Duplikate verursachen. Alte Text-Queue-Dateien werden mit Kennzeichen `db.legacy_queue` übernommen; deren ursprünglicher Ereigniszeitpunkt ist nicht rekonstruierbar.

Die lokalen Verbindungsdaten `MQTT_HOST`, `MQTT_PORT`, `MQTT_USER`, `MQTT_PASSWORD` benötigen Zugriff auf `home/device/server-tools/#`. `MQTT_NEW_ENABLED` bleibt der optionale Publish-Schalter (Standard true).

Topic-Beispiele (jeweils relativ zu `home/device/server-tools/`):

| Subscription | Zweck |
| --- | --- |
| `#` | Zentraler Datenbankexport |
| `pi-usb-disk-check/#` | Alle Festplattenmeldungen |
| `+/error/#` | Alle Fehler |
| `+/critical/#` | Alle kritischen Meldungen |
| `heartbeat/heartbeat/+` | Heartbeats aller Geräte |
| `+/+/201-DevContainer` | Alle Meldungen des angegebenen FQDN |

Jedes Ereignis wird nur auf seinem neuen Topic veröffentlicht. Kein paralleles Publishing auf der vorherigen Topic-Struktur. Das äußere `schema_version: 2` bleibt unverändert. Neu erzeugte Ereignisse verwenden `db_version: 3`; Empfänger müssen während des gestaffelten Rollouts V1, V2 und V3 entsprechend ihrer tatsächlichen Unterstützung unterscheiden. Vor Übernahme nach testing/main insbesondere bisherige JSONB-Spalten und automatische Typzuordnung prüfen; server-tools führt keine DDL aus. Empfänger mit alter kategoriespezifischer Subscription müssen angepasst werden. Bei einem gemeinsamen Eingang erfolgt die Benachrichtigungsfilterung per Service oder Kategorie (ODER), damit überlappende Regeln nicht doppelt weiterleiten.

Heartbeat-Standardintervall: 60 Sekunden; empfohlener Offline-Timeout: 2,2 × effektives `interval_s` (132 Sekunden beim neuen Standard, 660 Sekunden beim bisherigen 300-s-Intervall). Empfänger müssen während des gestaffelten Rollouts die tatsächlich gemeldeten Intervalle berücksichtigen. Der Dispatcher veröffentlicht die tatsächlich ausgecheckte Git-Revision und den Branch früh im Ablauf unter `/var/lib/server-tools/public/revision` und `/var/lib/server-tools/public/branch`; .git bleibt root-only. MQTT enthält `system.git_branch` und `db.git_branch` (String oder null).

Keine Zugangsdaten ins Repository übernehmen. Node-RED und Datenbankschema sind getrennte Rollout-Schritte. Die optionale zentrale SQL-Auswertung (Entwicklungsstand) befindet sich unter [database/](database/README.md); sie wird ausschließlich explizit durch den Datenbankbetreiber installiert.

## Dauerhafte Geräteidentität

Der root-Dispatcher initialisiert bei Installation und auf bestehenden Geräten nach dem normalen Git-Sync automatisch eine zufällige UUID v4 aus `/proc/sys/kernel/random/uuid`. Es ist kein separater Scheduler-Job und kein `launcher-update` erforderlich, sofern der vorhandene Launcher den Dispatcher regulär ausführt.

- Autoritative Datei: `/etc/server-tools/device-id` (root:root 600); atomare lesbare Kopie: `/var/lib/server-tools/public/device-id` (root:root 644). Fehlende oder beschädigte reguläre Kopie wird repariert. Eine ungültige Originaldatei oder eine fehlende Originaldatei bei noch vorhandener Kopie führt zu `DEVICE_ID_INIT_FAILED`, nicht zu einer stillen neuen UUID; Scheduler-Ausführung wird dann unterbunden. Unsichere Pfade/Links werden abgelehnt.
- `system.device_id` und `db.device_id` sind bei neuen regulären Ereignissen identisch. Framework-Diagnosen vor erfolgreicher Initialisierung dürfen ausnahmsweise null enthalten, um Fehler sichtbar zu halten. Alte vorbereitete V1/V2-Ereignisse erhalten keine erfundene historische Identität. Die UUID ist keine Authentifizierung und kein Geheimnis. FQDN-basierte MQTT-Topics bleiben unverändert.
- Updates, Branch-Wechsel, Umbenennung, IP-/MAC-Wechsel, VM-/CT-ID-Wechsel, Migration, Deinstallation/Reinstallation unter Erhalt der lokalen Dateien sowie Restore derselben Installation erhalten die UUID. Bei Neuinstallation ohne erhaltene lokale Identitätsdateien wird eine neue UUID erzeugt.
- Klonen: Clone vor dem ersten Netzbetrieb isolieren, alle bereits laufenden MQTT-Sender stoppen, kopierte Zugangsdaten/Queues und Netzwerkdaten separat prüfen. Auf dem **Klon**, nicht auf der Quelle, ausdrücklich `sudo /opt/server-tools/bootstrap/manage-server-tools.sh regenerate-device-id --apply` ausführen. Die Aktion erfordert vorhandene gültige Original-ID, sperrt Launcher und Repository und erzeugt eine neue UUID; laufende eigenständige Sender müssen kontrolliert neu gestartet werden. Automatische Klonerkennung wäre nicht zuverlässig von Restore zu unterscheiden und findet nicht statt. Zentrale Erkennung paralleler UUID-Nutzung ist eine Aufgabe des Empfängers.
- Offline-Tests: `sudo bash tests/device-id.sh` und `bash tests/mqtt-contract.sh`. Live-Rollout, DB-/Grafana-Zuordnung und historisches Backfill anhand eindeutiger Zuordnungen bleiben getrennte Schritte.

## Automatischer Credential-Vorlagenabgleich

Der Dispatcher gleicht config/*.env.example über lib/config.py mit den gleichnamigen lokalen Credential-Dateien ab. Neue Standardwerte werden auskommentiert ergänzt, aktive lokale Werte bleiben erhalten, entfernte Schlüssel werden als DEPRECATED gekennzeichnet. Die Laufzeit liest aktuelle Standardwerte und lokale Overrides als Daten, nicht als Shellcode. Mehrdeutige alte Shell-Syntax wird mit wertfreier Diagnose abgelehnt; vor Umstellung gegebenenfalls lokal in eindeutige Literalwerte überführen. Aktive Dateien root:server-tools 0640, Backups root-only. Keine Ausgabe von Credential-Inhalten.

## Framework-Deinstallation

`manage-server-tools.sh uninstall --dry-run` zeigt den Umfang an. `uninstall --apply` entfernt nach Sperr- und Sicherheitsprüfung den Checkout, Cron-Eintrag, Launcher und verwaltete Logrotate-Regel. Lokale Einstellungen, State, Logs, Pakete, Servicekonto und externe Dienste bleiben erhalten. Externe Dienste mit Checkout-Abhängigkeit müssen vorher separat stillgelegt werden. Keine automatische Altlastenbereinigung.
