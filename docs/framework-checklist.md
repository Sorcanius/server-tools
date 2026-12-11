# Framework-Abschluss vor dem ersten Release

Implementierung in development; keine Freigabe ohne Integrationstest.
Fachliche Projekte, Tools, Jobs und Services bleiben getrennt.

## Implementiert – gemeinsam zu prüfen
- Git-Dateiattribute, Python-Cache, Gitignore, LF und EditorConfig.
- Drei Release-Kanäle; Branch-Metadaten für nicht privilegierte Sender.
- Permanente Installations-UUID, automatische Nachrüstung im Dispatcher,
  explizite Regeneration auf Klonen und DB-Vertrag V3 für neue Events.
- Gemeinsame Konfigurationspflege für Sync, Scheduler und Credentials.
- Strukturierte Framework-Fehler, Wiederholungsbegrenzung und Recovery.
- Logrotate täglich, 14 Generationen, 10 MiB bei Aufruf, copytruncate.
- Framework-Abhängigkeiten automatisch ergänzen; APT-Fehlerretry begrenzt.
- Checkout-Sperre und Integritätsprüfung; bestehende Repository-Locks.
- Status/Health-Check rein diagnostisch; explizites Launcher-Update.
- Framework-Deinstallation mit Dry-Run und Erhalt lokaler Daten.
- CI und Offline-Tests.

## Vor Freigabe
- Offline-Tests und CI vollständig prüfen.
- DevContainer: Sync, Launcher-Update, Health-Check, Scheduler-Overrides,
  MQTT als root und server-tools ohne Ausgabe von Geheimnissen prüfen.
- Tatsächliche Logrotation, konkurrierende Locks, unterbrochener Checkout,
  Launcher-/Helper-Update bei Unterbrechung und frische Installation in
  entbehrlicher Testinstanz prüfen.
- Deinstallation ausschließlich in entbehrlicher Instanz testen.
- Branch Protection und Release-Tags erst beim offiziellen Release.
- Altlastenbereinigung und fachliche Migration separat.

## Offene Migration – DB-Vertrag V3

- [x] Gemeinsame V3-Projektion, UUID und zentrale Serialisierung komplexer
  Felder implementiert; V1/V2-Queue-Kompatibilität im Code erhalten.
- [x] Isolierte Offline-Tests `tests/device-id.sh` und `tests/mqtt-contract.sh`
  am 2026-12-06 erfolgreich ausgeführt (temporäre Verzeichnisse, simuliertes
  Publishing; kein Zugriff auf Produktivsysteme).
- [ ] Live-Dispatcher, Berechtigungen und unveränderte UUID nach erneutem
  Sync auf development-Geräten prüfen; Klon-Regeneration isoliert prüfen.
- [ ] Node-RED, SQL-Typen, bestehende Daten, persistente Queues und
  Versionskompatibilität einschließlich langfristiger Sender prüfen.
- [ ] Integrationstests vor Übernahme nach testing abschließen; zentrale
  UUID-Doppelbelegungsprüfung und eindeutiges Backfill separat umsetzen.
  Details: [DB-Vertrag V3](database-contract.md).

## Grenzen
- Checkout-Schutz ist kein atomarer Austausch des gesamten Baums.
- Launcher und Helper werden einzeln atomar installiert; gemeinsamer
  atomarer Versionswechsel ist noch nicht implementiert.
- Unsicherer Checkout: lokale Fehlerprotokollierung statt Ausführung seines Codes.
- Logrotation ist keine kontinuierliche Speichergrenze.
- Externe Shell-ENV-Verbraucher müssen vor Rollout separat geprüft werden.

## Geplant – strukturierte Aktionshistorie (2026-12-07)

- [x] Mindestumfang V1 beschlossen (2026-12-10): tatsächliche automatisierte Eingriffe erfassen, getrennt von regulären Prüfungen und Job-Lifecycle-Telemetrie. Pro Aktion mindestens Zeitpunkt, Gerät, Komponente, Aktion und Ergebnis. Ziel: nachvollziehbare Aktionshistorie, keine zusätzliche automatische Fehlerbehebung.
- [ ] V1 implementieren: tatsächlich installierte Debian-Paketupdates, Zomboid-Updates und ausgelöste Neustarts, Mount-Wiederherstellungen, Framework-Versionswechsel und Wiederherstellungen sowie freigegebene automatische Dienst-Start-/Stop-Versuche. Regelmäßige Prüfungen ohne Änderung bleiben in den regulären Job-/Messdaten; fehlgeschlagene Eingriffsversuche mit Ergebnis erfassen. Weitergehende Lifecycle- und Korrelationsfelder unten bleiben Entwurfsaufgaben, keine Voraussetzung für komplexe zusätzliche Telemetrie.
- [ ] Schnittstellenentwurf prüfen: action_id (stabile Vorgangs-ID über mehrere Ereignisse), action, action_target, action_reason, action_status, action_duration_s. Noch keine verbindlichen Feldnamen, Statuswerte oder DB-Version beschlossen. Bestehende servicebezogene Felder action (Framework/PV) haben bereits andere Semantik; Kollisionen ausdrücklich auflösen. Versionsstrategie und additive/inkompatible Änderungen gemäß Datenbankvertrag dokumentieren, vorhandene Queues und Empfänger berücksichtigen.
- [ ] Lebenszyklus modellieren: erkannt/angefordert, begonnen/ausgelöst, unterlassen, fehlgeschlagen, ausgeführt und nachweislich verifiziert. Wiederholungen und mehrere Ereignisse derselben Aktion korrelieren; eindeutige event_id pro Ereignis beibehalten, action_id nicht als Ereignis-ID verwenden. Keine Erfolgsmeldung ohne entsprechende Evidenz, keine ungesicherten Geheimnisse in Ziel/Grund/Meldung.
- [ ] Fachliche Quellen prüfen: Project Zomboid (Server-/Modupdate, Countdown, kontrollierter Restart, Dienstbereitschaft), Debian-Update (APT-Wartung gegenüber tatsächlich veränderten Paketen), Mount-Check (Reparatur und erneute Erreichbarkeitsprüfung), Framework (Recovery, Sync/Branch-Wechsel), erkannte Systemneustarts/Identitätsänderungen sowie künftiges Dienstmonitoring mit Neustartversuchen. Aus Beobachtungen keine ausgeführten server-tools-Aktionen ableiten. Vorhandenes Verhalten und lokale Betreiberentscheidungen erhalten.
- [ ] Gemeinsame Projektion, Dokumentation, Offline-Contract-Tests und kontrollierte Integrationstests ergänzen; Fehler- und Abbruchpfade, Duplikate, null/fehlende Werte, alte Nachrichten und unabhängige Betreiberumgebungen berücksichtigen. Keine automatische DDL oder zusätzliche Empfängerabhängigkeit ohne dokumentierte Migration.
- [ ] Empfänger-/Dashboard-Auswertung zunächst anhand tatsächlich vorhandener Meldungen möglich; textbasierte Klassifikation als Übergangslösung kennzeichnen. Ein ausgelöster Restart ist kein Nachweis der Betriebsbereitschaft; ein erfolgreich beendeter APT-Lauf ist kein Nachweis installierter Paketupdates.

Status: Entwicklungsaufgabe, keine Änderung des aktuellen MQTT-/DB-Vertrags und keine Implementierung der Aktionsfelder erfolgt.

## Geplant – austauschbare Datentransporte (nachgelagert)

- [x] Erste transportunabhängige Ausgabeschnittstelle für Jobs, Services, Projekte und Tools implementiert und mit unverändertem Heartbeat getestet; bestehende Ereignisidentität, Zeitstempel und versionierten Datenvertrag erhalten.
- [ ] MQTT als Standardtransport und vorerst einzigen produktiven Transport beibehalten; bestehende Sender und Empfänger kompatibel halten.
- [ ] Optionale Transportmodule für PostgreSQL, HTTP/API und lokale JSON-Ausgabe bei konkretem Bedarf entwickeln. Transportwahl lokal konfigurierbar machen; keine zusätzlichen Pflichtabhängigkeiten für MQTT-Betreiber.
- [ ] Sicherheitsmodell, Fehlerbehandlung, Zustellbestätigung, Wiederholungen, Duplikate und transportübergreifende Contract-Tests vor Implementierung spezifizieren.

Status: erste Output-Fassade mit MQTT-Backend implementiert und Offline-/Heartbeat-Live-Test auf development erfolgreich. Weitere Transporte und vollständige interne Aufteilung zurückgestellt. Bestehender Vertrag bleibt erhalten.

## Monitoring

Architektur, Intervalle, Auswertungsregeln, Performanceziele und offene Tests: [Monitoring](monitoring.md). CPU als erste Komponente; weitere Jobs erst nach Implementierung registrieren. Allgemeine Datenbankoptimierung bleibt zurückgestellt; die nachgewiesenen Performanceprobleme der zentralen Auswertungsviews sind vor Dashboard-Freigabe zu beheben.

## Beschlossene nächste Entwicklung (2026-12-10)

- [ ] [Scheduler](../scheduler/README.md): deterministischer UUID-Faktor, kürzester regulärer Slotabstand bei unregelmäßigen Plänen, rückwärtsgerichtete Cron-Prüfung und sekundengenauer asynchroner Start; bestehende lokale Overrides, Locks und Catch-up erhalten.
- [ ] Einheitliche optionale Start-/End-Telemetrie im Job-Runner, allgemeine technische Fehler zentral, fachliche Informationen im Job; Soft-Limit-Warning ohne Abbruch, bestehende Timeouts beibehalten.
- [ ] Vollständiger effektiver Job-/Dienstkonfigurationssnapshot bei Start, Änderung und periodisch (stündlicher Default, lokal überschreibbar).
- [ ] [Monitoring](monitoring.md): neutrale Geräte-Offline-Semantik, Dienst-Sollzustand, monitoring_only als sicherer Standard, maximal ein freigegebener Eingriff je Störung, Aktionshistorie und Deaktivierungsprozess.
- [ ] Empfängervertrag, zentrale Auswertung und kontrollierte Abnahmetests; keine automatische DDL oder Freigabe.
- [ ] Noch separat konzeptionell besprechen: Benachrichtigungen und endgültige Dashboard-Struktur V3.1.

Der aktuelle Implementierungsstand ist in den verlinkten Entwicklungsabschnitten dokumentiert; Live-Abnahme und Freigabe bleiben offen.

### Central evaluation implementation (2026-12-11)

- [x] Optional separate PostgreSQL view/function layer, source adapters for explicit hyphen/underscore table naming, full snapshot validation and initial reachability/job/service/current fault/history evaluation; synthetic SQL test suite added.
- [x] Initial target-level PVE consolidation, rolling CPU/OOM analysis and cron-aware missing-report views implemented and synthetic CI passed.
- [ ] Complete exact slot reconciliation, inferred fault history, frequency-derived warnings and target identity mapping; live functional and performance acceptance still open.
- [ ] Receiver-side installation, actual data and grants, query performance and dashboard acceptance on development; no sender DDL or changes to existing raw tables.

### Development test gate (2026-12-11)

Initial central evaluation, rolling CPU/OOM, Proxmox target consolidation and cron-aware missing-report/current job-fault views are implemented on development; see [database README](../database/README.md) for precise limitations. Begin controlled integration acceptance before further automatic service intervention development. Verify checkout/branch, local overrides and stable UUID, scheduler with existing delays and opt-in automatic delay, functional events plus job-run correlation, valid complete config-snapshot including disabled jobs, actual receiver types/records and optional SQL installation, then exercise offline, missing reports, service expectations, CPU/OOM and PVE cases. Existing receiver tables are not rewritten. Automatic service intervention and structured action-history sender development remain separate; no promotion without operator approval. Inferred fault history, detailed slot reconciliation, PVE-to-device mapping, policy overrides and Grafana integration still open.

### Live acceptance checkpoint (2026-12-11)

Tested software revision: `112c73d16e13d237146e8fa63471b4443ffbfec4`. Framework and synthetic PostgreSQL 16 CI passed. Operator-side tests on development have begun; no release approval.

| Test | Result | Remaining acceptance |
| --- | --- | --- |
| T01 framework/checkout | Passed: sync, health-check, cron, configuration preservation; tracked executable-bit changes only, no local content changes. | Broader platform/lock tests separately. |
| T02 scheduler/jitter | Partial: computed automatic offsets matched the deterministic formula; observed minutely starts within 0–1 s of the calculated due time and successful execution. | Multi-minute offsets, catch-up, local overrides and longer observation. |
| T03 lifecycle | Partial: correlated running/success reports and manual runner invocation received; temporary per-job telemetry override removed after testing. | Failure/timeout/skip and remaining early-abort paths. |
| T04 snapshots | Partial: complete snapshots with enabled/disabled jobs, effective delays and changed local telemetry setting received. | Periodic unchanged snapshot, malformed data, reboot/initial state and more local overrides. |
| T05 receiver | Partial: automatic table/column creation and correlated reports verified. An INSERT failed initially with SQLSTATE 42703 for missing job_id; the three correlation columns later existed as TEXT and subsequent lifecycle records were received. Consistent with a schema-creation/INSERT race, not proven by a receiver trace. | Do not change receiver preemptively; monitor recurrence and document lost events. |
| T06 SQL evaluation | Partial: PostgreSQL 15/TimescaleDB installation of the separate evaluation schema successful; reachability query returned usable live data; reporting role required explicit schema USAGE and view SELECT grants. | Job missing-status query runs but fails performance acceptance; other functional views not fully tested. |
| T07 faults/history | Open. | Controlled positive/negative evidence, recovery and offline tests. |
| T08 PVE consolidation | Open. | Real target mapping and multi-observer validation after pilot acceptance. |
| T09 performance/duration | Open; blocking SQL finding below. | Query scaling and actual system/receiver overhead. |

### SQL performance blocker (2026-12-11)

An anonymized live comparison confirms the initial dynamic view implementation is not suitable for frequent dashboard refresh. Full `v_job_missing_status` returned a small result set in approximately 55 s via the dashboard, with EXPLAIN (ANALYZE, BUFFERS, SETTINGS) measuring approximately 61.09 s in PostgreSQL. Repeated heartbeat-history processing, JSON conversion/extraction of common columns, nested per-job lookups, large buffer traffic and temporary spill are visible in the plan. Cron computation and JIT add cost but are not the primary explanation. A separate direct latest-heartbeat DISTINCT ON query using typed device_id, time, db_version, exit_code and category returned in 25.536 ms (planning 0.790 ms), using the existing device/time index and TimescaleDB SkipScan. This is a narrower query, not an end-to-end speedup measurement for the full job view. Raw deployment identifiers, query plans and configuration stay outside the public repository.

Next implementation candidate (not yet implemented or approved for release):

- [ ] Preserve the existing source adapter contract while exposing typed common fields; use native indexed predicates where the physical columns exist, with compatible handling of missing optional columns. Avoid converting whole rows merely to filter common fields.
- [ ] Compute reachability/configuration/online epochs once per relevant query and batch latest job evidence instead of rescanning history for each job. Verify actual EXPLAIN plans; avoid assuming a CTE alone resolves the bottleneck.
- [ ] Optimize cron computations only after eliminating redundant scans; compare functional output against existing tests including DST, irregular plans, invalid data, disabled jobs and offline semantics.
- [ ] Re-run synthetic CI and live EXPLAIN (ANALYZE, BUFFERS, SETTINGS) on the same logical query and comparable data. Preserve history, event-time ordering, recovery semantics and optional-table compatibility. No arbitrary history truncation.
- [ ] Add indexes, materialized views or incremental evaluation state only if measured evidence after query restructuring warrants them; make schema changes explicit operator-side migration steps. No sender-side DDL or unrequested receiver changes.

Proposed performance acceptance targets (not yet confirmed by operator): current reachability <250 ms, current faults and job overview <500 ms, history <2 s on representative data. Do not treat these as universal guarantees. Suspend frequent refresh of expensive new views until retest. Further automatic service intervention/dashboard development remains deferred until the initial evaluation is usable. Resume with typed source/heartbeat and batched job evaluation optimization, not another installation or old-system diagnosis.
