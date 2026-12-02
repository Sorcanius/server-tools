# pihole-dns2mqtt

Überträgt ausgewählte Pi-hole-DNS-Ereignisse als JSON an MQTT.

## Script

```text
/opt/server-tools/services/pihole-dns2mqtt/pihole-dns2mqtt.sh
```

## Credentials

```text
/etc/server-tools/credentials/mqtt.env
```

Die Credential-Datei wird mit `/opt/server-tools/bootstrap/setup-mqtt-env.sh` angelegt.

## MQTT

MQTT-Schema 2: `home/device/server-tools/pihole-dns2mqtt/info/<fqdn>`, Service `pihole-dns2mqtt`. Beide bisherigen Streams werden mit `details.target` (`unbound` oder `pihole`) unterschieden. `db` enthält die gemeinsamen Felder und die DNS-Felder mit `details_`-Präfix. Der permanente QoS-0-Publisher bleibt erhalten. Bestehende Empfänger des alten Pi-hole-Topics müssen angepasst werden.

Lokale Credentials oder Laufzeitdaten gehören nicht in diesen Ordner.


## Ausführungsbenutzer

Der Dienst soll nicht als root laufen. Bei einer systemd-Installation ist `User=server-tools` vorgesehen. Benötigter Lesezugriff auf Pi-hole-Logs soll gezielt über Gruppenrechte/SupplementaryGroups vergeben werden, statt den gesamten Prozess mit Root-Rechten zu starten.
