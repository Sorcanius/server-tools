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

Architektur, Intervalle, Auswertungsregeln, Performanceziele und offene Tests: [Monitoring](monitoring.md). CPU als erste Komponente; weitere Jobs erst nach Implementierung registrieren. Allgemeine Datenbankoptimierung bleibt zurückgestellt. Gemäß neuer Betreiberentscheidung vom 2026-12-12 ist die Performance kein Blocker für die weitere Dashboard-Entwicklung; vor einer breiteren Freigabe bleiben Performance- und Integrationstests offen. Siehe aktuellen Receiver-/Dashboard-Checkpoint unten.

## Beschlossene nächste Entwicklung (2026-12-10)

- [ ] [Scheduler](../scheduler/README.md): deterministischer UUID-Faktor, kürzester regulärer Slotabstand bei unregelmäßigen Plänen, rückwärtsgerichtete Cron-Prüfung und sekundengenauer asynchroner Start; bestehende lokale Overrides, Locks und Catch-up erhalten.
- [ ] Einheitliche optionale Start-/End-Telemetrie im Job-Runner, allgemeine technische Fehler zentral, fachliche Informationen im Job; Soft-Limit-Warning ohne Abbruch, bestehende Timeouts beibehalten.
- [ ] Vollständiger effektiver Job-/Dienstkonfigurationssnapshot bei Start, Änderung und periodisch (stündlicher Default, lokal überschreibbar).
- [ ] [Monitoring](monitoring.md): neutrale Geräte-Offline-Semantik, Dienst-Sollzustand, monitoring_only als sicherer Standard, maximal ein freigegebener Eingriff je Störung, Aktionshistorie und Deaktivierungsprozess.
- [ ] Empfängervertrag, zentrale Auswertung und kontrollierte Abnahmetests; keine automatische DDL oder Freigabe.
- [ ] Noch separat konzeptionell besprechen: Benachrichtigungen. Dashboard-Umfang V3.1 bestätigt (2026-12-12): bisheriges Dashboard plus bereits besprochene Ergänzungen; technische Umsetzung und Abnahme bleiben offen.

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
| T03 lifecycle | Partial: correlated running/success reports and manual runner invocation received; temporary per-job telemetry override removal attempted; a subsequent snapshot and continued lifecycle reports show it remained effective. | Failure/timeout/skip and remaining early-abort paths. |
| T04 snapshots | Partial: complete snapshots with enabled/disabled jobs, effective delays and changed local telemetry setting received. | Periodic unchanged snapshot, malformed data, reboot/initial state and more local overrides. |
| T05 receiver | Partial: automatic table/column creation and correlated reports verified. An INSERT failed initially with SQLSTATE 42703 for missing job_id; the three correlation columns later existed as TEXT and subsequent lifecycle records were received. Consistent with a schema-creation/INSERT race, not proven by a receiver trace. | Do not change receiver preemptively; monitor recurrence and document lost events. |
| T06 SQL evaluation | Partial: PostgreSQL 15/TimescaleDB installation of the separate evaluation schema successful; reachability query returned usable live data; reporting role required explicit schema USAGE and view SELECT grants. | Job missing-status query runs but fails performance acceptance; other functional views not fully tested. |
| T07 faults/history | Open. | Controlled positive/negative evidence, recovery and offline tests. |
| T08 PVE consolidation | Open. | Real target mapping and multi-observer validation after pilot acceptance. |
| T09 performance/duration | Open; blocking SQL finding below. | Query scaling and actual system/receiver overhead. |

### SQL performance blocker (2026-12-11)

An anonymized live comparison confirms the initial dynamic view implementation is not suitable for frequent dashboard refresh. Full `v_job_missing_status` returned a small result set in approximately 55 s via the dashboard, with EXPLAIN (ANALYZE, BUFFERS, SETTINGS) measuring approximately 61.09 s in PostgreSQL. Repeated heartbeat-history processing, JSON conversion/extraction of common columns, nested per-job lookups, large buffer traffic and temporary spill are visible in the plan. Cron computation and JIT add cost but are not the primary explanation. A separate direct latest-heartbeat DISTINCT ON query using typed device_id, time, db_version, exit_code and category returned in 25.536 ms (planning 0.790 ms), using the existing device/time index and TimescaleDB SkipScan. This is a narrower query, not an end-to-end speedup measurement for the full job view. Raw deployment identifiers, query plans and configuration stay outside the public repository.

Initial implementation plan (partially exercised as operator-side previews; see subsequent checkpoint; not approved for release):

- [ ] Preserve the existing source adapter contract while exposing typed common fields; use native indexed predicates where the physical columns exist, with compatible handling of missing optional columns. Avoid converting whole rows merely to filter common fields.
- [ ] Compute reachability/configuration/online epochs once per relevant query and batch latest job evidence instead of rescanning history for each job. Verify actual EXPLAIN plans; avoid assuming a CTE alone resolves the bottleneck.
- [ ] Optimize cron computations only after eliminating redundant scans; compare functional output against existing tests including DST, irregular plans, invalid data, disabled jobs and offline semantics.
- [ ] Re-run synthetic CI and live EXPLAIN (ANALYZE, BUFFERS, SETTINGS) on the same logical query and comparable data. Preserve history, event-time ordering, recovery semantics and optional-table compatibility. No arbitrary history truncation.
- [ ] Add indexes, materialized views or incremental evaluation state only if measured evidence after query restructuring warrants them; make schema changes explicit operator-side migration steps. No sender-side DDL or unrequested receiver changes.

Proposed performance acceptance targets (not yet confirmed by operator): current reachability <250 ms, current faults and job overview <500 ms, history <2 s on representative data. Do not treat these as universal guarantees. Suspend frequent refresh of expensive new views until retest. Further automatic service intervention remains deferred. The newer operator priority and next test are recorded below.


### Receiver performance checkpoint (2026-12-12)

Operator decision, 2026-12-12 (exact decision time not established): finish the existing installation and usable dashboard V3.1 first; investigate individual monitoring findings and historical delivery gaps afterwards. Subsequent decision on 2026-12-12 (exact decision time not established): stop performance optimization at preview 10 including the work_mem benchmark; finish dashboard development even if current queries take a long time. A stable SQL interface permits independent parallel dashboard and database work. The previous performance-first development gate is superseded; broader release acceptance remains open. This changes work ordering, not fault semantics or release requirements. No approval to promote branches or enable automatic intervention.

**Live receiver audit:** the V3 raw table inventory, common field types, device identity, current job configuration and lifecycle correlation were checked on the pilot receiver. All expected implemented source tables existed, active jobs had reports in the inspected 24-hour window, and no duplicate event IDs or UUID/FQDN conflicts were found within that window. Complete snapshots and correlated successful job runs were received. Historical cadence-gap candidates remain, including a storage observation coinciding with the known first-column INSERT failure. Some optional/rare-event columns are not yet present. The CPU job telemetry override is still effective according to later snapshots and lifecycle reports despite the attempted removal. Monitoring severities are observed findings, not proof of collector failure. These are bounded checks, not complete delivery or functional acceptance. No raw receiver changes are required for the next step.

**Operator-side SQL previews:** baseline revision remains `112c73d16e13d237146e8fa63471b4443ffbfec4`. Updates 1–10 were executed on the live receiver and EXPLAIN results obtained (latest state below). These are not yet integrated into the generic repository installer; full functional equivalence and CI are outstanding. No new indexes, persistent materialized views, source table changes or sender DDL were used.

| Step | Change | Measured result |
| --- | --- | --- |
| 1 | Typed adapter (`v_events_typed`, `v_valid_events_typed`), compatible legacy projection, native common-field predicates with fallback for absent columns, batched job evidence. | `v_job_missing_status`: 61.09 s to 11.148099 s. |
| 2 | Reuse reachability inside online-epoch/job missing-status evaluation, reduce repeated heartbeat joins. | Same job query: 5.935969 s. |
| 3 | Direct typed heartbeat latest-time DISTINCT ON, retrieve full tied rows only afterwards and retain deterministic event_id/body ordering. | `v_device_reachability`: 813.100 ms (previous approx. 1338 ms); heartbeat lookup approx. 1.055 ms. Direct validated heartbeat test with warm cache: 0.597 ms, SkipScan on both chunks. |
| 4 | Materialize latest valid config once per reachability query, derive heartbeat expectation from that result. | Reachability: 292.829 ms; snapshot validation approx. 291 ms. |
| 5 | Materialize PVE fault points once for history and recovery lookup; materialize CPU intervals with same/next 15-minute bucket keys for equijoin plus original exact time and validity predicates. | Both fault views together: 108.612403 s, JIT enabled. |
| 6 | `v_local_fault_points` and `v_pve_fault_points`: per-event maps of violations instead of cross-event historical joins; preserve normal-evidence rules and target consolidation. | 129.864906 s with JIT; 74.569478 s with JIT off. |
| 7 | `v_fault_history`, `v_pve_fault_history`: reverse chronological episode grouping and next-normal cumulative minimum using expanding prefix windows. | 61.888493 s, JIT off. |
| 8 | New ordinary `v_valid_config_events`, reused in `v_latest_config` and `v_job_config_epochs`: validate distinct exact projected validation inputs once per query; retain missing-key distinctions, textual JSONB representation and C collation. | 39.835816 s, JIT off; example 81 snapshots / 16 distinct inputs, validation approx. 280 ms vs 2190 ms. |
| 9 | Compact PVE fault point projection before sorting, preserve full original body tie-break for tied valid events; batch latest lifecycle runs in `v_job_overview`. | 39.607567 s, JIT off; major PVE sort approx. 272 to 52 MiB, negligible total runtime reduction. |
| 10 | `v_current_faults` and `v_pve_current_faults` read valid point streams directly and aggregate only the still-open episode in reverse order. Full history views remain separate. | 30.900947 s, JIT off. |

These measurements are workload-specific and cache-sensitive. Same result row counts do not prove semantic equivalence. Step 3/4 previews used a deployment-specific direct heartbeat reference; generic integration must retain operator-selected schema/naming, absent optional sources and PostgreSQL without TimescaleDB. Use a generated source-specific typed heartbeat adapter with an empty/fallback projection as needed, not a hardcoded deployment schema. Keep event-time validity, tie breaking and prior view contracts. Step 5 does not change window lengths, weighting, coverage requirements or severity thresholds. An interval ending in bucket B can contribute to endpoints in B or B+15 min only, since the original strict end_time > endpoint - window predicate and maximum window of 900 s remain. No history truncation.

**Historical blocking measurement after step 4:** combined EXPLAIN (ANALYZE, BUFFERS, SETTINGS) of reachability, current faults, monitored services, PVE current faults and job overview took 307.640463 s (100 rows). Approximate append-child durations: PVE faults 203.1 s, current faults 96.1 s; remaining three much smaller. Planning 454 ms, JIT approx. 5.16 s. Large temporary spills and repeated PVE fault-point evaluation for recovery lookup are visible; CPU rolling interval range join is another optimization candidate. Combined child timings are not isolated benchmarks. Do not enable frequent refresh of the expensive views yet.

**Baseline measurement after step 10 (2026-12-12):** both fault views combined return seven current rows in 30.900947 s, with JIT disabled as confirmed by EXPLAIN SETTINGS. Append finishes at 29.300144 s (local current faults at approx. 17.95 s, PVE approx. 11.35 s, other overhead approx. 1.60 s). Shared buffers hit 79,729 / read 13,943; temporary blocks read 101,380 / written 90,785 (approx. 792 / 709 MiB for 8 KiB blocks). Previous combined measurements have different data volumes, cache conditions and sometimes row counts; they are not controlled semantic comparisons. Step 6 removed the original joins which had rejected approx. 34.8 million and 31.6 million combinations in step 5; these are rejected intermediate combinations, not stored records. Live queries still process complete valid point streams despite the separation of current and historical episodes. Point preparation, counter analysis, job expectations and PVE JSON extraction/sorting remain the main cost. Do not equate faster execution or plausible result counts with acceptance.

**JIT finding:** step 6 with JIT enabled spent 64.589327 s compiling (including 37.573 s optimization and 26.413 s emission; 2090 generated functions). The repeated query with session-local JIT disabled ran in 74.569478 s instead of 129.864906 s, approx. 42.6% lower elapsed time. The operator reports similar behavior on other SQL workloads. All later measurements used `jit = off`. Keep JIT disabled in the benchmark connection for comparable measurements. No global, database-wide or role-level default change confirmed. Benchmark with and without JIT where relevant; any reporting-role-specific default remains an operator decision, not a software installation prerequisite.

**Completed work_mem benchmark (2026-12-12):** preview 10 with session-local `jit = off` and `work_mem = '64MB'` returned seven rows in 23.461800 s (Append: 23.425671 s, planning: 202.498 ms). Compared with 30.900947 s, about 24.1% lower elapsed time. Temporary blocks read/written 9,521/25,936 (74.4/202.6 MiB at 8 KiB), previously 101,380/90,785. Shared blocks hit/read 78,453/15,306. Both settings confirmed in the plan. No persistent parameter changes. Work_mem is per operation/worker, not a per-query memory cap. Do not prescribe this value globally. Further optimization/caching is deferred by the operator.

### Dashboard/database interface decision (2026-12-12)

Approved by operator, 2026-12-12 (exact decision time unknown; subsequent to the work_mem benchmark). This supersedes the earlier requirement to obtain usable SQL response times before dashboard development and the proposed cache-architecture decision as an immediate next step.

- Complete the dashboard first, irrespective of current query duration. Dashboard and database implementation can proceed independently/in parallel. Do not make progress on dashboard design depend on further SQL performance work or completion of all database features.
- **Every dashboard access** must use a stable, explicitly defined SQL view or function, including measurements, diagrams, history, inventory, variable queries, maintenance, quality checks and faults. Do not access physical source tables directly or reconstruct domain-specific evaluation rules in Grafana. Presentation-only filtering, time-range selection, aggregation for chart rendering, formatting and ordering are permitted. Domain semantics belong to the database side.
- The interface contract covers view/function names, input parameters, output column names/types, units, row identity/cardinality, timestamps, NULL/unknown meaning, validity, severity and historical semantics. Use explicit projections; retain compatibility for existing consumers. Additive fields can be introduced on demand. Breaking changes require an explicit compatibility/versioning plan and coordinated migration. Do not expose internal implementation choices as dashboard requirements.
- Database-side implementations may later change source selection, joins, validation, intermediate computations, indexing, cached/materialized/incremental results or refresh mechanisms without changing the dashboard-facing contract. No approval yet for a particular cache/storage implementation, refresh cadence or persistent parameter setting. Preserve full raw history and existing fault/normal-evidence semantics.
- **Missing interface data does not block dashboard development.** Dashboard queries may explicitly reference planned views/functions or columns before they are implemented. The affected panel may fail until database development delivers them; this is acceptable in the development draft, not proof of data correctness or release readiness. Do not hide such failures as zero/normal/healthy or use fabricated fallback values or direct raw table workarounds. Other panels and layout development continue.
- Record each identified gap in the repository as an open database-side work item: panel/consumer; exact requested view/function and field/parameter; expected SQL type, unit and business meaning; row key and time/NULL semantics where relevant; current availability and acceptance example. Mark as planned/unimplemented until delivered and verified. Dashboard work defines the need; database work owns implementation and correctness. Interface changes are communicated through the documented contract, not ad-hoc rewrites in each panel. Do not invent exact field names/types for needs that have not yet been specified. Document discovered gaps as they arise; a later fully working integrated dashboard still requires acceptance of its required interfaces.

**Initial interface inventory and backlog** (working design, not a claim of installation): existing `server_tools_eval` views cover core semantics. A dedicated dashboard-facing namespace `server_tools_dashboard` with thin explicit projections over the evaluation layer is the current implementation proposal; namespace and detailed column contract are not separately approved or live validated yet. The initial local SQL draft defines the following access groups. Use these as a starting point, not a freeze of untested field definitions.

| Consumer | Candidate dashboard access | Database-side open work |
| --- | --- | --- |
| Device inventory, variables, regular/long-term offline lists | `devices` | Stable identity/metadata/neutral reachability; confirm exact output types. |
| Active device and detail panels | `active_devices`, `current_faults`, `fault_frequency` | Confirm observed and inferred fault contracts; frequency-derived alarms still missing; PVE target mapping separate. |
| Expected services | `monitored_services` | Preserve explicit removal, stale/unknown and offline semantics. |
| Jobs and lifecycle | `jobs`, `job_deadlines`, `job_runs` | All configured jobs vs actual runs; exact slot reconciliation and inferred incident history still open. |
| History | `fault_history`, `fault_frequency` | Observed episodes only so far; full inferred history and frequency-derived alerts pending. |
| Proxmox | `pve_current_faults`, `pve_fault_history`, `pve_fault_frequency`, `pve_objects`, `pve_placement_changes`, `pve_tasks` | Target/device mapping, per-guest backup success/age, replication runtime and actual migration source/destination remain open. No observer-to-target substitution. |
| Measurement and heartbeat history | `heartbeat_events`, `heartbeat_points`, `heartbeat_changes`, `heartbeat_state(from_at,to_at,device_ids)`, `cpu_rolling`, `oom_events` | Historical heartbeat timeline is sampled and reported-interval based, not exact historic scheduler reconstruction. Further metric projections as required by panels. |
| Maintenance and actions | `maintenance_events`, `latest_maintenance`, `actions` | Existing text-based classification is transitional; structured action history is not implemented. |
| Data quality | `data_quality`, `identity_conflicts` | Explicit validation, distinguish missing/invalid UUID and legacy contract records. |

The initial local dashboard-interface SQL draft is not installed or part of the generic installer. No finished V3.1 JSON/import has yet been confirmed. The existing V3 export remains the layout/style baseline. Preserve previous dashboard functions while migrating all direct accesses to the interface; log each unavailable field as a concrete database backlog item during panel work.

### Rollout and version compatibility (2026-12-12)

Approved operator decisions, 2026-12-12 (exact decision time not established). Keep the rollout simple (KISS); these are target requirements, not claims of implementation or release acceptance.

- Three independently installable, versionable and updatable components: decentralized server-tools, central database evaluation, and Grafana dashboard. A normal update of any component must not require simultaneous updates of the others. Keep the existing repository and release channels; no additional repository or orchestration system is required.
- The operator's promotion to the assigned release branch is the rollout authorization: `development` for development installations, `testing` for integration/test installations, `main` for production. On the next regular update run, fetch and apply the approved changes automatically without a second routine installation approval or separate maintenance window. The normal update interval is one hour (3600 seconds); preserve documented local configuration overrides and opt-in, existing security boundaries and explicit launcher-update procedure. Do not make database installation a sender-side operation or grant senders DDL permissions. Existing local settings, persistent state and raw history must survive updates.
- Aim for compatibility in both directions across component versions and arbitrary routine update order. Older senders and queued events must remain usable with newer receivers; newer senders should preserve existing contracts and older receivers should tolerate additive fields/extensions where feasible. Existing dashboard view/function contracts remain stable; newer dashboards on older databases should retain existing functionality where possible. New panels may lack data or fail in development until their documented database interfaces are implemented. Do not disguise missing data as healthy or claim full release readiness before required interfaces pass acceptance.
- Prefer additive changes and, where needed, parallel versioned interfaces. Unavoidable incompatible changes are permitted as planned exceptions: explain the reason and effects, identify affected components, coordinate order and timing with the operator, allow enough time for migration/testing, and plan a safe recovery path appropriate to the change. Do not put such changes into automatic rollout before explicit coordinated approval. No fixed compatibility support period or exhaustive version matrix is required at this stage.
- KISS initial update failure handling: log failures and report them centrally via existing monitoring where available. Preserve the last usable state where feasible; retry at the next regular update run only if safe, retaining existing configured framework retry and integrity protections. Database migrations must fail safely and be repeatable or have a documented recovery procedure. No general automatic rollback system, separate update orchestrator or extra approval service for now.
- Minimal update monitoring: report the actually installed/applied version, time and result of the last update, including failure; distinguish a fetched revision from a successfully applied revision. Reuse existing monitoring and version metadata rather than building a separate platform. Existing tests, applicable integration acceptance and the operator's manual branch promotion remain the release gates. KISS does not waive the existing checks listed above.

Implementation status and follow-up:
- [ ] Check existing sender sync, retry, revision reporting and failure telemetry against these rules; extend only missing behavior.
- [ ] Define and implement independent database and dashboard update entry points, version/application status and safe update paths. The existing explicit receiver-side SQL install and dashboard import are not yet an automatic update mechanism.
- [ ] Verify mixed-version compatibility, safe failure/retry, local configuration and data preservation, and successful update reporting with existing test mechanisms. Plan incompatible releases individually when needed.

Dashboard V3.1 scope remains the existing dashboard plus previously agreed additions; no new scope decision is needed. Continue dashboard development now; the rollout implementation tasks above and deferred performance work do not block layout development. Existing integration/release requirements remain in force.

**Resume here: dashboard V3.1, not further performance tuning or reinstall.**

- [ ] Build V3.1 from the existing dashboard export. Define necessary stable views/functions and panel requirements; allow documented unresolved queries during development. Complete layout and import/test available panels independently of missing DB features. Disable automatic refresh during initial development if necessary to avoid overlapping expensive queries; this is a proposed local operational default, not an acceptance requirement or a global setting.
- [ ] Capture actual field-level interface gaps as they are found, implement them on the database side and test contract compatibility. Final dashboard integration acceptance remains distinct from visual/layout completion.
- [ ] Deferred database performance work: if needed, evaluate periodic computed results, different source selection and reuse of intermediate computations behind the same interface. Earlier suggestions of live reachability, one-minute current data and hourly historical data remain unapproved candidates. Decide refresh cadence, staleness display, late/out-of-order observations, atomic publication, overlapping runs, restart/rebuild and failure behavior before implementing persistent or transient state. No cache tables, materialized views, refresh jobs or retention changes approved/installed.
- [ ] Independent database development track: integrate tested previews generically into `database/sources.sql`, `status.sql`, `job-expectations.sql`, `counters.sql` and `proxmox.sql` as applicable. Preserve source adapter API and dependent view output types/ordering; validate both naming modes, missing tables/columns, invalid/latest snapshots, duplicate events, tie cases, legacy events, disabled/offline jobs, DST, CPU bucket boundaries/coverage, PVE contradictory reports and recovery. Keep the step 8 validation key projection synchronized with valid_snapshot; ensure no conflation of textual numeric forms or absent/null keys. Check exact equivalence of steps 6/9 per-event maps and tie-breaking, step 7 reversed episode membership/next-normal, and step 10 open-episode fields including onset, peak, last and first error time against the full-history implementation. Synthetic sequence checks reported during preview work do not replace PostgreSQL integration tests. Run synthetic SQL tests/CI, compare semantic results against baseline and repeat live measurements. No full equivalence or release claim yet.
- [ ] Dashboard V3.1 layout/functional acceptance (can progress independently of DB work): preserve existing operator-export appearance and existing history/maintenance panels. Top sectors only active Warning/Error/Critical: own-device aggregation, then individual problems. Neutral offline alone never triggers these sectors; expected-active services on offline devices remain critical. Separate PVE target faults until mapping exists; never assign guest fault to observer. Regular device inventory includes offline up to 30 days, then separate long-term list. Add filterable expected/observed services, jobs, PVE, history/frequency. Frequency-derived alarms and structured action-history remain unimplemented; do not imply otherwise. Use a measured safe refresh cadence; expensive history panels can be collapsed/on demand. Final layout and import acceptance remain open.
- [ ] After usable dashboard installation, investigate audit findings and complete controlled offline/recovery/failure/timeout/skip, PVE multi-observer, longer operation and broader rollout tests. No automatic remediation or branch promotion without approval.

Reference benchmark for later database optimization (already completed; not the next dashboard task). Run setup separately in the same dedicated SQL connection, once, not auto-refresh:

```sql
SET jit = off;
SET work_mem = '64MB';
```

```sql
EXPLAIN (ANALYZE, BUFFERS, SETTINGS)
SELECT 'current_faults' AS section, to_jsonb(v) AS data
FROM server_tools_eval.v_current_faults v
UNION ALL
SELECT 'pve_current_faults', to_jsonb(v)
FROM server_tools_eval.v_pve_current_faults v;
```

After the benchmark, restore the previous session settings (or close the dedicated connection). The operator-side preview SQL and rollback files 1–10 were delivered in the development conversation; they are not canonical installation files. Raw plans, private source schema names and deployment-specific configurations are intentionally not published. This checkpoint is documentation only; no code integration, database migration, dashboard import or new CI result is asserted. The SQL previews 1–10 remain operator-side experiments awaiting generic implementation and functional acceptance. The stable-interface and independent-development policy above is approved; the concrete interface schema/SQL draft remains subject to implementation and testing.
