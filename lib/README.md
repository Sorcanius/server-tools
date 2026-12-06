# lib

`mqtt.sh` erzeugt MQTT-Ereignisse (Schema 2) und den expliziten Datenbankvertrag `db` (Version 3 für neu erzeugte Ereignisse; V1/V2-Queue-Kompatibilität). `mqtt_topic` erzeugt einheitlich `home/device/server-tools/<service>/<category>/<fqdn>` und validiert die Topic-Segmente. `mqtt_build_event` erzeugt den vollständigen Payload; `mqtt_publish_prepared` liefert den tatsächlichen Publish-Status für persistente Queues. `mqtt_publish_event` ist der Best-effort-Pfad für reguläre Jobs. Siehe Haupt-README. Zugangsdaten bleiben lokal in `/etc/server-tools/credentials/mqtt.env`.

Zulässige Kategorien: `critical`, `error`, `warning`, `success`, `heartbeat`, `info`, `unknown`, `debug`. `debug` dient technischen Diagnoseinformationen; reguläre Heartbeats behalten die Kategorie `heartbeat`.

Neue und bestehende Sender verwenden den [Datenbankvertrag](../docs/database-contract.md). Die zentrale Zuordnung in mqtt.sh ist verbindlich; keine automatischen Präfixe oder generische Aufnahme beliebiger Details. Branch-Metadaten stammen aus dem tatsächlichen Checkout.
 
`device-id.sh` verwaltet die persistente UUID v4 und die root-publizierte Lesekopie. Initialisierung durch den Dispatcher; keine automatische Regeneration bei vorhandener Identität. Siehe Haupt-README.
