# lib

`mqtt.sh` erzeugt MQTT-Ereignisse (Schema 2) und das strukturierte Nachrichtenfeld `db` (Version 3 für neu erzeugte Ereignisse; V1/V2-Queue-Kompatibilität). `mqtt_topic` erzeugt einheitlich `home/device/server-tools/<service>/<category>/<fqdn>` und validiert die Topic-Segmente. `mqtt_build_event` erzeugt den vollständigen Payload; `mqtt_publish_prepared` liefert den tatsächlichen Publish-Status für persistente Queues. `mqtt_publish_event` ist der Best-effort-Pfad für reguläre Jobs. Siehe Haupt-README. Zugangsdaten bleiben lokal in `/etc/server-tools/credentials/mqtt.env`.

Die MQTT-Bibliothek liest die lokale Credential-Konfiguration einmal pro Prozess über den geschützten Konfigurationsparser ein und extrahiert die fünf Werte gemeinsam. Neu erzeugte Ereignisse verwenden einen gemeinsamen Erfassungszeitpunkt für UTC, Ortszeit, Zeitzonenoffset und den Zeitanteil der Event-ID. Vorbereitete Ereignisse werden in einem JSON-Durchlauf geprüft; V2/V3 bleiben beim erneuten Versand unverändert, V1 wird aus dem ursprünglichen Ereignis migriert.

Zulässige Kategorien: `critical`, `error`, `warning`, `success`, `heartbeat`, `info`, `unknown`, `debug`. `debug` dient technischen Diagnoseinformationen; reguläre Heartbeats behalten die Kategorie `heartbeat`.

Neue und bestehende Sender verwenden das im Haupt-README beschriebene Nachrichtenformat. Die zentrale Zuordnung in mqtt.sh ist verbindlich; keine automatischen Präfixe oder generische Aufnahme beliebiger Details. Branch-Metadaten stammen aus dem tatsächlichen Checkout.
 
`device-id.sh` verwaltet die persistente UUID v4 und die root-publizierte Lesekopie. Initialisierung durch den Dispatcher; keine automatische Regeneration bei vorhandener Identität. Siehe Haupt-README.
