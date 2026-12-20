# legacy-check

Manuelles, rein lesendes Inventur-Tool für bekannte Altlasten nach der Migration auf server-tools.

    sudo bash /opt/server-tools/tools/legacy-check/legacy-check.sh
    sudo bash /opt/server-tools/tools/legacy-check/legacy-check.sh --all

Der zentrale Regelkatalog rules.conf enthält bekannte alte Pfade, Ersatzbedingung und Ersatzbeschreibung. Kein Shellcode. Neue Regeln können im Repository ergänzt werden. Es gibt keinen Löschmodus, keine automatischen Schedulerjobs, kein MQTT, keine temporären Dateien oder Logs. Die Ausgabe erfolgt auf stdout; Root ist wegen der geschützten Cron- und Scheduler-Konfiguration erforderlich. Python 3 wird bereits vom Framework benötigt.

## Ersatzstatus

- Für Jobs zählt die strukturierte, rein lesende Scheduler-Schnittstelle `configuration.py read-job-inventory` (effektive Startfreigabe und Skriptpfad; einschließlich Gruppe, Profil und lokaler Overrides), außerdem vorhandenes Ersatzskript sowie Scheduler/Wartungstimer. Der Legacy-Check liest jobs.conf nicht selbst. Ungültige oder nicht verfügbare Inventurdaten führen zu UNKNOWN für nicht anderweitig referenzierte Altdateien mit nicht bestätigtem Ersatz. Nicht der Git-Branch. Ein erfolgreicher Ersatzjob-Lauf wird dadurch noch nicht nachgewiesen.
- Für Zomboid werden der laufende Service mit dem neuen ExecStart und der aktive Socket geprüft; für Updatecheck bzw. Statusdatei zusätzlich der Ersatzjob bzw. gültige JSON-Manifeststatus.
- mountcheck.sh wird dem Job mount-check zugeordnet. mountcheck.inf ist nur bei aktivem Ersatzjob und vollständiger Abdeckung der alten Mountpoints durch die aktuelle findmnt-Prüfliste ein Bereinigungskandidat. Fehlende Ziele werden gezählt, unklare oder nicht lesbare Listen ergeben UNKNOWN. Keine Mountoperationen.
- send2mqtt.sh wird erst zum Bereinigungskandidaten, wenn die bekannten Altverbraucher (DebUpdate, Mountcheck, Zomboid-Starter/Update) entfernt sind, die Basis-Ersatzjobs debian-update und mount-check aktiv sind, kein Factorio-Hinweis vorliegt und die Referenzsuche keine verbleibenden Referenzen/Lesefehler liefert. Factorio-Hostname oder Factorio-Service ergeben KEEP; nicht eindeutig abfragbare Units UNKNOWN. Unbekannte lokale Referenzen außerhalb des Suchumfangs bleiben möglich. Der Status ist keine Löschfreigabe.

## Referenzen

Durchsucht werden /etc/crontab, /etc/anacrontab, /etc/rc.local, Cron-Verzeichnisse und Benutzer-Crontabs, systemd-Unit-Verzeichnisse, Skript-/Textdateien unter /opt, /root, /usr/local/bin, /usr/local/sbin und /mnt/steamcmd. Ausgegeben werden nur Fundort, Zeile und Referenztyp, nie komplette Skript- oder Cronzeilen (mögliche Zugangsdaten).

Suchumfang ist bewusst begrenzt: kein Dateisystem-Vollscan, keine dynamisch zusammengesetzten Pfade, keine Prozess-/Container-/Remote-Abhängigkeiten; versteckte Verzeichnisse, bekannte Daten-, Backup-, Credential- und Checkout-Verzeichnisse sowie der Gameserver-Datenbaum werden ausgelassen. Symlinks werden nicht rekursiv verfolgt; bekannte Zielnamen in Symlinks werden gemeldet. Maximal 1 MiB pro Datei und 20.000 untersuchte Dateien, keine Binärdaten. Lesefehler und Suchlimits werden gemeldet und verhindern OBSOLETE. Lexikalische Treffer (auch gleiche Dateinamen an anderer Stelle) sind Hinweise, keine Ausführungsbeweise. Kommentierte Cronzeilen und deaktivierte cron.d-Dateinamen werden separat gekennzeichnet. Bei Systemd-Referenzen wird konservativ IN_USE verwendet, auch bei inaktiven Units.

## Status

- OBSOLETE: Ersatz aktiv konfiguriert, Datei vorhanden, keine bekannte aktive Referenz im Suchumfang.
- DUPLICATE: Ersatz aktiv konfiguriert und alter nicht auskommentierter Cron-Eintrag gefunden (mögliche doppelte Ausführung).
- IN_USE: Referenz gefunden; manuell prüfen, auch wenn Zieldatei fehlt.
- KEEP: Ersatz noch nicht aktiv/vorhanden.
- UNKNOWN: Ersatz oder Suche nicht eindeutig.
- NOT_FOUND: Datei nicht vorhanden; kommentierte Referenzen können trotzdem angezeigt werden.

Kein Status ist eine Löschfreigabe. --all zeigt auch nicht vorhandene Einträge ohne Referenzen. Exit 0: Inventur abgeschlossen (auch bei Funden); 1: unvollständige Suche oder ungültige Scheduler-Konfiguration; 2: Aufruf-/Regelfehler.

Offline-Test: python3 -B tests/legacy-check.py (synthetische Dateien, keine produktiven Systemzugriffe).
