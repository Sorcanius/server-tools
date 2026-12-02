# lib

`mqtt.sh` erzeugt MQTT-Ereignisse (Schema 2) und den expliziten Datenbankvertrag `db` (Version 1). `mqtt_build_event` erzeugt den vollständigen Payload; `mqtt_publish_prepared` liefert den tatsächlichen Publish-Status für persistente Queues. `mqtt_publish_event` ist der Best-effort-Pfad für reguläre Jobs. Siehe Haupt-README. Zugangsdaten bleiben lokal in `/etc/server-tools/credentials/mqtt.env`.
