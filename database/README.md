# Central evaluation (development preview)

This optional PostgreSQL 14+ receiver-side layer is separate from the sender.
It also accepts TimescaleDB hypertables as input. It creates only the
`server_tools_eval` schema, functions and ordinary views. No table creation,
ALTER, DROP, UPDATE, DELETE, trigger or retention changes are made to source
tables; existing dashboards and receiver SQL functions stay untouched.

## Installation

First ensure receiver data follows [V3](../docs/database-contract.md).
Use an operator-selected database and source schema, and explicitly select
the physical table naming convention. Do not run this automatically on a sender.

```bash
psql -X -v ON_ERROR_STOP=1 -d telemetry_db \
  -v source_schema=telemetry -v source_naming=hyphen \
  -f database/install.sql
```

Use `source_naming=underscore` for the documented snake_case convention.
The schema and database above are examples. The source schema must already
exist, with `time timestamptz` in each selected source table. No historical
UUID or timestamp is invented. Optional/new tables may be absent initially.
After the receiver creates new tables, explicitly refresh the source view:

```sql
SELECT server_tools_eval.refresh_sources('telemetry', 'hyphen');
```

Only listed service tables are read. Dynamic identifiers are quoted; all
functions run with invoker privileges. The operator owns the new objects
and controls grants, e.g. grant USAGE on the evaluation schema and SELECT on
the desired views to the existing reporting role. Do not give senders DDL rights.

## Views

- `v_latest_config`, `v_expected_jobs`: structurally valid latest V3 snapshot
  by device UUID and event time; malformed/partial reports do not replace
  valid data, explicitly empty service lists do. Missing configuration is
  unknown, not an empty set. Duplicate job/service identifiers are rejected.
- `v_device_reachability`: last valid heartbeat, online/offline/unknown,
  neutral offline status and 30-day long-term indicator. Initial regular
  deadline = last heartbeat + 2.2 * nominal interval + max start delay +
  expected duration (if known). Disabled heartbeat/unknown interval has
  unknown reachability. Future events are excluded. This is not exact cron-slot
  evaluation. For pre-snapshot devices use reported nominal interval.
- `v_job_runs`, `v_job_overview`: one reported state per run_id and job,
  terminal reports take precedence over running reports; effective enabled,
  last fachliche result, latest run, and optional soft-limit deadline.
  Running means reported, not proven still executing. Offline does not
  produce independent missing-job alarms. Exact missing-slot analysis remains
  an extension.
- `v_monitored_services`: expected active/inactive, last observed state
  (separate from current usable state), stale/unknown/unreachable, critical
  if expected active and device offline. Removal from valid full configuration
  removes the current expectation, not raw history.
- `v_fault_history`: simple observed local fault intervals. One row per
  continuous fault, closed at the first valid normal measurement of that
  specific metric and object. Unknown/missing observations do not clear it;
  recurrence starts a new row; peak severity is retained. Only mapped standard
  CPU, memory, filesystem, system, service, RAID and SMART observations in
  this initial implementation. The event_id deduplication and deterministic
  time/event_id tie break are not proof of ordering of contradictory same-second
  reports. Historical device or service deactivation is not fabricated as a
  normal measurement.
- `v_current_faults`, `v_current_device_faults`: active standard observations,
  critical unreachable expected-active services, and soft-limit warnings for
  the latest reported run on an online device. Duplicate systemd failed-unit
  findings are suppressed in the current overview when the service is explicitly
  monitored; observed and inferred unreachability are merged under the same key.
- `v_fault_frequency`: number of observed intervals first reaching error or
  critical in the rolling 24-hour/7-day window; not repeated message counts.

## Scope and remaining work

This is a deliberately bounded first SQL implementation, not a finished
dashboard or an incident engine for every producer. Inferred service
unreachability and soft-limit warnings are current views only, not yet
historical episodes. Job failure/missing-slot history, precise irregular
cron/DST/catch-up evaluation, PVE target-to-device identity mapping and dashboard integration,
historical service deactivation and frequency-derived alerts remain to be
implemented. Existing raw messages are always retained. Snapshot shape
validation does not authenticate the sender or recompute the snapshot hash.
Ordinary history views scan input history; measure query cost and indexes
with real data before using fast dashboard refreshes. Do not silently limit
the history or manufacture recovery to improve performance.

Run `psql -X -v ON_ERROR_STOP=1 -d disposable_test_db -f tests/database-evaluation.sql`
only in a disposable database. CI uses synthetic input tables in PostgreSQL 16;
TimescaleDB and operator-side receiver integration require separate live tests.

## Central counter analysis (2026-12-11)

`v_cpu_counter_intervals` derives host utilization from the eight CPU tick deltas (excluding idle, iowait and steal from busy time), or cgroup utilization from usage_usec divided by elapsed time and effective CPU capacity. A boot/scope/capacity/cadence change, invalid intermediate sample, contradictory same-second reports or counter reset breaks continuity. A gap over 1.5 times the nominal interval is rejected (conservative initial implementation choice). `v_cpu_rolling` gives 60/300/900-second windows ending at each observed sample, requiring full time coverage and nominal cadence no longer than the window. Boundary overlaps proportionally allocate the interval mean; no exact intra-interval information is claimed. Thresholds for utilization are >=95% warning (1 min), >=90/97% warning/error (5 min), >=80/85/90% warning/error/critical (15 min). Fixed initial central defaults; policy configuration remains to be exposed. A missing window retains the last valid assessment for that horizon. `v_cpu_rolling_fault_points` merges horizons to a single sustained-utilization metric, separate from local short-sample CPU faults, so rolling analysis cannot lower a local severity. The shared fault history includes sustained-utilization episodes. Current device severity is the maximum across faults; simultaneous acute and sustained CPU conditions are separately visible. No new fault is created merely because readings stop.

`v_oom_events` and `v_oom_frequency` show positive counter increments as historical error evidence with observation intervals, counts of observed increments and numbers of kills. Baselines, resets, boot/scope changes and invalid samples do not generate fake events. Long valid-to-valid gaps are flagged when cadence is known. Counters do not reveal exact kill times; counts are attributed to detection time. OOM is not added to current fault views. These views use no new persistence. Query performance and policy tuning need operator-side acceptance.

## Proxmox consolidation (2026-12-11)

`v_pve_samples` deduplicates individual raw observations, preserving observer UUID, cluster ID, event time and per-component validity. `v_pve_fault_reports`, `v_pve_fault_points`, `v_pve_fault_history`, `v_pve_current_faults` and `v_pve_fault_frequency` consolidate quorum, node reachability, HA, Ceph health and storage availability. Independent observers contribute to the same target key; every newer valid observation wins. No majority, leader or time suppression. Equal-time disagreement uses the highest severity for that timestamp, flags contradiction and retains observer reports for inspection. This is a conservative implementation tie choice, not an actual sequence. Valid positive evidence is accepted in a partial overall sample; normal evidence requires valid relevant components and explicit object-level confirmation. No disappearance-based recovery. HA changes of hosting node do not split the same HA fault; storage is node-scoped; Ceph check code and node attribution are distinct as documented by the sender contract. Missing or changed Ceph host attribution may leave multiple keys; reconciliation needs live acceptance. Fault history includes onset, recovery and last fault observer IDs. Current PVE target faults intentionally remain in their own views, never attributed to the observer's device UUID. A later explicit mapping is needed for combined dashboard device cards.

`v_pve_object_observations` and `v_pve_latest_objects` expose node, guest, storage, HA and OSD rows by stable cluster-scoped keys. The latter is latest reported inventory, not authoritative deletion detection. Shared capacity must not be summed across nodes. `v_pve_guest_placement_changes` shows observed changes in node for matching type and optional uid; contradictory same-time placement is excluded from change history. VMID reuse without UID cannot reliably be distinguished. `v_pve_tasks` deduplicates task reports by cluster and UPID using latest valid event-time outcome; repeated task failures are not active incidents. Task node is not necessarily migration source or destination. Partial task snapshots are accepted for positive task records, not archival completeness. No per-guest backup-age or replication runtime inference. All inputs are existing V3 fields, no sender or raw database changes. Performance, real multi-observer data, target mapping, and combined dashboard acceptance remain open.
