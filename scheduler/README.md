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

Soll-Entwurf; isolierte Berechnungsgrundlage implementiert, noch nicht in den Dispatcher integriert oder aktiviert. Ziele: Lastspitzen auf Geräten, Cluster-Diensten, MQTT und Empfänger verteilen; keine Kenntnis der Teilnehmeranzahl, keine zentrale Koordination, keine neuen MQTT-Topics. Datenhaltung separat optimieren.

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

Die Beispiele sind keine aktiven Defaults. Die Erklärung zur automatischen Berechnung und zur numerischen Override-Semantik auch im erzeugten lokalen Konfigurationskopf bzw. bei neu ergänzten Einstellungen verfügbar machen. Die Migrationsumsetzung muss die vorhandenen Konfigurationsbibliothek-Regeln einhalten. Als noch zu prüfende interne Umsetzung kann das zentrale random_delay-Feld einheitlich auto enthalten oder entfallen, solange lokale numerische Overrides gültig bleiben. Auto verwendet das effektive nominelle Intervall einschließlich lokaler Cron-Overrides. Bei unregelmäßigen Cron-Zeitplänen ist T für die Delay-Formel der kürzeste reguläre Abstand zwischen zwei aufeinanderfolgenden geplanten Slots des effektiven Plans, nicht ein wechselnder Abstand pro Lauf. Beispiel Montag/Freitag zur gleichen Uhrzeit: T=3 Tage, J=6646 s. Dieser feste Berechnungswert ist vom bisherigen gleichmäßigen `interval_s` zu unterscheiden (bei unregelmäßigen Plänen weiterhin null). Die genaue Kalender-/Sommerzeitbehandlung und Berechnungsgrenzen sind vor Aktivierung zu testen; kein erfundener Fallback bei nicht bestimmbaren Zeitplänen. Bestehendes explizites Random-Delay-Verhalten nicht ungefragt ändern.

### Beschlossen – deterministischer Geräteoffset und Dispatch (2026-12-10)

- Aus der kanonischen Geräte-UUID einen stabilen ganzzahligen Prozentfaktor P = SHA256(UUID) als nichtnegative Ganzzahl modulo 101 bilden (0 bis 100 einschließlich, näherungsweise gleichverteilt). Derselbe Faktor gilt für alle automatisch verzögerten Jobs des Geräts, unabhängig vom Jobnamen. Tatsächliche automatische Verzögerung d = floor(J(T)*P/100); 0 bedeutet sofort, 100 die volle errechnete Grenze. Beispiel T=60 s, J=19 s, P=80 ergibt 15 s. Konstante UUID und wirksame Konfiguration ergeben einen konstanten Offset und erhalten die nominalen Abstände; tatsächliche Laufzeiten können durch Last, Sperren oder Ausfälle abweichen. Keine Gerätekoordination, keine zusätzliche persistente Delay-Konfiguration oder gerätespezifische zentrale Zeitpläne. Manuelle numerische Random-Delay-Overrides behalten ihre bisherige Semantik.
- Minütlichen Scheduler beibehalten. Für automatische Verzögerungen d in ganze Minuten q=d//60 und Rest r=d%60 zerlegen. Gegen den nominellen Cron-Slot der aktuellen Minuten-Grenze minus q Minuten prüfen. Nur bei Treffer den asynchronen Starter bis zum tatsächlichen Zielzeitpunkt warten lassen (bei pünktlichem Dispatch höchstens 59 s; innerhalb der Minute bereits verstrichene Sekunden abziehen). Beispiel d=756 s: der Dispatch um 04:12 prüft 04:00 und startet um 04:12:36. Auch mehrstündige Verzögerungen erfordern keinen lange wartenden Prozess.
- Wartezeit nicht im Scheduler und nicht unter Repository-/Job-Sperren; vor dem wirklichen Start aktuelle Freigabe, sichere Konfiguration und Checkout erneut prüfen. Bestehenden Doppelstartschutz und Catch-up auf den nominellen Slot und dessen effektive Fälligkeit abstimmen. Kein neuer persistenter Pending-State für automatische Offsets, keine dauerhaft laufende zusätzliche Scheduler-Instanz. Bestehender State für Ausführungskorrelation/Catch-up bleibt zulässig. Verspätete Dispatches, Zeitumstellungen und Konfigurationswechsel explizit testen.

### Implementierungs- und Abnahmebedarf

- Erster Implementierungsschritt (2026-12-11): reine Berechnungsfunktionen in `scheduler/configuration.py` mit Offline-Tests in `tests/scheduler-config.py`. Kürzester nomineller Abstand anhand der bestehenden Cron-Semantik und des 400-jährigen gregorianischen Kalenderzyklus (lokale Wanduhr ohne DST-Korrektur), exakte ganzzahlige Abrundung mit rationaler Arithmetik, kanonische UUID-v4-Prüfung, Gerätefaktor und verschobener Sollslot. Nicht bestimmbare Pläne liefern keinen erfundenen Abstand. Konfigurationsgrenzen, DST-Abnahme, lokale Parameterintegration, Laufzeit-Dispatch, Pending-Migration und Live-Tests bleiben offen. Bestehende Defaults und Laufzeitpfade unverändert; die Hilfsfunktionen werden noch nicht vom Dispatcher aufgerufen.

- Der aktuelle Launcher und Scheduler laufen minütlich. run-scheduler.sh berechnet pending-Due sekundengenau, prüft aber nur beim nächsten Dispatch und kann den alten pending-Slot vor seiner Ausführung durch einen neuen Cron-Slot ersetzen. Bei minütlichen Jobs mit Delay ist daher ein bloßer Wechsel des Defaults von 0 auf einen positiven Wert nicht ausreichend und kann zu ausbleibenden Läufen führen.
- Vor Aktivierung sekundengenaue, unabhängige Job-Fälligkeit robust umsetzen; keine Wartezeit im Launcher oder unter Repository-/Job-Lock. Verzögerte Jobs dürfen nicht unbemerkt durch nächste Slots überschrieben werden. Opt-in/Deaktivierung, aktuelle sichere Konfiguration, Checkout-Integrität, Überschneidungsschutz, Neustart/Catch-up und verspäteten Dispatch berücksichtigen.
- Offline-Tests für Formel, Grenzwerte (A=0, M=1, M<1), lokale Overrides, konstante und unregelmäßige Intervalle, fällige Pending-Slots, keine Doppelstarts, geänderte Job-Freigaben, Neustart und Zeitabweichungen. Danach kontrollierte Live-Abnahme auf development, insbesondere Heartbeat ohne Messlücken. Nominelles interval_s bleibt das Sollintervall, nicht die Verzögerung. Fehlende-Meldungen-Auswertung muss tatsächliche zulässige Zeitabweichung berücksichtigen.
- Erst nach Live-Abnahme die Funktion für alle Jobs ohne aktiven lokalen Delay-Override als allgemeinen Default aktivieren; dabei alle zentralen numerischen Verzögerungsdefaults entfernen. Keine ungetestete Aktivierung durch automatischen Sync. Bestehende numerische Defaults und Laufzeitverhalten sind in diesem Dokumentationsschritt unverändert.

## Beschlossen – Job-Telemetrie und Ausführungskorrelation (2026-12-10)

Anforderungen für die nächste Entwicklung; die partielle Implementierung und der additive DB-Vertrag vom 2026-12-11 sind unten dokumentiert. Ziel: Empfänger können Ausführung, fachliches Ergebnis und Kommunikationsausfall unabhängig bewerten. Keine lokale Incident-Historie.

- Heartbeat bleibt leichtgewichtig. Ein separater vollständiger Snapshot der effektiven Job- und Dienstkonfiguration wird bei Framework-Start (nicht jedem minütlichen Dispatch), bei relevanten Änderungen und zusätzlich periodisch (Standard 3600 s, lokal überschreibbar, automatische Lastverteilung) übermittelt. Er enthält aktive und deaktivierte Jobs bzw. Gruppen und die vollständige effektiv überwachte Dienstliste einschließlich explizit leerer Liste. Keine reinen Deltas; die letzte gültige vollständige Konfiguration bleibt maßgeblich, bis eine neuere gültige eintrifft; alte, unvollständige oder ungültige Meldungen dürfen sie nicht überschreiben. Periodische Wiederholung heilt verlorene Snapshots ohne zusätzlichen Anwendungs-ACK. Der Betreiber prüft vor Abschaltung, dass die aktualisierte Dienstliste angekommen ist. Berücksichtigt werden zentrale Defaults und aktive lokale Overrides. Pro Job mindestens stabile Job-ID, zugehöriger MQTT-Servicename, effektives enabled, Cron-Zeitplan, nominelles interval_s (null bei unregelmäßigem Plan), maximale Startverzögerung max_delay_s, Quelle der Verzögerung (auto/Override), timeout_s, erwartete maximale Laufzeit expected_duration_s, tatsächlich berechneten automatischen Offset (soweit zutreffend) und wirksame run_telemetry-Einstellung. Eindeutige Zeitzone für Cron-Auswertung übermitteln; UTC für Ereigniszeitpunkte. Jobnamen und Servicenamen dürfen verschieden sein. Kein Geheimnis im Snapshot. Vollständigkeit/Versionierung des Snapshots und Verhalten bei fehlender Konfiguration spezifizieren.
- Alle aktivierten periodischen Scheduler-Jobs benötigen weiterhin ein fachliches Ergebnis bzw. einen erkennbaren Status auch ohne Änderungen, bei nicht unterstützter Funktion oder bewusstem Überspringen. Regelmäßige fachliche Messdaten (z.B. Heartbeat, CPU/RAM) sind keine zusätzlichen Lifecycle-Meldungen. Der neue boolesche Jobparameter `run_telemetry` ist lokal überschreibbar: Standard false für regelmäßig messende Monitoring-Jobs einschließlich Heartbeat, true für Updates, Wartung und vergleichbare Jobs. Keine fest codierte Typunterscheidung im Runner. Bei true zentrale Start-/Abschlussmeldungen, bei false keine zusätzlichen regulären Lifecycle-Meldungen; fachliche Ergebnisse und Fehlerdiagnostik bleiben erhalten. Dauerhafte Dienste/manuelle Tools ohne Scheduler fallen nicht automatisch unter diese Regel. Lokale Gruppenfreigabe und explizite Deaktivierung bleiben möglich. Der bisherige Non-PVE-Skip ohne PVE-Ausgabe muss im neuen Modell als Skip erkennbar sein.
- Korrelation: Scheduler erzeugt pro geplantem Ausführungsversuch eine run_id (UUID), übergibt sie sowie job_id und scheduled_at an den Job. Fachliche Meldungen einer Ausführung teilen run_id, behalten aber jeweils eigene event_id. started_at und finished_at sind tatsächliche UTC-Zeitpunkte, nicht erfundene Werte für nicht gestartete Jobs. Fehlende Zeitwerte bei früheren Lebenszyklusphasen bleiben null/fehlend gemäß Vertrag. Mehrere Meldungen oder MQTT-Duplikate dürfen nicht mehrere Läufe vortäuschen.
- run_status: running, success, failed, timeout, skipped. Bei aktivierter run_telemetry erzeugt der Job-Runner unmittelbar vor tatsächlicher Skriptausführung (nach Verzögerung und Erwerb der Sperren) eine Startmeldung und logisch genau eine terminale Abschlussmeldung pro Ausführungsversuch, auch bei Timeout oder Skriptabbruch. Ein übersprungener Lauf darf keine fiktive Startmeldung erhalten; Skip-Pfade sind als solche abzubilden. Kein regelmäßiges Zwischenupdate. Die zentrale Laufmeldung enthält run_id/job_id, Soll-/Ist-Start, Ende, Laufzeit, Exit-Code, Timeout und relevante begrenzte, von Geheimnissen bereinigte technische Fehlerdetails. Allgemeine Erfolgs-/Fehlermeldungen aus den einzelnen Job-Skripten (insbesondere Debian-Update) in den Runner verlagern; fachliche Messwerte, spezifische Ergebnisse und tatsächliche Aktionen bleiben beim Fachskript. Keine redundanten generischen Meldungen. Zustellung kann scheitern oder dupliziert werden; logische Eindeutigkeit und Idempotenz sind keine Exactly-once-Netzgarantie. Unvermeidbare Prozess-/Hostabbrüche können Abschlussmeldung verhindern; Empfänger erkennen Ausbleiben. Ausführungsstatus getrennt vom fachlichen Ergebnis/Severity: technisch erfolgreicher Collector darf Critical melden. Ein Scheduler-Abschluss allein beweist nicht den Empfang des fachlichen Messergebnisses.
- timeout_s bleibt technische Abbruchgrenze; 0 = unbegrenzt. expected_duration_s ist unabhängig davon eine beobachtende Soll-Laufzeit ohne Eingriff; lokal überschreibbar. Eine konfigurierte endliche Soll-Laufzeit (Soft-Limit) setzt aktivierte run_telemetry voraus. Überschreitung erzeugt zentral ein Warning im Dashboard, aber keinen Abbruch. Bei Debian-Update bleibt timeout_s=0; ein Soft-Limit von vier Stunden ist ein Beispiel, kein festgelegter Default. Bei fehlender Endmeldung und Offline-/Kommunikationsausfall ist eine tatsächliche weitere Ausführung nicht beweisbar; nicht als gesichert laufend darstellen. Keine automatische Unterbrechung eines Paketupgrades allein wegen Laufzeitwarnung. Der aktuelle Runner startet timeout erst nach Repository-/Job-Lock beim Aufruf des Skripts; TERM nach timeout_s, KILL 60 s später bei Bedarf. Zomboid-Updatecheck behält 1800 s; betroffen ist das Prüf-/Countdown-/Restart-Anforderungsskript, nicht die separat von systemd verwaltete Spielserverlaufzeit. Die zusätzliche Grace-Zeit, Lock-Wartezeit und tatsächliche Startverzögerung müssen bei Abschlussüberwachung berücksichtigt werden.
- Empfänger berechnen Soll-Ausführungen anhand des effektiven Cron-Plans, der Zeitzone und der zulässigen Verzögerungen. Bei planmäßiger Deaktivierung keine neuen Ausführungen erwarten; Konfigurationswechsel wirken auf zukünftige Slots, nicht rückwirkend. Unregelmäßige Cron-Pläne, Sommerzeit, Catch-up, bereits versäumte Slots, verspätete Events, Restart, Job-Entfernung und fehlende Statusmeldungen explizit testen. Keine lokale Incident-Zuordnung.
- Konkrete Feldnamen/Typen, Lifecycle-Event-Service/Topic, Übergabe an unprivilegierte Jobs, optionale manuelle Läufe, Zuordnung fachlicher Ergebnisse zu Abschlussmeldungen, dauerhafte Queue/Retry-Semantik und Versionsübergang sind Implementierungsaufgaben. Gemeinsame Output-Schnittstelle, DB-Feldfreigabe und Tests ergänzen; bestehende V3-Serialisierung komplexer Felder und alte Queues beachten. Vor Aktivierung Empfängerkompatibilität und Offline-/Integrationstests prüfen. Keine automatische DDL oder zusätzliche Empfängerpflicht ohne Migration.

Die nachfolgenden Entwicklungsabschnitte dokumentieren die teilweise Umsetzung. Live-Abnahme, vollständige Lifecycle-Pfade und Snapshot-Integration bleiben offen. Benachrichtigungsregeln und endgültige Dashboard-Struktur werden separat besprochen.

## Development integration – 2026-12-11

The scheduler now supports a locally opt-in automatic delay pilot. Central `config/scheduler.conf` is reconciled to `/etc/server-tools/scheduler/scheduler.conf` using the shared configuration lifecycle. Set `automatic_delay_enabled=true` only for a controlled pilot after offline checks. The default remains false until the documented live acceptance gate; legacy numeric defaults remain in jobs.conf during this transition. Active numeric job overrides retain random-delay semantics, including zero; comments are not overrides. The automatic parameters support nonnegative integer limits through 999999 seconds and a decimal multiplier >=1 (up to six integral and six fractional digits).

Automatic dispatch uses the backward-shifted nominal slot and residual asynchronous wait, without a new pending file. The existing last-scheduled and last-launch state remains; a legacy pending entry is superseded when an automatic slot is successfully dispatched. Configuration fingerprints are rechecked under the repository lock before script execution. A configuration change can skip the old attempt; the next valid slot resumes operation. Explicit/legacy random delays preserve an outstanding slot instead of overwriting it at every new nominal slot. Short transition gaps remain possible. Offline helper tests and shell syntax are included in CI; live timing, DST, interrupted launch, stale pending and rollout/rollback acceptance remain open. No activation of automatic defaults in this commit.

### Implementierungsstand – Job-Telemetrie (2026-12-11)

`config/jobs.conf` enthält zusätzlich den fachlichen MQTT-Servicenamen, den zentralen Default für `run_telemetry` und `expected_duration_s` (null = kein Soft-Limit). Die beiden letzten Parameter sind in `/etc/server-tools/scheduler/jobs.local.conf` lokal überschreibbar. Heartbeat und Monitoring haben standardmäßig false, die übrigen Jobs true. Ein positives Soft-Limit erfordert true; es ändert nicht den Timeout. Die vorhandenen Konfigurationsdateien werden mit der gemeinsamen Bibliothek ergänzt.

Der Scheduler erzeugt pro Dispatch eine run_id und übergibt den nominellen Slot. Der Runner reicht den Kontext auch beim Benutzerwechsel an fachliche Sender weiter. Der separate MQTT-Service `job-run` meldet bei aktivierter Telemetrie laufende und abgeschlossene Skriptaufrufe; konfigurativ veraltete oder bereits laufende Versuche werden als skipped ohne Startzeit gemeldet. Die Publikation ist best effort und auf fünf Sekunden plus zwei Sekunden Kill-Grace begrenzt; der Skriptstart wartet nicht auf den Netzwerkempfänger. Fehlergründe sind feste technische Codes ohne rohe Logdaten. GNU timeout liefert 124 bzw. 137; diese Codes können auch aus einem Skript stammen, sodass der Timeout-Status vorläufig auf der Exitcode-Konvention beruht. Der Runner kann bei hartem Prozess- oder Hostausfall keine Abschlussmeldung garantieren. Manuelle alte Runner-Aufrufe ohne Kontext bleiben möglich.

Interim: Die bestehenden fachlichen und generischen Jobmeldungen bleiben zur Rückwärtskompatibilität erhalten (insbesondere Debian-Update). Ihre abschließende Abgrenzung zur neuen Lifecycle-Telemetrie, Erkennung aller vorzeitigen Abbrüche und Nicht-PVE-Skips, vollständige Konfigurationssnapshots, zentrale Auswertung, tatsächliche Zustellung und Laufzeittests sind noch offen. Keine Aktivierung des automatischen Jitters durch diesen Commit.

### Implementierungsstand – vollständige Konfigurationssnapshots (2026-12-11)

Der Scheduler übergibt nach der regulären Jobplanung seine effektive Konfiguration an `scheduler/config-snapshot.py`. Der neue MQTT-Service `config-snapshot` meldet die vollständige gültige Konfiguration: alle Gruppen und Jobs einschließlich deaktivierter Einträge, fachlicher MQTT-Servicename, Einzel- und Gruppenfreigabe, Cron-Plan, nominelles Intervall, Delay-Quelle/Obergrenze/automatischer Offset, Timeout, Soft-Limit, Lifecycle-Einstellung, tatsächlich wirksame Dienstliste (bei deaktiviertem Dienstmonitoring leer), IANA-Cron-Zeitzone und Checkout-Revision. Es werden ausschließlich diese freigegebenen Felder übertragen, keine Credentials, Benutzer-Overrides oder beliebige Konfigurationsinhalte. Der Snapshot beschreibt Soll-Konfiguration, keine erfolgreiche Ausführung oder Dienstgesundheit.

`snapshot_interval_s` in `/etc/server-tools/scheduler/scheduler.conf` ist lokal überschreibbar (60..604800 s, Standard 3600). Der zeitliche Bucket wird um den deterministischen Geräteoffset gemäß der gemeinsamen Delay-Formel verschoben, auch während des Job-Jitter-Piloten; Versand erfolgt beim nächsten minütlichen Dispatch, nicht sekundengenau. Erstversand nach Boot/Verlust des flüchtigen State, Änderung der effektiven Snapshot-Daten (einschließlich Revision/Zeitzone) und neue periodische Fälligkeit lösen eine Übertragung aus. Kein wartender Prozess zwischen Dispatches. In `/run/server-tools/locks/config-snapshot.json` bleiben ausschließlich Geräte-ID, Hash und Bucket der letzten brokerbestätigten Übertragung. Bei fehlgeschlagenem Versand bleibt der vorherige Stand und der nächste Dispatch versucht erneut. Brokerbestätigung ist keine Datenbankbestätigung; periodische Vollmeldungen bleiben erforderlich. Kein zusätzlicher Anwendungs-ACK.

Ungültige Snapshot-Konfiguration oder unbekannte Zeitzone verhindert die Vollmeldung; es gibt keine fiktive leere Liste als Ersatz für ungültige aktive Dienstkonfiguration. Fehler werden lokal geloggt, der Snapshot-Versand blockiert nicht den unabhängigen Job-Dispatch (der Netzwerkversuch ist auf 5 s plus 2 s Kill-Grace begrenzt und erfolgt danach). Die Empfängerlogik muss die letzte gültige Vollmeldung je device_id behalten und nach Ereigniszeit statt Ankunftszeit auswählen; veraltete/ungültige Meldungen dürfen sie nicht ersetzen. Kein senderseitiges DDL. Dienstinterventionsmodus und dessen Snapshot-Felder werden erst bei der geplanten Dienststeuerung ergänzt. Live-Abnahme, zentrale Verarbeitung, Zeitumstellungen und tatsächliche Lastmessung bleiben offen.
