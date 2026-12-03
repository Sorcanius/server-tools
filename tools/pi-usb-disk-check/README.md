# pi-usb-disk-check

Werkzeug zur intensiven Prüfung von per USB/SATA angeschlossenen HDDs/SSDs auf einem Raspberry Pi bzw. Linux-System.

## Script

```text
/opt/server-tools/tools/pi-usb-disk-check/pi-usb-disk-check.sh
```

Das Tool führt SMART- und Oberflächentests aus und kann je nach Modus destruktiv arbeiten. Vor einem destruktiven Lauf muss sichergestellt sein, dass keine benötigten Daten auf dem Datenträger liegen.

MQTT-Credentials werden nicht im Repository gespeichert.

MQTT-Schema 2, Service `pi-usb-disk-check`, Topic `home/device/server-tools/pi-usb-disk-check/<category>/<fqdn>`: Schritte, Fortschritt, Fehler und Endberichte mit strukturierten Details und `db`-Spalten. Vollständige Ereignisse werden vor Veröffentlichung lokal in der MQTT-Queue gespeichert und mit gleicher Event-ID erneut gesendet. Alte Textmeldungen werden als `legacy_queue` markiert. Keine Änderung an den SMART- oder Oberflächentest-Algorithmen.

DB-Vertrag Version 2: siehe [Datenbankvertrag](../../docs/database-contract.md). Bereits gepufferte Version-1-Events werden beim Publish aus ihrem ursprünglichen Envelope neu projiziert; ID, Zeitstempel und übriger Envelope bleiben erhalten. Keine Änderung der gespeicherten Queue durch diese Projektion.
