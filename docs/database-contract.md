# Verbindlicher MQTT-Datenbankvertrag

Äußeres MQTT-Schema 2 bleibt unverändert. Der nachfolgende DB-Vertrag Version 3 (`db_version: 3`) ist der verbindliche Soll-Standard für alle Neuentwicklungen und künftigen Erweiterungen der DB-Schnittstelle, unabhängig von Job/Service/Projekt/Tool.

**Umsetzungsstand:** Die gemeinsame MQTT-Bibliothek erzeugt neu erstellte Ereignisse als Version 3 (`db_version: 3`) mit persistenter Installations-UUID. Die zentrale Serialisierung komplexer freigegebener Werte ersetzt das frühere PV-Experiment. Alte vorbereitete V2-Ereignisse bleiben beim Versand unverändert, V1 wird weiterhin auf V2 projiziert. Empfänger-/Tabellenmigration und Live-Abnahme bleiben offen.

## Grundregeln

- Der Sender entscheidet über DB-Felder, ausschließlich über `payload.db`. Ein Feld in details allein erzeugt keine Spalte. Eine explizite, injektive Zuordnung in `lib/mqtt.sh` ist verbindlich; keine Überschneidung mit gemeinsamen Feldern. Neue Sender müssen Zuordnung, Einheiten, Datentypen und Tests ergänzen.
- SQL-Bezeichner kleingeschriebenes snake_case, möglichst kurz und eindeutig. Keine Strukturpräfixe `system_`, `details_`, `service_`. Fachliche Präfixe wie client_, disk_ oder config_ sind erlaubt. Einheiten beispielsweise _s, _ms, _bytes, _pct, _c, _w, _wh; Byte/s ausdrücklich _bytes_s, nicht bps. Keine Änderung fachlicher Einheiten durch Umbenennung. Serialisierte JSON-Objekte und -Arrays behalten ihren fachlichen Vertrag.
- Tabelle aus `service.name` (Bindestriche durch Unterstriche ersetzen; Bezeichner validieren), zeitbasierte Tabelle je Service, nicht je Host. Nur db wird gespeichert; keine zusätzliche Service-Spalte, keine MQTT-Schemaversion in db, kein redundanter UTC-/lokaler Zeitstempel. Andere Payload-Teile bleiben für fachliche Verarbeitung verfügbar.
- `time` ist Ereigniszeit in UTC als ISO-8601-String; Empfänger schreibt sie explizit als timestamptz, nicht NOW() und nicht zusätzlich als Textspalte. Zeitzonenoffset bleibt erhalten. Bei Bedarf Empfangszeit separat als bewusst vereinbartes Feld, nicht stillschweigend.
- Pflichtfeld `time`: bei Erzeugung und vor Veröffentlichung vorbereiteter Nachrichten zentral validieren. Zulässig ist ein tatsächliches Kalenderdatum (Jahr 0001–9999) in UTC mit Sekundenauflösung (`YYYY-MM-DDTHH:MM:SS+00:00` oder `Z`) und exakter Übereinstimmung mit `system.timestamp_utc`. Fehlende, leere, ungültige oder abweichende Werte verhindern die Veröffentlichung mit `INVALID_EVENT_TIME`; keine automatische Ersetzung durch die aktuelle Zeit. Auch V1-Queue-Events müssen nach der Projektion diese Prüfung bestehen. Pi-hole nutzt die Prüfung bei der Ereigniserzeugung, bevor der persistente Publisher die Nachricht erhält.
- Datentypen und Einheiten beibehalten; Integer passend zur Wertebreite (z.B. große Byte-Zähler bigint), numerische Werte numerisch, boolesch boolesch. Komplexe Werte gemäß dem nachfolgenden V3-Standard serialisieren. Null bleibt unbekannt; fehlende optionale Felder bleiben fehlend. Keine redundanten abgeleiteten Messwerte oder lokalen Schwellwerte historisieren.
- Keine Geheimnisse im DB-Objekt, keine beliebigen Details oder unbereinigten Credential-Werte. Bei inkompatibler Änderung DB-Version erhöhen und Empfänger-/Tabellenmigration dokumentieren.

## V3 – flacher DB-Block und komplexe Werte

- `payload.details` bleibt fachlich unverändert; native Arrays und Objekte sind dort zulässig.
- Jeder Wert unmittelbar unter `payload.db` ist ein JSON-Skalar (String, Zahl, Boolean oder null). Native Arrays und Objekte sind in V3 dort nicht zulässig. Explizit freigegebene komplexe Felder werden als jeweils ein gültiger, kompakter JSON-String übertragen, der sich verlustfrei zur ursprünglichen Struktur zurückwandeln lässt. Die innere Struktur wird weder geflattet noch auf zusätzliche Spalten verteilt.
- Die Serialisierung soll zentral in `lib/mqtt.sh` bei der DB-Projektion erfolgen, nach der Feldfreigabe und vor dem Versand. Bereits skalare Werte (auch gewöhnliche Strings, die wie JSON aussehen) bleiben unverändert. Keine doppelte Serialisierung. Leere Arrays und Objekte werden zu `"[]"` und `"{}"`, echtes null bleibt null, fehlende Felder bleiben fehlend.
- SQL-Zieltyp für serialisierte komplexe Werte ist `text`. Bei fachlicher Nutzung können diese ausdrücklich dokumentierten Felder mit `::jsonb` und z.B. `jsonb_to_recordset()` wieder aufgelöst werden. Keine automatische JSON-Erkennung oder Typumwandlung anhand beliebiger Textinhalte. Zeitstempel und übrige skalare Felder behalten ihre vereinbarten SQL-Typen.
- Empfänger übernehmen ausschließlich die freigegebenen DB-Felder ohne rekursives Flattening. Eine Nachricht mit n unterschiedlichen DB-Feldern erzeugt höchstens n entsprechende Spalten; die Anzahl innerer Elemente verändert das Tabellenschema nicht.
- Ereignisse mit unterschiedlichen `event_id` dürfen auch bei gleichem MQTT-Topic und kurzen Abständen nicht durch Anti-Polling zusammengefasst werden. Duplikaterkennung anhand der `event_id`; eine kurze Filterfrist ersetzt keine dauerhafte datenbankseitige Idempotenz, falls diese benötigt wird.
- Jede neue komplexe DB-Spalte ist mit Feldname, fachlicher Struktur, Transportkodierung und SQL-Typ explizit zu dokumentieren. Tests prüfen Skalare, Rückumwandlung, leere Werte, null, fehlende Felder sowie unveränderte fachliche Daten. Die Versionsangabe muss der tatsächlich erzeugten Projektion entsprechen.

Beispiel (gekürzter Ausschnitt):

```json
{
  "schema_version": 2,
  "details": {
    "intervals": [{"power_w": 300, "energy_wh": 300}]
  },
  "db": {
    "db_version": 3,
    "intervals": "[{\"power_w\":300,\"energy_wh\":300}]"
  }
}
```

## Gemeinsame Spalten (17 in V3)

| Spalte | Quelle / SQL-Typ |
| --- | --- |
| db_version | 3 (neu erzeugte V3-Ereignisse), 2 (V2/alte V1-Queue) / integer |
| device_id | system.device_id / text, UUID v4 im kanonischen Kleinbuchstabenformat; null nur bei Framework-Diagnosen ohne verfügbare Identität, bei historischen V1/V2 nicht nachträglich erfinden |
| event_id | event_id / text |
| time | system.timestamp_utc / timestamptz |
| hostname | system.hostname / text |
| fqdn | system.fqdn / text |
| username | system.user / text |
| ip | system.ip / text |
| mac | system.mac / text |
| os | system.os / text |
| kernel | system.kernel / text |
| arch | system.arch / text |
| git_branch | system.git_branch / text oder null |
| timezone_offset | system.timezone_offset / text |
| category | details.category / text |
| message | details.message / text |
| exit_code | details.exit_code / integer |

`git_branch` beschreibt den tatsächlich ausgecheckten Branch. Root liest Git direkt; unprivilegierte installierte Sender lesen die vom Dispatcher publizierte Branch-Datei. Kommentiertes oder fehlendes lokales branch-Override bedeutet main als Auswahl, aber nicht als Ersatz für nicht nachweisbare Checkout-Metadaten. Bei unbekanntem Branch null statt irreführender Angabe. Git-Metadaten und lokale Sync-Konfiguration bleiben root-only.

`device_id` bezeichnet die Installation, nicht die Hardware, den Hostnamen, die IP/MAC oder die Proxmox-ID. Root liest das dauerhafte Original, unprivilegierte Sender die vom Dispatcher veröffentlichte Kopie. Neue reguläre Ereignisse ohne gültige UUID werden nicht erzeugt. V3-Publish validiert Übereinstimmung von system/db und die skalare Projektion. Framework-Diagnosen dürfen ausnahmsweise null senden. Siehe [README: Dauerhafte Geräteidentität](../README.md#dauerhafte-geräteidentität). Empfänger gruppieren nach UUID; bei Altdaten ohne UUID FQDN nur als vorläufige Zuordnung verwenden, Backfill erst nach eindeutiger Prüfung. Identität ist kein Authentifizierungsnachweis; Klone müssen explizit neu identifiziert werden.

## Optionale additive V3-Ausführungskorrelation (2026-12-11)

Neu erzeugte Ereignisse mit gültigem Scheduler-Kontext enthalten zusätzlich `job_id` (TEXT), `run_id` (kanonische UUID v4, TEXT) und `scheduled_at` (UTC ISO-8601, TEXT). Sie korrelieren eine geplante Ausführung, während `event_id` weiterhin eine einzelne Nachricht identifiziert. Alte/manuelle Ereignisse ohne Kontext behalten ihre bisherige Projektion; V1/V2-Replay unverändert. Keine nachträgliche Erfindung von Run-IDs. Der Kontext wird explizit aus den vom Runner gesetzten Umgebungsvariablen übernommen, nicht aus beliebigen Details. `scheduled_at` kann empfangsseitig als timestamptz ausgewertet werden.

## Services und Spaltenzuordnungen

Die Quelle ist jeweils `details.<Quellfeld>`. Gleiche Namen bleiben unverändert; die nachstehende Liste enthält ausschließlich explizit freigegebene spezifische Felder. Diese bestehenden Zuordnungen bleiben bei der V3-Migration erhalten; komplexe Werte ändern erst mit der tatsächlichen Umstellung ihre Transportkodierung und ihren SQL-Zieltyp.

### config-snapshot

Vollständiger Soll-Konfigurationssnapshot (Schema des Snapshot-Inhalts: `snapshot_version=1`, unabhängig vom DB-Vertrag V3). `snapshot_version`, `snapshot_interval_s`, `snapshot_offset_s` INTEGER; `snapshot_status` TEXT (complete), `snapshot_hash` TEXT (SHA256 des kanonisch serialisierten Inhalts ohne Hashfeld), `cron_timezone` TEXT (IANA), `git_commit` TEXT. `groups` (Objekt Gruppenname → Boolean), `jobs` (Array), `services` (Array) sind kompakte JSON-Strings mit SQL-Zieltyp TEXT. Alle bekannten Jobs und Gruppen werden gemeldet, auch deaktivierte. Jobobjekte: job_id, service_name, group, enabled (effektive Freigabe), job_enabled (Einzelfreigabe), schedule, interval_s (integer/null), max_delay_s (integer/null), delay_source (auto/override/legacy/unavailable), offset_s (integer/null), timeout_s, expected_duration_s (integer/null), run_telemetry (Boolean). Serviceobjekte: name, expected (active/inactive); nur bei aktivem Dienstmonitoring tatsächlich konfigurierte Dienste, sonst explizit leeres Array. Der Snapshot ist keine Zustandsmessung. Es werden keine ungültigen/unvollständigen Vollmeldungen erzeugt; Empfänger validiert Version und Struktur und erhält den zuletzt gültigen Stand nach Ereigniszeit pro device_id. Kein DDL durch Sender. Alter Snapshot/keine Meldung darf nicht als leere Konfiguration interpretiert werden.

### job-run

Zusätzlich zur Ausführungskorrelation: `run_status` (TEXT: running, success, failed, timeout, skipped), `started_at`, `finished_at` (UTC ISO-8601, TEXT, null wenn unbekannt), `duration_s`, `timeout_s`, `expected_duration_s` (INTEGER Sekunden, nullable wo nicht bekannt; timeout_s=0 bedeutet unbegrenzt), `reason` (TEXT, begrenzter technischer Code oder null). `exit_code` ist der technische Exitcode, nicht die fachliche Severity des beobachteten Systems. Bei skipped wird kein tatsächlicher Start erfunden. Ein fehlender Abschluss beweist keinen weiterlaufenden Prozess. Die Zuordnung in `lib/mqtt.sh` ist additiv; keine Sender-DDL. Live-Empfang und zentrale Auswertung sind noch offen.

### heartbeat

`uptime_seconds` → `uptime_s`, `server_tools_commit` → `git_commit`, `interval_seconds` → `interval_s`.

### monitoring-cpu

`scope`, `boot_id`, `collection_status`, `error_code` (text); `cpu_capacity_cores`, `sample_duration_s`, `cpu_usage_percent` → `cpu_usage_pct`, `cpu_iowait_percent` → `cpu_iowait_pct`, `cpu_steal_percent` → `cpu_steal_pct`, `load_1m`, `load_5m`, `load_15m` (double precision); `cpu_usage_usec` (bigint, cumulative cgroup CPU microseconds); `interval_seconds` → `interval_s` (integer or null).

`cpu_ticks` (object of cumulative user/nice/system/idle/iowait/irq/softirq/steal ticks, guest already included), `cpu_psi` (object keyed by some/full, avg10/60/300 percent and total microseconds), `violations` (array of metric, severity, value objects; preserves the device evaluation, not the threshold configuration) are JSON strings / SQL TEXT in V3. Local short-sample percentages cannot be reconstructed exactly from sparse cumulative snapshots and are retained. Effective thresholds stay in details only. Scope `system` or `cgroup-v2-visible-root`; null/unknown for unavailable observations. Container host-wide load/iowait/steal are not substituted. `category` is the maximum reported local severity; `exit_code=0` means observation produced, not that the observed system is healthy. Central scope validation, resets and rolling analysis are separate. No DDL.


### Standard monitoring (additional services)

All eight services below add `scope`, `boot_id`, `collection_status`, `error_code` (text), `interval_seconds` → `interval_s` (integer), and `violations` (JSON array encoded as TEXT, items metric/severity/value and optional target). Collection statuses: ok, partial, unknown, not_applicable, not_configured. Missing and partial data must not clear existing issues. `info` is a successfully produced observation, not a universal health assertion. No automatic DDL. SQL receiver creates initial tables; operator verifies the types manually.

| Service | Additional SQL columns and types |
| --- | --- |
| monitoring-memory | ram_total_bytes, ram_available_bytes, ram_used_bytes, ram_free_bytes, ram_cache_bytes, ram_buffer_bytes, ram_current_bytes, swap_total_bytes, swap_used_bytes, swap_in_pages, swap_out_pages, oom_kill_count: bigint; memory_method, ram_capacity_source, swap_capacity_source: text; memory_psi: TEXT JSON object |
| monitoring-io | interfaces, block_io: TEXT JSON arrays; io_psi: TEXT JSON object |
| monitoring-filesystem | filesystems: TEXT JSON array |
| monitoring-services | services: TEXT JSON array |
| monitoring-system | systemd_state: text; failed_units: integer; failed_unit_names: TEXT JSON array of unit-name strings; time_synchronized, reboot_required: boolean; uptime_s: bigint |
| monitoring-raid | arrays: TEXT JSON array |
| monitoring-smart | disks: TEXT JSON array |
| monitoring-inventory | cpu_model, virtualization, hardware_model: text; logical_cpus, page_size_bytes: integer |

Inner structures, preserved as native objects in details:

- memory_psi/io_psi: some/full objects with avg10/avg60/avg300 percentages and cumulative total microseconds. Memory byte fields are absolute quantities. Cgroup ram_used_bytes approximates working set (current minus inactive_file); available estimated from the selected capacity. Prefer finite visible cgroup limits; if unavailable, accept MemTotal/SwapTotal only from an unambiguous separately mounted fuse.lxcfs /proc/meminfo. Capacity sources are cgroup, lxcfs, proc-meminfo or null; LXCFS capacity is a virtualized reported capacity, not proof of an enforced hard limit. Never use ordinary host meminfo as a container fallback. swap_in_pages/out_pages are host cumulative page counts only. oom_kill_count is cumulative process-kill count scoped to system or visible cgroup, not an active severity.
- interfaces: name, mac, link_state, mtu (bytes), speed_mbit_s, addresses (list), rx_bytes/tx_bytes, rx_packets/tx_packets, rx_errors/tx_errors, rx_drops/tx_drops (cumulative). No loopback. block_io: name, major, minor, read_ops/write_ops, read_bytes/write_bytes, read_ms/write_ms, io_ms/weighted_io_ms (cumulative), in_flight (instantaneous); no host block counters from containers. Logical and physical layers can overlap; do not sum indiscriminately.
- filesystems: mountpoint, fstype, source (omitted/null for known network types), read_only, status, total_bytes/used_bytes/available_bytes, inodes_total/inodes_used/inodes_available. Percentage uses used/(used+available), accounting for reserved blocks; thresholds are local. Virtual and network filesystems excluded by default.
- failed_unit_names: sorted unique systemd unit names, including timers; null if query failed, empty array if no failed units. Each named failed unit gets an individual violation with target; central evaluation must deduplicate against configured service failures.
- services: name, expected, active, sub, load, unit_file_state, result, pid, restarts, active_enter_monotonic_usec, status. Timestamp is monotonic, not UTC; derive elapsed only against a compatible monotonic clock. Service list explicitly configured. Unknown transient states are not confirmed healthy.
- arrays: name, level, array_state, sync_action, degraded (missing members), raid_disks. Linux md only, no hardware-controller or ZFS health claim.
- disks: device, status, passed, temperature_c, power_on_hours, reallocated/pending/uncorrectable (ATA raw attributes where available), nvme_critical_warning, media_errors. Explicitly configured devices only, no self-tests. Unknown/skipped not healthy. Vendor-dependent attribute semantics.
- Inventory: CPU count reflects current process affinity, not an effective quota; CPU capacity from CPU collector. Hardware model and CPU model only on non-containers, where visible.


### Proxmox monitoring

Both services use `scope`, `cluster_id`, `cluster_name`, `collection_status`, `error_code` (TEXT), `quorate` (boolean or null), `interval_seconds` → `interval_s` (integer), `component_status` (JSON object encoded as TEXT), `violations` (JSON array encoded as TEXT). Observer identity stays in the common device_id; it is not the monitored cluster or guest identity.

| Service | Additional SQL columns |
| --- | --- |
| monitoring-proxmox | nodes, guests, ha, tasks (TEXT JSON arrays); ceph (TEXT JSON object); tasks_truncated (boolean) |
| monitoring-proxmox-storage | storages, backup_jobs, replication (TEXT JSON arrays) |

- Nodes and guests: PVE resource field names retained (cpu fractional utilization 0–1, maxcpu logical CPUs, mem/maxmem/memhost and disk/maxdisk in bytes, cumulative diskread/diskwrite/netin/netout bytes, uptime seconds). PVE guest disk values are not guest-filesystem measurements. VMID is cluster-scoped; optional PVE uid is not the server-tools UUID. Guest placement is snapshot data, not proof of a migration task.
- HA uses request_state, state, crm_state, sid and node. Removed-node LRM records are excluded using authoritative membership. No assumed desired state for unmanaged guests.
- Tasks: upid, task_node (executing node, not necessarily source/target), task_type, guest_id (string or null), start_epoch_s/end_epoch_s (Unix seconds), outcome (running/ok/error/unknown). Filter migration, replication, backup and selected lifecycle tasks, latest 100 unique observations in seven days plus running tasks; tasks_truncated signals overflow. No source/target invention, no claim of complete archival coverage. Central dedup by cluster_id and UPID; historical task failure is not a current device fault.
- Ceph: fsid, health, checks (code, severity, muted, count, osd_ids), osds (id, name, status, device_class, reweight, node, commit_latency_ms, apply_latency_ms), osdmap, pgmap, quorum_names. PG byte and rate counters retain Ceph native units (bytes and bytes/sec). No raw manager module configuration. Violations contain metric, target, severity, value and node (nullable), so an observer is not automatically the affected node; dedup by cluster, metric, target, value/check code, node. Unknown/partial component data cannot clear existing incidents. Muted Ceph checks remain in data, not active violations.
- Storage: storage/node/status/shared/plugintype/disk/maxdisk/content, disk and maxdisk bytes; shared capacity must not be summed per node. Backup and replication arrays describe configuration, not guest-level backup success. No job modifications or DDL.

### pv-forecast

`forecast_id`, `generated_at_utc`, `forecast_date`, `provider`, `model_version`, `intervals`, `energy_wh`, `peak_w`, `peak_start_utc`, `complete_day`, `error_code`, `config_parameter`, `config_file`, `config_line`, `expected`, `action`.

### server-tools-launcher

`error_code`, `config_parameter`, `config_file`, `config_line`, `expected`, `action`, `stage`, `recovered_error_code`.

### debian-update

`updated`, `step`, `error`.

### mount-check

`repaired`, `failed`, `legacy_status`, `checked`, `reason`.

### project-zomboid

`available_version`, `installed_version`, `mod_check`, `mod_result`, `reasons`, `update_type`, `error`.

### pi-usb-disk-check

`disk_serial`, `disk_model`, `disk_index`, `disk_count`, `step`, `step_name`, `step_count`, `mode`, `event_type`, `step_status`, `result`, `elapsed_seconds` → `elapsed_s`, `progress_percent` → `progress_pct`, `estimated_total_seconds` → `estimated_total_s`, `eta_seconds` → `eta_s`, `offset_bytes`, `total_bytes`, `rate_bytes_per_second` → `rate_bytes_s`, `phase`, `result_grade`, `smart_health`, `reallocated`, `pending`, `uncorrectable`, `crc_errors`, `final_long_exit_code`, `destructive_test`, `information`, `log_path`, `success_count`, `failed_count`, `legacy_queue`, `previous_marker`, `initial_long_exit_code`, `progress_interval_seconds` → `progress_interval_s`, `disconnect_grace_seconds` → `disconnect_grace_s`, `chunk_mib`, `smart_restart_count`, `max_smart_restarts`.

### pihole-dns2mqtt

`timestamp` → `query_timestamp`, `request_id`, `client`, `client_id`, `client_ip`, `client_mac`, `domain`, `query_type`, `target`.


Heartbeat hat damit in V3 20 Spalten einschließlich `time` (V2: 19). `interval_s` ist das nominelle, gleichmäßige Intervall aus dem effektiven Scheduler-Zeitplan (zentraler Default oder aktiver lokaler Override). Bei unregelmäßigen Zeitplänen, eingeschränkten Kalendertagen oder manuellem Aufruf ohne Scheduler-Metadaten ist es null. Es beschreibt geplante Slots, nicht tatsächlich beobachtete Abstände inklusive Random-Delay, Ausfällen oder Sommerzeitwechsel. Pi-hole `query_timestamp` ist der fachliche DNS-Zeitstempel (ISO-8601), nicht `time`. PV-Intervalle (`intervals`, Array von Intervallobjekten), Mount-Check (`repaired`, `failed`, Listen von Mountpfaden) und Project-Zomboid (`reasons`, fachliche Gründe) werden bei komplexem Inhalt in V3 zentral als JSON-Strings mit SQL-Zieltyp TEXT übertragen. Das fachliche Objekt/Array in details bleibt erhalten. Das frühere PV-Experiment verwendete diese Kodierung schon in V2. Bereits skalare Werte bleiben unverändert.

## Rollout / Migration

Version 1 (`db_schema_version: 1`) ist das ursprüngliche Format, Version 2 (`db_version: 2`) die bisherige standardisierte Projektion mit nativen Arrays/Objekten (PV-Experiment ausgenommen), Version 3 (`db_version: 3`) der neue flache Senderstandard mit Geräteidentität. Während der Migration sind die tatsächlich unterstützten Versionen explizit zu unterscheiden. Neue Schnittstellen dürfen erst nach Implementierung der V3-Projektion und Prüfung der Empfänger als V3 veröffentlicht werden.

- Keine SQL-DDL durch server-tools. Bestehende Version-1-Tabellen werden nicht automatisch umbenannt, gelöscht oder überschrieben. Vor Übernahme nach testing/main Empfänger und bestehende Tabellen kontrolliert migrieren (Backup, Typen und TimescaleDB-Zeitspalte prüfen).
- Während gestaffeltem Rollout unterscheiden: Version 1 `db_schema_version: 1`, Version 2 `db_version: 2`, Version 3 `db_version: 3`. Insbesondere neue `device_id` als TEXT und bisherige native JSONB-/Array-Spalten vor Migration prüfen; V3-komplexe Felder sind TEXT. Keine bestehenden Spalten blind konvertieren. V1 auf V2 abbilden, einschließlich altem Ereigniszeitpunkt; zuvor gespeicherte Empfangszeiten sind nicht notwendigerweise Ereigniszeiten. Historische Daten nicht blind umschreiben. Keine Doppelspalten durch unkontrolliertes automatisches ALTER.
- Persistente V1-Queue-Events werden beim erneuten Publish aus ihrem unveränderten ursprünglichen Envelope auf Version 2 projiziert; keine aktuellen Metadaten nachtragen. Bereits vorbereitete V2-Events bleiben unverändert. Pi-hole-Langzeitprozess nach Rollout kontrolliert neu starten; bereits laufende Prozesse können den alten Code weiterverwenden.
- Offline-Contract-Tests: `bash tests/mqtt-contract.sh`, `sudo bash tests/device-id.sh` (temporäre Verzeichnisse). Live: tatsächlichen Branch als root und server-tools vergleichen, auch ohne aktives branch-Override; SQL-Zeiten, Spaltennamen und JSONB prüfen.


## V3 – Implementierungsstand und offene Migration

Die gemeinsame Senderprojektion ist implementiert. Die folgenden Live-/Integrationsprüfungen bleiben offen; keine automatische Änderung der Datenbank.

- [x] Gemeinsame DB-Projektion in `lib/mqtt.sh` versionsbewusst erweitert, komplexe freigegebene Felder zentral serialisiert; PV-Experiment durch die allgemeine V3-Lösung ersetzt. Geräte-UUID ergänzt.
- [ ] Bestehende Jobs, Services, Projekte, Tools und direkte Publisher (einschließlich Pi-hole, Mount-Check, Project Zomboid, Disk-Check und PV-Forecast) auf alle komplexen DB-Felder prüfen; einzeln migrieren und dokumentieren. Auch rein skalare Sender und Framework-Ereignisse auf Versionierung und Kompatibilität prüfen.
- [ ] Empfänger (Node-RED), automatische SQL-Tabellen-/Spaltenerstellung, Typzuordnung und bestehende Tabellen kontrolliert auf V3 vorbereiten; alte V1/V2-Daten und experimentelle PV-Daten berücksichtigen. Keine unkontrollierte Typänderung, kein Datenverlust.
- [x] Codepfad für persistente Queues versionsbewusst: V1 → V2, V2 unverändert, V3 validiert; event_id und Ereigniszeit bleiben unverändert, keine nachträgliche Geräte-ID für historische Events. Live-Queue-Abnahme offen.
- [ ] Ergänzte Offline-Contract-Tests und komponentenspezifische Dokumentation prüfen; Live-Tests (JSON-String bleibt nach JSON2Object erhalten, keine zusätzlichen Spalten, verlustfreie Rückumwandlung, vollständige Ereignisübertragung) ausführen.
- [ ] Vor Übernahme einer V3-Implementierung nach testing Empfängerkompatibilität, Versionsübergang und Datenmigration prüfen. Freigabe und Übernahme erfolgen ausschließlich durch den Repository-Eigentümer.
