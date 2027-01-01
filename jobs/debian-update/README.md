# debian-update

Generischer Debian-Updatejob. Führt Paketaktualisierungen einschließlich
System-Upgrades und Bereinigung automatisch aus und meldet das Ergebnis.
Es handelt sich um einen verändernden Wartungsjob, nicht um eine reine
Update-Prüfung.

## Betrieb und Aktivierung

Gruppe `base`, täglich nominell 04:00 Uhr (Cron `0 4 * * *`), als root.
Zentraler Fallback-Random-Delay bis 7200 s (bei deaktivierter automatischer
Startverzögerung; dann 04:00–06:00 Uhr ohne lokale Overrides), Timeout 0
(unbegrenzt), Job-Run-Telemetrie true. Kein eigener Sleep/Random-Delay.
[Lokale Job-Konfiguration](../README.md#betrieb-und-konfiguration).
Bei gewünschtem Verzicht auf automatische Paketupdates lokal
`debian-update.enabled=false` in jobs.local.conf setzen, ohne Heartbeat
oder die ganze base-Gruppe abzuschalten.

## Datenquellen und Ablauf

[run.sh](run.sh) verwendet die auf dem Gerät konfigurierte APT-Paketverwaltung,
Paketquellen (sources.list und sources.list.d), heruntergeladene Paketlisten
und lokale dpkg-/APT-Zustandsdaten. Die Folge bleibt bewusst unverändert:

1. `apt update`
2. `apt full-upgrade -y`
3. `apt upgrade -y`
4. `apt dist-upgrade -y`
5. `apt autoremove -y`

Der Job setzt `DEBIAN_FRONTEND=noninteractive`. Bei einem fehlgeschlagenen
Befehl wird abgebrochen, der Schritt und der stderr-Auszug bis 4000 Zeichen
werden gemeldet (mit Fehlertext-Fallback, wenn stderr leer ist).
Normale Befehlsausgabe und Fehlerausgabe landen zunächst in temporären
Dateien unter /tmp, die beim Beenden entfernt werden. Bereits durchgeführte
Paketänderungen werden nicht zurückgerollt. Benötigt root, funktionsfähige APT-
Konfiguration, Paketquellen/Netzwerkzugriff, freien Speicher und die
installierte MQTT-Bibliothek.
Die Erkennung stützt sich auf die tatsächlichen Exitcodes der APT-Befehle;
insbesondere ein apt update mit Warnungen, das trotzdem 0 liefert, wird
vom Job nicht als Fehler erkannt. Kein zusätzlicher strikter APT-Fehlermodus,
kein automatischer Neustart des Systems.

## MQTT-Ausgabe

`home/device/server-tools/debian-update/<category>/<fqdn>`
(Schema 2; bei neuen Ereignissen db_version 3).
Erfolg `success`, Exitcode 0, `details.updated=true`; Fehler `error` mit
fehlgeschlagenem Schritt `details.step` und Fehlertext `details.error`.
Diese fachlichen Felder sind in `db` projiziert.
Erfolg bedeutet erfolgreiche Befehlsfolge, nicht zwingend dass Pakete
aktualisiert wurden; der Job zählt keine Pakete. Keine Paketliste im
fachlichen Ereignis, keine direkte Datenbankverbindung.
Reguläre MQTT-Zustellung ist best effort.

## Diagnose und manuelle Ausführung

```bash
sudo tail -n 50 /var/log/server-tools/jobs/debian-update.log
apt list --upgradable
sudo dpkg --audit
```

Die Paketliste zeigt den aktuellen lokal bekannten Stand; sie aktualisiert
keine Paketquellen. Bevorzugter echter Wartungslauf über den Job-Runner (Monitoring-Resetter ab 1.2.0):

```bash
sudo bash /opt/server-tools/tools/system-failed/monitoring-reset.sh check debian-update
sudo bash /opt/server-tools/tools/system-failed/monitoring-reset.sh check debian-update --apply
```

Der erste Aufruf zeigt die Vorschau; der zweite führt die vollständige Paketwartung
ohne Änderung des Zeitplans mit Job-Sperre und Lifecycle-Telemetrie aus.
Auch deaktivierte Jobs sind für die bewusst bestätigte Einmalausführung verfügbar.

Alternativ direkter echter Wartungslauf auf einem installierten
Zielsystem (nicht parallel zur regulären Ausführung oder anderen Paketjobs,
nur bei beabsichtigtem Upgrade):

```bash
sudo /opt/server-tools/jobs/debian-update/run.sh
```

Dieser direkte Lauf führt **alle Paketänderungen** aus und versucht die
fachliche MQTT-Meldung; kein Dry-run, keine Scheduler-Sperre und keine
automatische Job-Run-Telemetrie des Runners.
