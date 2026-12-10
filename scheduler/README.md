# scheduler

Zentrale Jobsteuerung für server-tools.

Der unabhängige server-tools-Launcher wird minütlich aufgerufen. bootstrap/dispatch.sh startet anschließend den Scheduler. Fachliche Jobs bekommen deshalb keine eigenen Cron-Einträge mehr.

Zentrale Definitionen: /opt/server-tools/config/jobs.conf

Lokale Gruppenfreigabe: /etc/server-tools/scheduler/scheduler-groups.conf

Lokale Overrides: /etc/server-tools/scheduler/jobs.local.conf

Alle Gruppen werden bei erstmaligem Auftreten lokal als disabled ergänzt. Dadurch aktiviert eine GitHub-Änderung keine neue Geräte-Rolle automatisch.

## Defaults (aktueller Laufzeitstand, vor Jitter-Migration)

- debian-update: 04:00 Uhr, Delay 0-7200 s, Gruppe base.
- mount-check: stündlich, Delay 0-300 s, Gruppe base.
- project-zomboid-update: Minute 25 und 55, 24/7, kein Delay, Gruppe project-zomboid.

## Lokale Overrides (aktueller Laufzeitstand)

Unterstützt werden:

- <job>.enabled=true|false
- <job>.schedule=<5-field cron expression>
- <job>.random_delay=<seconds>
- <job>.timeout=<seconds; 0 = unbegrenzt>
- <job>.user=<local user>

Ein Job-Override aktiviert keine lokal deaktivierte Gruppe.

## Verhalten (aktueller Laufzeitstand)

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

Zwei zentrale Default-Parameter mit gültigen lokalen Overrides (vorgesehene Scheduler-Konfiguration). Nutzerentscheidung: verständliche Erläuterungen direkt in der zentralen Konfigurationsvorlage und bei der erstmaligen Erstellung/Ergänzung der verwalteten lokalen Konfiguration übernehmen; bestehende Kommentare und aktive Werte nach Konfigurationsstandard erhalten.

Nutzerentscheidung (2026-12-09): vereinfachte Parametrisierung ersetzt den bisherigen Entwurf mit damping_factor und separater 50%-Korrektur. Konfigurationsvorlage mit verständlichen englischen Kommentaren:

```ini
# Upper asymptotic limit of the start delay in seconds.
# Increase for longer delays.
# Decrease for shorter delays.
# 0 disables automatic delays.
asymptotic_time_limit=7200

# Damping multiplier (minimum: 1).
# Increase for shorter delays.
# Decrease for longer delays.
# Effective damping in seconds = asymptotic_time_limit * damping_multiplier.
#
# Maximum delay relative to the job interval (upper bound):
# Multiplier 1: up to 100%
# Multiplier 2: up to 50%
# Multiplier 3: up to 33.3%
# Multiplier 4: up to 25%
# The actual percentage decreases for longer job intervals.
#
# Reference points for the maximum delay (before rounding):
# - At interval 0: delay is 0.
# - For very short intervals: delay is approximately
#   interval / damping_multiplier.
# - At interval = asymptotic_time_limit * damping_multiplier:
#   delay = 0.5 * asymptotic_time_limit.
# - As interval approaches infinity:
#   delay approaches asymptotic_time_limit.
# These reference points apply when asymptotic_time_limit > 0.
# Example with 7200 and 3: a 6-hour interval gives a 1-hour maximum delay.
damping_multiplier=3
```

Für das nominelle Intervall T > 0 in Sekunden, die asymptotische Obergrenze A >= 0 in Sekunden und den dimensionslosen Multiplikator M >= 1 gilt D = A*M und J(T) = floor(A*T/(A*M+T)). A=0 deaktiviert die automatische Verzögerung. J ist obere Grenze, nicht der tatsächliche Startoffset. Für A > 0 liegt J vor Abrundung stets unter A und unter T/M; der relative Anteil sinkt mit T. Die frühere 50%-Grenze gilt bei M >= 2, nicht allgemein bei M >= 1. Keine zusätzliche versteckte Begrenzung auf 50%. Auslegung: M < 1 oder nichtnumerische/negative/ungültige Werte als Konfigurationsfehler behandeln; gültige lokale Werte nicht überschreiben. Zulässige numerische Präzision und Implementierungsgrenzen noch festlegen und testen. Kein Float-Overflow oder Rundungsüberschreiten. Mit Defaults: T=60 -> 19 s; T=300 -> 98 s; T=1800 -> 553 s; T=3600 -> 1028 s; T=86400 -> 5760 s. 

### Verbindliche Standard-/Override-Regel (präzisiert 2026-12-09)

Die Funktion gilt als gemeinsamer Standard für **alle** Jobs ohne aktiven lokalen Delay-Override. Sämtliche zentralen numerischen jobbezogenen Verzögerungsdefaults entfallen bei der Implementierung, ausdrücklich auch Debian-Update (bisher 7200 s) und Mount-Check (bisher 300 s). Keine zentrale Sonderbehandlung für einzelne Jobs. Nominale Cron-Pläne, Gruppen und Timeouts bleiben davon unberührt. Ein täglicher Debian-Update-Job um 04:00 hat mit den neuen allgemeinen Defaults eine maximale Verzögerung von 5760 s (96 min), statt zwei Stunden.

Lokale manuelle Overrides verwenden weiterhin ausschließlich ganzzahlige Sekunden im bisherigen Schlüssel `<job>.random_delay`: 0 = aus; positive Zahl = individuelle obere Grenze. Kein mathematischer Ausdruck und kein notwendiger aktiver auto-Eintrag. Ohne aktiven Override automatisch berechnen. Gültige bestehende aktive numerische Overrides bleiben unverändert und werden nicht durch die Formel oder deren relative Obergrenze reduziert; auskommentierte historische Zahlen sind keine Overrides. Die interne Repräsentation des automatischen Standards (z.B. auto-Sentinel) darf die Bedienung nicht erschweren. Migrationslogik darf numerische Schlüssel nicht als veraltet deaktivieren. Beispiel, nur bei bewusstem lokalem Bedarf:

```ini
# Ohne aktiven Eintrag gilt die allgemeine Funktion.
# Beispiel: individuelles maximales Wartungsfenster, in Sekunden.
# debian-update.random_delay=7200
# Beispiel: keine Startverzögerung.
# heartbeat.random_delay=0
```

Die Beispiele sind keine aktiven Defaults. Die Erklärung zur automatischen Berechnung und zur numerischen Override-Semantik auch im erzeugten lokalen Konfigurationskopf bzw. bei neu ergänzten Einstellungen verfügbar machen. Die Migrationsumsetzung muss die vorhandenen Konfigurationsbibliothek-Regeln einhalten. Als noch zu prüfende interne Umsetzung kann das zentrale random_delay-Feld einheitlich auto enthalten oder entfallen, solange lokale numerische Overrides gültig bleiben. Auto verwendet das effektive nominelle Intervall einschließlich lokaler Cron-Overrides. Nicht gleichmäßige Cron-Zeitpläne haben kein einzelnes T; keinen erfundenen Zeitraum anwenden. Konkrete Fallback-/Fehlerpolitik dafür vor Aktivierung festlegen. Vorschlag für auto: stabiler pseudozufälliger Offset pro Installation (UUID) und Jobname innerhalb [0,J]; keine feste Anzahl Geräte. Bestehendes explizites Random-Delay-Verhalten nicht ungefragt ändern.

### Implementierungs- und Abnahmebedarf

- Der aktuelle Launcher und Scheduler laufen minütlich. run-scheduler.sh berechnet pending-Due sekundengenau, prüft aber nur beim nächsten Dispatch und kann den alten pending-Slot vor seiner Ausführung durch einen neuen Cron-Slot ersetzen. Bei minütlichen Jobs mit Delay ist daher ein bloßer Wechsel des Defaults von 0 auf einen positiven Wert nicht ausreichend und kann zu ausbleibenden Läufen führen.
- Vor Aktivierung sekundengenaue, unabhängige Job-Fälligkeit robust umsetzen; keine Wartezeit im Launcher oder unter Repository-/Job-Lock. Verzögerte Jobs dürfen nicht unbemerkt durch nächste Slots überschrieben werden. Opt-in/Deaktivierung, aktuelle sichere Konfiguration, Checkout-Integrität, Überschneidungsschutz, Neustart/Catch-up und verspäteten Dispatch berücksichtigen.
- Offline-Tests für Formel, Grenzwerte (A=0, M=1, M<1), lokale Overrides, konstante und unregelmäßige Intervalle, fällige Pending-Slots, keine Doppelstarts, geänderte Job-Freigaben, Neustart und Zeitabweichungen. Danach kontrollierte Live-Abnahme auf development, insbesondere Heartbeat ohne Messlücken. Nominelles interval_s bleibt das Sollintervall, nicht die Verzögerung. Fehlende-Meldungen-Auswertung muss tatsächliche zulässige Zeitabweichung berücksichtigen.
- Erst nach Live-Abnahme die Funktion für alle Jobs ohne aktiven lokalen Delay-Override als allgemeinen Default aktivieren; dabei alle zentralen numerischen Verzögerungsdefaults entfernen. Keine ungetestete Aktivierung durch automatischen Sync. Bestehende numerische Defaults und Laufzeitverhalten sind in diesem Dokumentationsschritt unverändert.

## Beschlossen – Job-Telemetrie und Ausführungskorrelation (2026-12-10)

Anforderungen für die nächste Entwicklung, noch keine Implementierung und kein verbindlich erweiterter DB-Vertrag. Ziel: Empfänger können Ausführung, fachliches Ergebnis und Kommunikationsausfall unabhängig bewerten. Keine lokale Incident-Historie.

- Jeder Heartbeat übermittelt künftig einen vollständigen Snapshot der effektiven Jobkonfiguration, einschließlich deaktivierter Jobs und lokal deaktivierter Gruppen. Berücksichtigt werden zentrale Defaults und aktive lokale Overrides. Pro Job mindestens stabile Job-ID, zugehöriger MQTT-Servicename, effektives enabled, Cron-Zeitplan, nominelles interval_s (null bei unregelmäßigem Plan), maximale Startverzögerung max_delay_s, Quelle der Verzögerung (auto/Override), timeout_s und erwartete maximale Laufzeit expected_duration_s. Eindeutige Zeitzone für Cron-Auswertung übermitteln; UTC für Ereigniszeitpunkte. Jobnamen und Servicenamen dürfen verschieden sein. Kein Geheimnis im Snapshot. Vollständigkeit/Versionierung des Snapshots und Verhalten bei fehlender Konfiguration spezifizieren.
- Alle aktivierten periodischen Scheduler-Jobs müssen pro Ausführung eine Ergebnismeldung erzeugen, auch ohne Änderungen, bei nicht unterstützter Funktion oder bewusstem Überspringen. Kein optionaler event-only/none-Modus für Scheduler-Jobs. Dauerhafte Dienste/manuelle Tools ohne Scheduler fallen nicht automatisch unter diese Regel. Lokale Gruppenfreigabe und explizite Deaktivierung bleiben möglich. Der bisherige Non-PVE-Skip ohne PVE-Ausgabe muss im neuen Modell als Skip erkennbar sein.
- Korrelation: Scheduler erzeugt pro geplantem Ausführungsversuch eine run_id (UUID), übergibt sie sowie job_id und scheduled_at an den Job. Fachliche Meldungen einer Ausführung teilen run_id, behalten aber jeweils eigene event_id. started_at und finished_at sind tatsächliche UTC-Zeitpunkte, nicht erfundene Werte für nicht gestartete Jobs. Fehlende Zeitwerte bei früheren Lebenszyklusphasen bleiben null/fehlend gemäß Vertrag. Mehrere Meldungen oder MQTT-Duplikate dürfen nicht mehrere Läufe vortäuschen.
- run_status: running, success, failed, timeout, skipped. Scheduler erzeugt logisch genau eine terminale Abschlussmeldung pro geplantem Ausführungsversuch, auch bei Timeout, Skriptabbruch oder Überschneidungssperre. Zustellung kann scheitern oder dupliziert werden; logische Eindeutigkeit und Idempotenz sind keine Exactly-once-Netzgarantie. Unvermeidbare Prozess-/Hostabbrüche können Abschlussmeldung verhindern; Empfänger erkennen Ausbleiben. Ausführungsstatus getrennt vom fachlichen Ergebnis/Severity: technisch erfolgreicher Collector darf Critical melden. Ein Scheduler-Abschluss allein beweist nicht den Empfang des fachlichen Messergebnisses.
- timeout_s bleibt technische Abbruchgrenze; 0 = unbegrenzt. expected_duration_s ist unabhängig davon eine beobachtende Soll-Laufzeit ohne Eingriff; lokal überschreibbar. Bei fehlender endlicher Soll-Laufzeit zumindest Start überwachen. Keine automatische Unterbrechung eines Paketupgrades allein wegen Laufzeitwarnung. Der aktuelle Runner startet timeout erst nach Repository-/Job-Lock beim Aufruf des Skripts; TERM nach timeout_s, KILL 60 s später bei Bedarf. Zomboid-Updatecheck behält 1800 s; betroffen ist das Prüf-/Countdown-/Restart-Anforderungsskript, nicht die separat von systemd verwaltete Spielserverlaufzeit. Die zusätzliche Grace-Zeit, Lock-Wartezeit und tatsächliche Startverzögerung müssen bei Abschlussüberwachung berücksichtigt werden.
- Empfänger berechnen Soll-Ausführungen anhand des effektiven Cron-Plans, der Zeitzone und der zulässigen Verzögerungen. Bei planmäßiger Deaktivierung keine neuen Ausführungen erwarten; Konfigurationswechsel wirken auf zukünftige Slots, nicht rückwirkend. Unregelmäßige Cron-Pläne, Sommerzeit, Catch-up, bereits versäumte Slots, verspätete Events, Restart, Job-Entfernung und fehlende Statusmeldungen explizit testen. Keine lokale Incident-Zuordnung.
- Konkrete Feldnamen/Typen, Lifecycle-Event-Service/Topic, Übergabe an unprivilegierte Jobs, optionale manuelle Läufe, Zuordnung fachlicher Ergebnisse zu Abschlussmeldungen, dauerhafte Queue/Retry-Semantik und Versionsübergang sind Implementierungsaufgaben. Gemeinsame Output-Schnittstelle, DB-Feldfreigabe und Tests ergänzen; bestehende V3-Serialisierung komplexer Felder und alte Queues beachten. Vor Aktivierung Empfängerkompatibilität und Offline-/Integrationstests prüfen. Keine automatische DDL oder zusätzliche Empfängerpflicht ohne Migration.

Die bisherigen numerischen Defaults und Laufzeitpfade werden durch diese Dokumentation nicht geändert. Die automatische Jitter-Migration einschließlich Pending-Slot-Problem bleibt eigener Blocker.
