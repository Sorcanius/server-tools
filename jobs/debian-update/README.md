# debian-update

Generischer Debian-Updatejob. Die Fachlogik enthält bewusst keinen eigenen Sleep/Random-Delay; Zeitplan und Verteilung werden vom server-tools-Scheduler gesteuert.

Standard: täglich 04:00 Uhr mit bis zu 7200 Sekunden zufälligem Delay, also effektiv 04:00-06:00 Uhr.

Die bisherige Updatefolge wird zunächst beibehalten: `apt update`, `full-upgrade`, `upgrade`, `dist-upgrade`, `autoremove`.

MQTT-Service `debian-update` verwendet ausschließlich Schema 2 mit `db`. Erfolg enthält `details.updated`, Fehler enthalten `details.step` und `details.error`.
