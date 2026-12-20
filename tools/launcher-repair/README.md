# Launcher-Reparatur (manuell)

Dieses Werkzeug repariert einen veralteten, unabhängig installierten Server-Tools-Launcher und seine Konfigurationsbibliothek. Ein typisches Symptom:

    server-tools: launcher-update required before starting scheduler service

Der Launcher aktualisiert sich absichtlich nicht automatisch. Das Werkzeug verwendet die bestehende, abgesicherte Bootstrap-Funktion launcher-update und startet anschließend den normalen Dispatcher. Es ist kein Scheduler-Job.

## Verwendung

Als root auf dem betroffenen Gerät:

    bash /opt/server-tools/tools/launcher-repair/repair.sh
    bash /opt/server-tools/tools/launcher-repair/repair.sh --apply

Ohne Parameter erfolgt nur eine Prüfung (--dry-run). Die Reparatur erfordert ausdrücklich --apply. Vorher werden konfigurierter und ausgecheckter Branch, Git-Remote, Revision und lokale Inhaltsänderungen geprüft. Reine Dateimodus-Anpassungen aus der Laufzeitumgebung werden ignoriert. Bei abweichenden Branches, unversionierten Dateien oder inhaltlichen Checkout-Änderungen bricht das Werkzeug ab.

Der bestehende Bootstrap verwirft bei einem fälligen Git-Sync gegebenenfalls lokale Änderungen und Dateien im versionierten Checkout. Daher keine eigenen Daten unter /opt/server-tools speichern. Das Werkzeug führt keinen erzwungenen Sync aus; der normale Dispatcher kann jedoch den regulär fälligen Sync auslösen. Lokale Einstellungen unter /etc/server-tools werden nicht absichtlich geändert.

## Erfolgsprüfung

Nach der Ausführung prüft das Werkzeug manage-server-tools.sh status sowie den aktiven Scheduler und Wartungstimer. Der tatsächliche Empfang eines neuen Heartbeats muss anschließend separat anhand der Telemetriedaten geprüft werden.

Bei Fehlern:

    journalctl -u server-tools-scheduler.service -n 50 --no-pager
    tail -n 50 /var/log/server-tools/launcher.log
    bash /opt/server-tools/bootstrap/manage-server-tools.sh status

Bei fehlendem Checkout oder ungültiger Sync-Konfiguration ist eine gezielte manuelle Diagnose nötig. Das Werkzeug führt keine automatische Neuinstallation, keinen Branch-Wechsel und keinen expliziten repair-sync aus.

Die vollständigen Sicherheitsprüfungen für Checkout, Besitz und Dateirechte sowie die atomare Installation erfolgen weiterhin in bootstrap/manage-server-tools.sh. Siehe [Bootstrap und Migration](../../bootstrap/README.md).

Entscheidung: 2026-12-20 – explizite Launcher-Aktualisierung beibehalten; dieses Werkzeug vereinfacht die manuelle Reparatur.
