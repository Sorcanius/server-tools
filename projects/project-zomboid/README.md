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

Jeder normale Serverstart führt zuerst SteamCMD app_update 380870 validate aus. Danach wird der aktuelle Online-Manifeststand unter /var/lib/server-tools/projects/project-zomboid/server-manifest gespeichert.

Nach jedem SteamCMD-Update setzt der Starter mit jq den Java-Heap auf -Xms1g und -Xmx6g; alle übrigen JVM-Optionen bleiben erhalten. Die Werte stehen vorläufig im Starter. JSON-Fehler brechen den Start ab. jq gehört bereits zu den Framework-Grundpaketen. Der Starter bleibt root:steam 750 (bootstrap/apply-permissions.sh); die Spiel-JSON und ihr Verzeichnis müssen für steam beschreibbar sein. Bei status=203/EXEC zuerst Ausführungsrecht, Verzeichniszugriff und Mount-Optionen prüfen, dann systemctl reset-failed und kontrolliert starten. Keine pauschale Rechteöffnung. Live-Test der Heap-Anpassung steht aus.

## Updatecheck

Der Schedulerjob project-zomboid-update läuft standardmäßig stündlich um Minute 55 von 00 bis 16 Uhr. Damit erfolgen automatische Restarts nicht in der regulären Spielzeit.

Geprüft werden:

1. Dedicated-Server-Manifest.
2. Workshop-Modstatus über checkModsNeedUpdate.
3. gemeinsamer Restartpfad bei Server- und/oder Modupdate.

Für einen sicheren ersten Test ohne Countdown/Restart:

sudo /opt/server-tools/projects/project-zomboid/update/check-update.sh --check-only

Ein manuell gestoppter Dienst wird nicht automatisch gestartet.

## Test/Migration

Zuerst Unit-Diff prüfen:

sudo /opt/server-tools/projects/project-zomboid/tools/install-systemd.sh --dry-run

Dann kontrolliert anwenden:

sudo /opt/server-tools/projects/project-zomboid/tools/install-systemd.sh --apply

Vorhandene Units werden unter /etc/server-tools/projects/project-zomboid/backups/<timestamp>/ gesichert. Das Installationsscript startet den Gameserver nicht automatisch neu.

Scheduler lokal aktivieren über /etc/server-tools/scheduler/scheduler-groups.conf:

project-zomboid=enabled

MQTT-Service `project-zomboid` verwendet ausschließlich Schema 2. Versionsnummern/Steam-Manifeste bleiben Strings; Update- und Fehlerdetails werden explizit in `db` übernommen.
