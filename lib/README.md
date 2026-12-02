# lib

`mqtt.sh` erzeugt MQTT-Ereignisse (Schema 2) und den expliziten Datenbankvertrag `db` (Version 1). `mqtt_topic` erzeugt einheitlich `home/device/server-tools/<service>/<category>/<fqdn>` und validiert die Topic-Segmente. `mqtt_build_event` erzeugt den vollständigen Payload; `mqtt_publish_prepared` liefert den tatsächlichen Publish-Status für persistente Queues. `mqtt_publish_event` ist der Best-effort-Pfad für reguläre Jobs. Siehe Haupt-README. Zugangsdaten bleiben lokal in `/etc/server-tools/credentials/mqtt.env`.

Zulässige Kategorien: `debug`, `info`, `success`, `warning`, `error`, `critical`, `unknown`. Heartbeat ist ausschließlich ein Servicename; reguläre Heartbeat-Ereignisse verwenden `info`. Die alte Kategorie `heartbeat` wird bei neuen und vorbereiteten Events abgelehnt.
