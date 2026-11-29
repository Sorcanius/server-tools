# lib

Gemeinsam verwendbare Funktionen für server-tools.

- mqtt.sh – neues MQTT-Schema plus Legacy-Dual-Publishing während der Migration.
- send2mqtt-legacy.sh – stdin-kompatibler Übergangshelfer für bestehende Tools.

Beide Publish-Pfade verwenden denselben Satz Verbindungsdaten (MQTT_HOST, MQTT_PORT, MQTT_USER, MQTT_PASSWORD) ausschließlich lokal unter /etc/server-tools/credentials/mqtt.env. Die beiden Topic- und Payload-Schemata bleiben unverändert.
