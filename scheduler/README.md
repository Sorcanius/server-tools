# scheduler

Zentrale Jobsteuerung für server-tools.

Der dauerhafte systemd-Dienst `server-tools-scheduler.service` plant die Jobs. Er wird vom validierten Bootstrap gestartet und schläft bis zum nächsten Minuten-Slot oder tatsächlich fälligen Job. Der separate Wartungstimer ist für Bootstrap und Git-Synchronisation zuständig. Fachliche Jobs bekommen keine eigenen Cron-Einträge.

Zentrale Definitionen: /opt/server-tools/config/jobs.conf

Lokale Gruppenfreigabe: /etc/server-tools/scheduler/scheduler-groups.conf

Lokale Overrides: /etc/server-tools/scheduler/jobs.local.conf

Alle Gruppen werden bei erstmaligem Auftreten lokal als disabled ergänzt. Dadurch aktiviert eine GitHub-Änderung keine neue Geräte-Rolle automatisch.

## Monitoring-Profile (Entscheidung 2026-12-18)

`monitoring=disabled|enabled|lxc|proxmox` in `scheduler-groups.conf` wählt das Profil. `enabled` ist das Standardprofil; `lxc` deaktiviert SMART, RAID und pauschale Failed Units; `proxmox` ergänzt die beiden PVE-Jobs. Die bisherige separate Proxmox-Gruppe entfällt. Bestehende Geräte müssen manuell auf `monitoring=proxmox` umgestellt werden; keine automatische Migration oder Erkennung. Die normale Dateipflege kennzeichnet den entfernten Schlüssel als DEPRECATED.

Die zentrale Auflösung in `configuration.py` setzt Profildefaults vor aktiven `jobs.local.conf`-Overrides. `monitoring-system.failed_units=true|false` steuert die pauschalen systemd-Abfragen unabhängig von gezielt überwachten Diensten. Eine deaktivierte Gruppe bleibt gesperrt. Profiländerungen und der Failed-Units-Schalter gehen in die Startvalidierung und die effektiven Snapshots ein. Seit der Entscheidung vom 2026-12-29 (Uhrzeit unbekannt) bindet das Start-Proof-Format v2 zusätzlich das validierte Monitoring-Profil; der Checker übergibt es zusammen mit Token und Failed-Units-Wert. Profiländerungen invalidieren auch den IO-Ausführungstoken; ältere Proofs führen zur bestehenden sicheren Neuvalidierung. Der Runner exportiert `SERVER_TOOLS_MONITORING_PROFILE` einschließlich Benutzerwechsel und Timeout. Details und manuelle Collector-Aufrufe: [Monitoring](../docs/monitoring.md).

### Automatische Bedarfsprüfung (Entscheidung 2026-12-26)

Die zentrale Konfigurationsauflösung ermittelt vor der Planung zusätzlich, ob
ein bedingter Job benötigt wird. Es gibt keinen neuen lokalen Modus und keine
Bedarfsabfrage pro Dispatch. Gruppen- und Profilfreigaben sowie explizite
Deaktivierungen bleiben wirksam; auch ein lokales `enabled=true` führt bei
nachgewiesen leerer Zielkonfiguration nicht zur Ausführung.

| Job | Voraussetzung |
| --- | --- |
| monitoring-smart | Mindestens ein explizit konfiguriertes SMART-Gerät |
| monitoring-paths | Mindestens ein konfigurierter Pfad (inkl. gültiger path_users-Zuordnung) |
| monitoring-services | Mindestens ein konfigurierter Dienst |
| mount-check | Mindestens ein zusätzlicher fstab-Mount außer /, none, swap und noauto |

Die Auflösung liest dasselbe Monitoring-Format wie die Collectors und wertet
`/etc/fstab` mit findmnt aus (ausschließlich die sicher gelesene Konfiguration).
Nicht erreichbare konfigurierte Ziele bleiben prüfpflichtig; es werden keine
Geräte, Pfade, Dienste oder laufenden Mounts für die Bedarfsentscheidung
abgefragt. Ungültige, fehlende oder nicht lesbare Eingaben sind kein
Leer-Nachweis: soweit die allgemeine Pfad-/Metadaten-Sicherheitsprüfung die
Ausführung zulässt, bleibt der Job für die bestehende Fehlerdiagnose aktiv.
Unsichere Dateimetadaten können die Startvalidierung weiterhin sperren.

Der validierte Plan wird beim Start, bei Änderungen relevanter Eingaben
(einschließlich fstab und monitoring.conf) sowie bei der bestehenden
stündlichen Vollprüfung aktualisiert. Der identische Metadatenstand ist Teil
der Startvalidierung. Der Plan enthält `activation_reasons` und die
validierten Dienst-/Pfaddeklarationen für Snapshots (`monitoring_targets`).
Es werden weder lokale Overrides geändert noch neue Timer eingerichtet.
Filesystem-Kapazitätsmonitoring bleibt unabhängig vom Mount-Check aktiv;
RAID und Proxmox behalten ihre bisherigen Profil-/Jobregeln, da eine
fehlende Laufzeitressource kein verlässlicher Leer-Nachweis ist.

Die Job-Inventur und der Konfigurationssnapshot enthalten das additive Feld
`activation_reason`: `enabled`, `group_disabled`, `job_disabled`
(einschließlich Profildefault), `no_targets`, `configuration_unknown`
(Job bleibt zur Diagnose freigegeben) oder `schedule_unavailable`.
Ein gültiger Snapshot wird bei Änderung der effektiven Freigabe oder des
Aktivierungsgrundes eines bedingten Jobs zusätzlich zur periodischen
Fälligkeit übertragen.

## Defaults

- debian-update: 04:00 Uhr, Delay 0-7200 s, Gruppe base.
- mount-check: stündlich, Delay 0-300 s, Gruppe base.
- project-zomboid-update: Minute 25 und 55, 24/7, kein Delay, Gruppe project-zomboid.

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
- Jobs laufen asynchron in transienten systemd-Units; Timeouts, Benutzerwechsel, Run-Telemetrie und per-Job-Locks bleiben erhalten.
- Logs: /var/log/server-tools/jobs/<job>.log
- State: /var/lib/server-tools/scheduler/


## Ausführungsbenutzer

Neue Jobs sollen standardmäßig als `server-tools` laufen. `run-job.sh` verwendet deshalb `server-tools` als Default, wenn kein Benutzer angegeben ist.

Nur Jobs, die tatsächlich privilegierte Operationen benötigen, werden explizit mit `user=root` definiert. Aktuell betrifft das Debian-Update, Mount-Check und den Project-Zomboid-Updatecheck.

## Effektive Zeitplan-Metadaten

Der Scheduler ermittelt aus der wirksamen Job-Konfiguration das nominelle Intervall gleichmäßiger täglicher Cron-Slots und übergibt es dem Job-Runner. Der Runner stellt `SERVER_TOOLS_JOB_INTERVAL_SECONDS` bereit; bei unregelmäßigen Zeitplänen oder unbekanntem Kontext gilt `null`. Heartbeat übernimmt diesen Wert in `details.interval_seconds` und `db.interval_s`. Lokale Overrides wirken damit auch auf die Telemetrie. Zeitpläne und Startverhalten werden nicht verändert. Das Intervall ist kein Messwert für tatsächliche Ausführungsabstände.

## Automatische Startverzögerung (Standard seit 2026-12-21)

The scheduler supports locally configurable automatic delay. Central `config/scheduler.conf` is reconciled to `/etc/server-tools/scheduler/scheduler.conf` using the shared configuration lifecycle. The default is true (decision 2026-12-21, replacing the opt-in pilot). Set `automatic_delay_enabled=false` locally to retain the numeric defaults from `jobs.conf`. The automatic offset distributes jobs between devices; jobs with the same nominal interval on one device receive the same offset. Active numeric job overrides retain random-delay semantics, including zero; comments are not overrides. The automatic parameters support nonnegative integer limits through 999999 seconds and a decimal multiplier >=1 (up to six integral and six fractional digits).

Automatic dispatch uses the backward-shifted nominal slot and queues the residual due time in the existing pending state. The resident scheduler starts due jobs directly (no sleeping job process for offsets). Legacy random delays retain one outstanding slot and are started at their actual due second. The existing last-scheduled, last-launch and last-dispatch state remains compatible with the earlier release. A restart can catch up the latest applicable nominal slot within 24 hours; hard crashes around a transient-unit start can still cause a missed or repeated attempt, and per-job locks prevent overlapping runs.

Since the decision of 2026-12-20 the scheduler holds a validated effective plan in memory. Before using it, it compares file and ancestor metadata (device, inode, ownership, permissions, size, mtime and ctime for files); changes or an hourly full check cause secure reads and full resolution. Unsafe or invalid configuration is rejected, never silently replaced by the previous plan. The scheduler checks the checkout and its trust boundary, and holds a shared repository lock while planning/launching. Since the decision of 2026-12-20, each launch from the resident scheduler also carries a compact metadata-bound proof of the validated plan. Under the existing shared repository lock, the runner verifies the script and checker paths, then the lightweight `launch_check.py` compares current trusted file and ancestor metadata with the proof. The proof binds the selected job, its execution token, the exact failed-units setting, the monitoring profile (proof v2), the resolver and scheduler code, the selected and prepared checkout, and the time of full validation. It is an optimization between trusted root processes, not a credential for untrusted callers. With unchanged inputs and a validation age below one hour, the checker does not read or parse configuration contents. Changed, malformed, or expired proofs trigger secure input reads and current token resolution, reusing the established optional content-keyed disk cache `/run/server-tools/locks/scheduler-plan.json` when valid. Unsafe metadata or an unavailable checkout stops execution. No new per-job cache files are needed. Older runner invocations without a proof retain `check-job JOB`; `read` is uncached and `read-cached` remains available for diagnosis. A configuration change can skip the old attempt; the next valid slot resumes operation.

### Job-Telemetrie

`config/jobs.conf` enthält zusätzlich den fachlichen MQTT-Servicenamen, den zentralen Default für `run_telemetry` und `expected_duration_s` (null = kein Soft-Limit). Die beiden letzten Parameter sind in `/etc/server-tools/scheduler/jobs.local.conf` lokal überschreibbar. Heartbeat und Monitoring haben standardmäßig false, die übrigen Jobs true. Ein positives Soft-Limit erfordert true; es ändert nicht den Timeout. Die vorhandenen Konfigurationsdateien werden mit der gemeinsamen Bibliothek ergänzt.

Der Scheduler erzeugt pro Dispatch eine run_id und übergibt den nominellen Slot. Der Runner reicht den Kontext auch beim Benutzerwechsel an fachliche Sender weiter. Der separate MQTT-Service `job-run` meldet bei aktivierter Telemetrie laufende und abgeschlossene Skriptaufrufe; konfigurativ veraltete oder bereits laufende Versuche werden als skipped ohne Startzeit gemeldet. Die Publikation ist best effort und auf fünf Sekunden plus zwei Sekunden Kill-Grace begrenzt; der Skriptstart wartet nicht auf den MQTT-Versand. Fehlergründe sind feste technische Codes ohne rohe Logdaten. GNU timeout liefert 124 bzw. 137; diese Codes können auch aus einem Skript stammen, sodass der Timeout-Status vorläufig auf der Exitcode-Konvention beruht. Der Runner kann bei hartem Prozess- oder Hostausfall keine Abschlussmeldung garantieren. Manuelle alte Runner-Aufrufe ohne Kontext bleiben möglich.

Bestehende fachliche und generische Jobmeldungen bleiben zur Rückwärtskompatibilität erhalten.

Manuelle Rückstellung eines technischen Job-Ausführungsfehlers (Entscheidung 2026-12-30, Uhrzeit unbekannt): Der separate Operator-Ereignistyp verwendet den vorhandenen MQTT-Service `job-run`, Kategorie `info`, `exit_code=0` (Erzeugung der Rückstellmeldung, **kein** Job-Exitcode), `details.manual_reset=true`, `details.job_id` = registrierte Job-ID, `run_status=manual_reset`, `reason=operator-override`. Im bestehenden DB-Projektionsformat V3 werden `job_id`, `run_status` und `reason` in die vorhandenen skalaren Spalten übernommen; `manual_reset` bleibt ein Detailfeld. Es gibt weder `run_id` noch `scheduled_at`, `started_at`, `finished_at`, `duration_s`, Timeout oder Laufzeiterwartung. Die gewöhnlichen Lifecycle-Status und ihre verpflichtende Ausführungskorrelation bleiben unverändert. Empfänger müssen den Reset separat anhand von Geräte-ID, Job-ID und Ereigniszeit behandeln, ausschließlich den technischen Fehlerzustand beenden, frühere Fehlerbeobachtungen erhalten und die Nachricht nicht als Ausführung, Meldepflicht-Nachweis, Friständerung oder fachliche Beobachtung werten. Ältere Empfänger ohne Unterstützung können den Reset ignorieren; kein DDL durch den Sender.

Manuelle Diagnoseausführung (Entscheidung 2026-12-27, Uhrzeit unbekannt): Das geführte Rückstellwerkzeug verwendet den bestehenden Runner für echte Einmalausführungen. Entscheidung 2027-01-01 (Uhrzeit unbekannt): `monitoring-reset.sh check JOB_ID [--apply]` und Menüpunkt 13 akzeptieren alle registrierten Jobs, auch aktuell deaktivierte. Ohne `--apply` bzw. Menübestätigung wird nur die Vorschau angezeigt. Der registrierte Skriptpfad (auch außerhalb von jobs/), effektiver Benutzer, Timeout, optionale Laufzeiterwartung und Monitoring-Profil stammen aus der validierten Konfiguration und werden vor Ausführung unter der Repository-Sperre erneut geprüft. Die bekannten Diagnosejobs (einschließlich Mount-Check) bleiben im reparaturfreien Modus; andere Jobs führen ihre tatsächliche fachliche Arbeit aus und können z. B. Pakete verändern oder Dienste neu starten. Die Vorschau kennzeichnet solche Ausführungen ausdrücklich. `job JOB_ID --apply` bleibt der separate explizite Operator-Reset, nicht die bevorzugte Methode für eine erneute echte Ausführung. Dafür gilt der optionale 13. Parameter `manual_check=true` (Standard false), ausschließlich mit vollständigem Run-Kontext, aktueller Startzeit als nominellem Slot, `run_telemetry=true`, `interval=null`, `due_epoch=0` und ohne Starttoken/-Proof. Der optionale 14. Parameter übernimmt die effektive Failed-Units-Einstellung als Boolean (Standard true). Der optionale 15. Parameter übernimmt das validierte Monitoring-Profil; bei deaktivierter Gruppe oder einem älteren Aufruf ohne Profil wird für die bewusst manuelle Prüfung der Scope-Fallback verwendet. Der Runner setzt `SERVER_TOOLS_MANUAL_CHECK` und `SERVER_TOOLS_MONITORING_PROFILE` auch beim Benutzerwechsel. Die bisherigen Diagnosejobs senden im manuellen Modus echte fachliche Meldungen mit bestätigter Zustellung; der Mount-Check repariert dabei nicht. Andere registrierte Jobs behalten ihren fachlichen Ausgabe- und Zustellungsvertrag, der beispielsweise Best-effort-Publishing erlauben kann. Die Abschlussmeldung muss bei manueller Ausführung ebenfalls bestätigt werden, andernfalls wird bei einem sonst erfolgreichen Lauf Exit-Code 1 zurückgegeben. Ein wegen belegter Jobsperre übersprungener manueller Lauf liefert Exit-Code 75, nicht Erfolg. Reguläre und ältere Runner-Aufrufe behalten die bisherigen Regeln. Der manuelle Prüflauf ändert weder Plan noch lokale Freigaben.

### Vollständige Konfigurationssnapshots

Der Scheduler prüft nach der regulären Jobplanung im laufenden Prozess die Snapshot-Fälligkeit und startet `scheduler/config-snapshot.py` nur bei Fälligkeit in einem separaten Kindprozess. Der neue MQTT-Service `config-snapshot` meldet die vollständige effektive Job- und Gruppenkonfiguration: alle Gruppen und Jobs einschließlich deaktivierter Einträge, fachlicher MQTT-Servicename, Einzel- und Gruppenfreigabe, Cron-Plan, nominelles Intervall, Delay-Quelle/Obergrenze/automatischer Offset, Timeout, Soft-Limit, Lifecycle-Einstellung, tatsächlich wirksame Dienstliste (bei deaktiviertem Dienstmonitoring leer), IANA-Cron-Zeitzone und Checkout-Revision. Es werden ausschließlich diese freigegebenen Felder übertragen, keine Credentials, Benutzer-Overrides oder beliebige Konfigurationsinhalte. Der Snapshot beschreibt Soll-Konfiguration, keine erfolgreiche Ausführung oder Dienstgesundheit.

`snapshot_interval_s` in `/etc/server-tools/scheduler/scheduler.conf` ist lokal überschreibbar (60..604800 s, Standard 3600). Der zeitliche Bucket wird um den deterministischen Geräteoffset gemäß der gemeinsamen Delay-Formel verschoben, auch bei lokal deaktivierter automatischer Startverzögerung; Versand erfolgt beim nächsten minütlichen Fälligkeitscheck, nicht sekundengenau. Seit der Entscheidung vom 2026-12-19 prüft der Scheduler zunächst nur die Fälligkeit. Erstversand nach Boot/Verlust des flüchtigen State, Änderung der Geräte-ID oder der Intervall-/Offset-Einstellungen und neue periodische Fälligkeit lösen die vollständige Erstellung und Übertragung aus. Sonstige Änderungen der effektiven Konfiguration (z. B. Revision/Zeitzone) werden erst beim nächsten fälligen Snapshot übertragen. Kein gesonderter wartender Snapshot-Prozess zwischen Fälligkeiten. In `/run/server-tools/locks/config-snapshot.json` bleiben Geräte-ID, Hash, Intervall, Offset, Bucket und Status der bedingten Jobs der letzten brokerbestätigten Übertragung. Älterer State ohne Timing-Felder führt einmalig zu einer neuen Vollmeldung. Bei fehlgeschlagenem Versand bleibt der vorherige Stand und der nächste minütliche Fälligkeitscheck versucht erneut. Periodische Vollmeldungen bleiben erforderlich. Kein zusätzlicher Anwendungs-ACK.

Seit der Entscheidung vom 2026-12-31 (Uhrzeit unbekannt) verhindert eine fehlerhafte fachliche Job-Konfiguration nicht mehr die Vollmeldung eines validierten Scheduler-Plans. `snapshot_status=complete` bedeutet, dass alle Job- und Gruppenzeilen vorhanden sind, nicht dass jede fachliche Konfiguration gültig ist. Betroffene aktive bedingte Jobs bleiben zur Diagnose freigegeben (`activation_reason=configuration_unknown`); ihre Job-Zeile enthält zusätzlich `configuration_status=invalid` und `error_code=CONFIG_INVALID_VALUE` (auch in `db.jobs`). Der jeweilige Collector meldet seinen Konfigurationsfehler weiterhin über seine eigene Schnittstelle. Unbekannte bzw. ungültige aktive Dienst- oder Pfaddeklarationen werden als JSON-null in `services` bzw. `paths` übertragen (auch DB-null), niemals als gültige leere Liste; deaktivierte Jobs behalten die leere Zielliste. Alle übrigen Job-Zeilen und gültigen Zieldeklarationen werden unverändert übertragen. Der Snapshot-Status wird erst nach Broker-Bestätigung gespeichert. Sicherheitsprüfungen, valide Geräteidentität und ein validierter Scheduler-Plan bleiben Voraussetzung; eine unbekannte Zeitzone wird weiterhin nicht geraten. Der Snapshot-Versand blockiert nicht den unabhängigen Job-Dispatch (Netzwerkversuch 5 s plus 2 s Kill-Grace).

Seit der Entscheidung vom 2026-12-21 enthalten die Job-Einträge `monitoring-cpu`, `monitoring-memory` und `monitoring-filesystem` zusätzlich `effective_thresholds` (auch bei deaktiviertem Job). Die Werte werden aus den validierten zentralen Defaults und aktiven lokalen Overrides mit demselben Resolver wie bei den Collectors ermittelt, erst wenn der Snapshot fällig ist. Die Werte fließen in den Snapshot-Hash und die vorhandene JSON-Projektion `db.jobs` ein; es gibt keine neuen Datenbank-Projektionsfelder. Bei ungültiger oder nicht lesbarer gemeinsamer Grenzwertkonfiguration wird seit 2026-12-31 stattdessen `effective_thresholds=null` sowie `configuration_status=invalid` und `error_code=CONFIG_INVALID_VALUE` an den drei betroffenen Job-Zeilen gemeldet; der übrige Snapshot wird normal übertragen. Keine erfundenen Standardwerte.


### Lesende Job-Inventur (Entscheidung 2026-12-20)

`python3 -I -B scheduler/configuration.py read-job-inventory` liefert ein JSON-Objekt mit Job-ID als Schlüssel und den Feldern `enabled` (Boolean), `script` (Skriptpfad) und `activation_reason` (seit 2026-12-26). Die Aktivierung entspricht der Startfreigabe des validierten Plans einschließlich Gruppen, Profilen, lokalen Overrides und nicht planbaren Jobs. Jobdefinitionen und Plan werden aus denselben sicher gelesenen Eingaben gewonnen; Verbraucher müssen das Dateiformat von jobs.conf nicht kennen. Die Inventur ist ungecacht, verändert keinen Zustand und weist ungültige Konfigurationen wie `read` zurück. Die bestehenden Plan-Felder bleiben erhalten; die zusätzlichen Bedarfsfelder werden auch im Plan-Cache geführt. Eine Startfreigabe ist kein Nachweis erfolgreicher Ausführung.
