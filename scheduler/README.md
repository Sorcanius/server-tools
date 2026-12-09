# scheduler

Zentrale Jobsteuerung für server-tools.

Der unabhängige server-tools-Launcher wird minütlich aufgerufen. bootstrap/dispatch.sh startet anschließend den Scheduler. Fachliche Jobs bekommen deshalb keine eigenen Cron-Einträge mehr.

Zentrale Definitionen: /opt/server-tools/config/jobs.conf

Lokale Gruppenfreigabe: /etc/server-tools/scheduler/scheduler-groups.conf

Lokale Overrides: /etc/server-tools/scheduler/jobs.local.conf

Alle Gruppen werden bei erstmaligem Auftreten lokal als disabled ergänzt. Dadurch aktiviert eine GitHub-Änderung keine neue Geräte-Rolle automatisch.

## Defaults

- debian-update: 04:00 Uhr, Delay 0-7200 s, Gruppe base.
- mount-check: stündlich, Delay 0-300 s, Gruppe base.
- project-zomboid-update: Minute 55 von 00 bis 16 Uhr, kein Delay, Gruppe project-zomboid.

## Lokale Overrides

Unterstützt werden:

- <job>.enabled=true|false
- <job>.schedule=<5-field cron expression>
- <job>.random_delay=<seconds>
- <job>.timeout=<seconds; 0 = unbegrenzt>
- <job>.user=<local user>

Ein Job-Override aktiviert keine lokal deaktivierte Gruppe.

## Verhalten

- Random-Delay wird pro Ausführung neu bestimmt.
- Catch-up nach Downtime innerhalb eines 24-h-Fensters.
- Überschneidende Läufe desselben Jobs werden per Lock übersprungen.
- Jobs laufen asynchron, damit lange Jobs den minütlichen Launcher nicht blockieren.
- Logs: /var/log/server-tools/jobs/<job>.log
- State: /var/lib/server-tools/scheduler/


## Ausführungsbenutzer

Neue Jobs sollen standardmäßig als `server-tools` laufen. `run-job.sh` verwendet deshalb `server-tools` als Default, wenn kein Benutzer angegeben ist.

Nur Jobs, die tatsächlich privilegierte Operationen benötigen, werden explizit mit `user=root` definiert. Aktuell betrifft das Debian-Update, Mount-Check und den Project-Zomboid-Updatecheck.

## Effektive Zeitplan-Metadaten

Der Scheduler ermittelt aus der wirksamen Job-Konfiguration das nominelle Intervall gleichmäßiger täglicher Cron-Slots und übergibt es dem Job-Runner. Der Runner stellt `SERVER_TOOLS_JOB_INTERVAL_SECONDS` bereit; bei unregelmäßigen Zeitplänen oder unbekanntem Kontext gilt `null`. Heartbeat übernimmt diesen Wert in `details.interval_seconds` und `db.interval_s`. Lokale Overrides wirken damit auch auf die Telemetrie. Zeitpläne und Startverhalten werden nicht verändert. Das Intervall ist kein Messwert für tatsächliche Ausführungsabstände.

## Beschlossen – automatische degressive Startverzögerung (2026-12-09)

Soll-Entwurf, noch nicht implementiert oder aktiviert. Ziele: Lastspitzen auf Geräten, Cluster-Diensten, MQTT und Empfänger verteilen; keine Kenntnis der Teilnehmeranzahl, keine zentrale Koordination, keine neuen MQTT-Topics. Datenhaltung separat optimieren.

Zwei zentrale Default-Parameter mit gültigen lokalen Overrides (vorgesehene Scheduler-Konfiguration):

```ini
asymptotic_time_limit=3600
damping_factor=9000
```

Für das nominelle Intervall T in Sekunden, die asymptotische Obergrenze A und die Dämpfung D gilt die vereinbarte Sättigungsfunktion. Auslegung der zuvor vorgeschlagenen 50%-Grenze: effektives D = max(D, 2*A); J(T) = floor(A*T/(D_eff+T)). A und D sind frei wählbare positive ganzzahlige Sekunden; ungültige Datentypen, nichtpositive D oder negative A sind Fehler. A=0 kann die automatische Verzögerung deaktivieren; eine individuelle 0 bleibt der explizite Job-Opt-out. Bei gültigen, aber zu kleinen D nur die effektive Dämpfung erhöhen, A unverändert lassen. Keine automatische Umschreibung der lokalen Datei; effektive Werte und Korrektur transparent in Status/Diagnose ausgeben. Die konkrete Validierung der Null-Grenzfälle und numerische Obergrenzen in Implementierung und Tests absichern. J ist obere Grenze, nicht die tatsächliche Verzögerung. Mit Defaults: T=60 -> floor(23,84)=23 s; T=300 -> 116 s; T=1800 -> 600 s; T=86400 -> 3260 s. J wächst monoton, bleibt unter A und höchstens T/2. Kein Float-Overflow oder Rundungsüberschreiten; ganzzahlige Berechnung möglich.

Vorgesehene Kompatibilität: bestehendes Feld random_delay mit auto (Funktionswert), 0 (aus), positiver Ganzzahl (expliziter Maximalwert) erweitern. Bestehende aktive numerische Overrides und explizite Wartungsfenster erhalten, insbesondere Debian-Update mit 7200 s. Auto verwendet das effektive nominelle Intervall einschließlich lokaler Cron-Overrides. Nicht gleichmäßige Cron-Zeitpläne haben kein einzelnes T; keinen erfundenen Zeitraum anwenden. Konkrete Fallback-/Fehlerpolitik dafür vor Aktivierung festlegen. Vorschlag für auto: stabiler pseudozufälliger Offset pro Installation (UUID) und Jobname innerhalb [0,J]; keine feste Anzahl Geräte. Bestehendes explizites Random-Delay-Verhalten nicht ungefragt ändern.

### Implementierungs- und Abnahmebedarf

- Der aktuelle Launcher und Scheduler laufen minütlich. run-scheduler.sh berechnet pending-Due sekundengenau, prüft aber nur beim nächsten Dispatch und kann den alten pending-Slot vor seiner Ausführung durch einen neuen Cron-Slot ersetzen. Bei minütlichen Jobs mit Delay ist daher ein bloßer Wechsel des Defaults von 0 auf einen positiven Wert nicht ausreichend und kann zu ausbleibenden Läufen führen.
- Vor Aktivierung sekundengenaue, unabhängige Job-Fälligkeit robust umsetzen; keine Wartezeit im Launcher oder unter Repository-/Job-Lock. Verzögerte Jobs dürfen nicht unbemerkt durch nächste Slots überschrieben werden. Opt-in/Deaktivierung, aktuelle sichere Konfiguration, Checkout-Integrität, Überschneidungsschutz, Neustart/Catch-up und verspäteten Dispatch berücksichtigen.
- Offline-Tests für Formel, Grenzwerte, automatische Korrektur, lokale Overrides, konstante und unregelmäßige Intervalle, fällige Pending-Slots, keine Doppelstarts, geänderte Job-Freigaben, Neustart und Zeitabweichungen. Danach kontrollierte Live-Abnahme auf development, insbesondere Heartbeat ohne Messlücken. Nominelles interval_s bleibt das Sollintervall, nicht die Verzögerung. Fehlende-Meldungen-Auswertung muss tatsächliche zulässige Zeitabweichung berücksichtigen.
- Erst nach Live-Abnahme auto als allgemeiner Default aktivieren; keine ungetestete Aktivierung durch automatischen Sync. Bestehende numerische Defaults und Laufzeitverhalten sind in diesem Dokumentationsschritt unverändert.
