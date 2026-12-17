# Migration bestehender Installationen

Vor dem Entfernen ersetzter Komponenten die lokale Konfiguration und Funktion prüfen. Doppelte aktive Zeitpläne vermeiden.

## Vor Cleanup prüfen

- Scheduler läuft zuverlässig und gewünschte Gruppen sind lokal freigegeben.
- Debian-Update und Mount-Check wurden mindestens einmal erfolgreich über server-tools ausgeführt.
- Project-Zomboid-Updatecheck erkennt Server- und Modupdates wie erwartet.
- MQTT-Nachrichtenformat und lokale Publish-Konfiguration prüfen.
- MQTT-ACLs prüfen. Pi-hole-Publisher nach Synchronisierung neu starten, sofern er bereits läuft.
- Disk-Check-Queue bei Broker-Ausfall und Wiederverbindung mit unveränderter Event-ID prüfen (ohne destruktiven Datenträgertest).
- systemd-Units wurden per Dry-Run und anschließend kontrolliert geprüft.

## Manuelle Bereinigung ersetzter Komponenten

Erst danach können kontrolliert entfernt werden:

- alte fachliche Cron-Einträge,
- /opt/DebUpdate.h,
- /opt/mountcheck.sh,
- /opt/send2mqtt.sh,
- alte projektspezifische Zomboid-Helfer unter /mnt/steamcmd, soweit vollständig ersetzt.

Das Werkzeug `tools/legacy-check/` unterstützt die rein lesende Bestandsprüfung. Es löscht keine Dateien. Eine manuelle Entfernung erfordert die Prüfung aller verbleibenden Referenzen.
