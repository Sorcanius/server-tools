# project-zomboid

Zusammengehörige Verwaltungslogik für den Project-Zomboid-Server.

## Struktur

- config.conf – zentrale, nicht geheime Projektpfade/-werte.
- lib/common.sh – Control-FIFO, Countdown und Manifestabfrage.
- service/start-server.sh – SteamCMD-Update/Validate und Gameserverstart.
- service/steam-update.txt – SteamCMD-Runscript.
- systemd/ – versionierte zomboid.service und zomboid.socket.
- update/check-update.sh – kombinierter Server-/Modupdatecheck.
- tools/fix-permissions.sh – manuelle Rechtekorrektur.
- tools/shutdown.sh – manueller 5-Minuten-Shutdown.
- tools/install-systemd.sh – Dry-Run/Installation der Unit-Dateien.

## Betrieb

Der Gameserver läuft weiterhin als steam. systemd betreibt Start/Stop/Restart und den Control-FIFO. server-tools orchestriert Updateprüfung und kontrollierte Aktionen.

Jeder normale Serverstart führt zuerst SteamCMD app_update 380870 validate aus. Danach wird die installierte GID aus dem SteamCMD-Appmanifest (InstalledDepots, konfiguriertes Depot) gelesen und mit der Online-GID verglichen. Nur bei Übereinstimmung wird unter /var/lib/server-tools/projects/project-zomboid/server-manifest ein JSON-Objekt mit gid und download als Strings atomar gespeichert (0600, steam). Die Downloadgröße ist der Onlinewert für die verifizierte installierte GID, kein lokal gemessener Download. Bei fehlender Übereinstimmung wird kein neuer Stand gespeichert und eine Warnung geloggt.

Nach jedem SteamCMD-Update setzt der Starter mit jq den Java-Heap auf -Xms1g und -Xmx6g; alle übrigen JVM-Optionen bleiben erhalten. Die Werte stehen vorläufig im Starter. JSON-Fehler brechen den Start ab. jq gehört bereits zu den Framework-Grundpaketen. Der Starter bleibt root:steam 750 (bootstrap/apply-permissions.sh); die Spiel-JSON und ihr Verzeichnis müssen für steam beschreibbar sein. Bei status=203/EXEC zuerst Ausführungsrecht, Verzeichniszugriff und Mount-Optionen prüfen, dann systemctl reset-failed und kontrolliert starten. Keine pauschale Rechteöffnung. Live-Test der Heap-Anpassung steht aus.

## Updatecheck

Der Schedulerjob project-zomboid-update läuft standardmäßig alle 30 Minuten rund um die Uhr (`25,55 * * * *`, Minute 25 und 55). Bei erkanntem Update kann der aktive Server nach dem bestehenden Fünf-Minuten-Countdown zu jeder Tageszeit kontrolliert neu gestartet werden. Ein manuell gestoppter Dienst bleibt gestoppt. Betreiber können das Wartungsfenster durch einen aktiven Override `project-zomboid-update.schedule` in `/etc/server-tools/scheduler/jobs.local.conf` einschränken.

Geprüft werden:

1. Dedicated-Server-Manifest: Update bei abweichender GID ODER Downloadgröße; die gespeicherte GID muss zur tatsächlich installierten GID passen.
2. Workshop-Modstatus über checkModsNeedUpdate.
3. gemeinsamer Restartpfad bei Server- und/oder Modupdate.

Für einen sicheren ersten Test ohne Countdown/Restart:

sudo /opt/server-tools/projects/project-zomboid/update/check-update.sh --check-only

Ein manuell gestoppter Dienst wird nicht automatisch gestartet, auch nicht während des Countdowns. Check-only schreibt keinen Manifeststatus. Fehlende, alte numerische oder ungültige Statusdateien sowie ein vom installierten Manifest abweichender Status brechen die Updateprüfung ohne Restart ab. Zur Initialisierung ist ein kontrollierter Start über den neuen Starter erforderlich. Bei fehlender API-Übereinstimmung nach dem Start die Ursache prüfen; keine Onlinewerte manuell als installiert markieren.

## Test/Migration

Zuerst Unit-Diff prüfen:

sudo /opt/server-tools/projects/project-zomboid/tools/install-systemd.sh --dry-run

Dann kontrolliert anwenden:

sudo /opt/server-tools/projects/project-zomboid/tools/install-systemd.sh --apply

Vorhandene Units werden unter /etc/server-tools/projects/project-zomboid/backups/<timestamp>/ gesichert. Das Installationsscript startet den Gameserver nicht automatisch neu.

Scheduler lokal aktivieren über /etc/server-tools/scheduler/scheduler-groups.conf:

project-zomboid=enabled

MQTT-Service `project-zomboid` verwendet ausschließlich Schema 2. Die bisherigen DB-Felder available_version/installed_version bleiben Downloadgrößen als Strings (Kompatibilität); available_gid/installed_gid stehen zusätzlich in details und in der Meldung. Keine Änderung des DB-Vertrags. Die Socket-Unit verweigert den Start bei einem Symlink oder einer vorhandenen Nicht-FIFO-Datei am Control-Pfad.

Offline-Test: bash tests/project-zomboid-manifest.sh (synthetische Daten, kein SteamCMD, MQTT oder systemd).
