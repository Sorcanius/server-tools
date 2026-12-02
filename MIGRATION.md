# Migration / Rollout-Checkliste

Die neuen Jobs werden zunächst parallel zu bestehenden Installationen getestet. Altlasten werden erst nach positiven Tests und beim beginnenden Rollout entfernt.

## Vor Cleanup prüfen

- Scheduler läuft zuverlässig und gewünschte Gruppen sind lokal freigegeben.
- Debian-Update und Mount-Check wurden mindestens einmal erfolgreich über server-tools ausgeführt.
- Project-Zomboid-Updatecheck erkennt Server- und Modupdates wie erwartet.
- MQTT-Schema 2 einschließlich db-Vertrag Version 1 wird korrekt empfangen.
- Node-RED verarbeitet `home/device/server-tools/<service>/<category>/<fqdn>` und speichert db-Spalten inklusive JSONB korrekt. Die Subscription `home/device/server-tools/#` bleibt unverändert. Spezifische alte Kategorie-Subscriptions und MQTT-ACLs prüfen. Pi-hole-Publisher nach Synchronisierung neu starten, sofern er bereits läuft. Alte externe Sender/Empfänger separat prüfen.
- Disk-Check-Queue bei Broker-Ausfall und Wiederverbindung mit unveränderter Event-ID prüfen (ohne destruktiven Datenträgertest).
- systemd-Units wurden per Dry-Run und anschließend kontrolliert geprüft.

## Später automatisierbare Altlasten

Erst danach können kontrolliert entfernt werden:

- alte fachliche Cron-Einträge,
- /opt/DebUpdate.h,
- /opt/mountcheck.sh,
- /opt/send2mqtt.sh,
- alte projektspezifische Zomboid-Helfer unter /mnt/steamcmd, soweit vollständig ersetzt.

Die Bereinigung soll als eigener Migrationsschritt mit Bestandsprüfung/Dry-Run umgesetzt werden; sie ist noch nicht aktiv.

- Heartbeat-Kategorienumstellung: `home/device/server-tools/heartbeat/info/<fqdn>` ersetzt `heartbeat/heartbeat/<fqdn>`; auch `details.category` und `db.details_category` lauten nun `info`. Spezifische Node-RED-Filter und Broker-ACLs prüfen. Bestehende Daten behalten ihre historische Kategorie. `debug` ist als neue Kategorie zulässig.
