# Monitoring – architecture and staged implementation

Heartbeat stays a lightweight liveness signal. Independent monitoring jobs use the existing scheduler, local group opt-in and per-job enabled/schedule/timeout overrides, and the transport-neutral output API. The monitoring group defaults to disabled. No local measurement history. Collect read-only kernel counters first, batch related values, bound potentially slow calls, avoid unnecessary processes and never wake sleeping disks merely for SMART where supported. No automatic SMART self-tests. Hardware-specific dependencies remain optional.

## Default cadence (seconds)

| Component | Interval |
| --- | ---: |
| heartbeat (existing base group) | 60 |
| monitoring-cpu | 60 |
| monitoring-memory (RAM, swap, OOM, PSI) | 60 |
| monitoring-services | 60 |
| monitoring-io (network, block I/O, PSI) | 60 |
| monitoring-filesystem | 300 |
| monitoring-system | 300 |
| monitoring-raid | 300 |
| monitoring-smart | 1800 |
| monitoring-inventory | 86400 |
| monitoring-proxmox (separate group) | 60 |
| monitoring-proxmox-storage (separate group) | 300 |

Only register implemented components. Proxmox-specific topology, migration, cluster, storage and Ceph checks belong in a separate PVE job. Hardware checks are conditional on supported interfaces and permissions. Target per normal collector: CPU time below 100 ms and elapsed time below 2 s; average combined additional CPU below 0.5% of one core. Targets require measurements, especially on ARM and LXC; not guaranteed. Stagger schedules where feasible.

## Evaluation and presentation

Local current readings use existing effective thresholds; no local history. Send raw counters and absolute capacities where meaningful. Central analysis may raise but never lower a current local severity. Missing/unsupported observations are not zero and do not resolve existing problems. Counter resets and scope changes require a new baseline. Central rolling CPU thresholds and exact load-vs-utilization semantics still require a decision.

Current conditions clear when demonstrably normal again. OOM kills are historical error occurrences, not latched active errors. Count increments centrally, deduplicate observations, do not treat the first baseline as new incidents; distinguish host and container scope, reset/reboot and detection gaps. A counter delta cannot establish exact individual incident times. Historical errors stay in the error log; count new error occurrences in rolling 24-hour and 7-day windows rather than repeated reports of the same active condition. No acknowledgment table. Retention/aggregation/compression deferred.

Services: locally configured expected active/inactive state; active/running and active/exited satisfy active, inactive/dead satisfies inactive; unexpected inactive or failed is error, unexpected active warning. Transient states require explicit handling. Monitoring never assumes that inactive means intentionally stopped.

Dashboard example: section 1 lists only devices with their own currently active problems, highest severity once per device; a guest fault alone never makes its Proxmox node appear here. Display only two small historical error counts (24h/7d) as supplementary information, no historical device rows. Section 2 lists individual current problems, multiple rows per device allowed; show related hosting nodes and guest/host relationships there, without counting consequences as independent root errors. Host failures can explain guest unreachability; guest-derived node severity is detail-only (one level lower, at least warning). Section 3+ contains information, history including resolved incidents, and migration history. Prefer central views/functions to new computed tables unless measured need. No database changes in this implementation stage.

## CPU first stage

The collector reads aggregate /proc/stat for non-container systems, or the visible cgroup-v2 root in supported containers. Container measurement is explicitly scoped; do not assume host-wide proc load, iowait or steal values are valid in a container. Verify scope during integration. Unsupported or ambiguous scopes remain unknown. A short in-run sample provides local CPU utilization; cumulative counters permit central interval analysis. No persistent samples. Current configured instantaneous CPU, normalized 5-minute load, iowait and steal thresholds remain in use where applicable. Effective thresholds in details only. Local warning/error severity does not imply a failed collector process.

## Progress

- [x] Output facade and unchanged heartbeat; offline and live integration verified by operator.
- [x] CPU collector, offline contracts and development MQTT/SQL integration verified by operator; SQL types manually corrected.
- [x] Standard collectors implemented; offline tests and initial development database ingestion confirmed for all nine monitoring services (including CPU).
- [x] PVE first-stage collectors implemented; synthetic tests, live read-only collection and scheduler execution verified; initial receiver tables created and schema checked.
- [ ] Central incident evaluation and historical placement/task correlation.
- [ ] Dashboard integration.
- [ ] Full performance/cross-platform/integration acceptance; complete PVE history and receiver verification.

## Standard collector rollout

The eight additional standard jobs use `lib/monitoring-collect.py` and the shared output runner. Enable the monitoring group locally; per-job overrides remain available. On an already enabled development device the new scheduled jobs become eligible immediately after sync. For controlled testing disable the group before sync, then enable after offline checks.

The dispatcher reconciles `/etc/server-tools/jobs/monitoring.conf` (root:server-tools 0640). Example active overrides (JSON as a literal single-quoted string):

```ini
services='{"cron.service":"active"}'
smart_devices='[]'
filesystem_types='["ext4","xfs","btrfs","zfs"]'
```

By default no services or SMART devices are selected; filesystems include common local types and overlay, not network mounts. Explicitly configure canonical systemd unit names; aliases may not match the returned Id. SMART requires smartmontools installed by the operator and a non-container device with explicitly selected block-device paths. The root SMART job does not auto-scan, start self-tests, install packages or modify disks. Standby skip relies on supported smartctl/device interfaces; verify actual no-wakeup behavior before enabling on sleeping disks. Software RAID currently covers Linux md only. ZFS pool and hardware controller health remain extensions. Filesystem command timeout 2s per mount; scheduler provides overall timeout. No service restarts or other repair actions.

Offline: python3 -B tests/monitoring-collect.py; python3 -B tests/monitoring-cpu.py; bash tests/mqtt-contract.sh; bash tests/output-contract.sh. Initial SQL tables are validated and manually adjusted against the contract; automatic type inference improvement, retention and compression deferred. Complete performance measurements and cross-platform validation after feature integration. PVE monitoring and central error/OOM history analysis are separate next stages. Current inventory is deliberately minimal.

### Development findings

Standard offline tests passed on a development LXC. Where visible cgroup limits are max, use separately mounted fuse.lxcfs meminfo as an explicitly labeled capacity fallback; retain the cgroup working-set calculation. This is reported virtualized capacity rather than proof of a hard limit. System observations include failed unit names and per-unit violations. Retest both changes before live acceptance; deduplicate configured service failures centrally. No automatic service repair.

## Proxmox first stage

Two opt-in root jobs in group `proxmox`: monitoring-proxmox each minute (55s timeout), monitoring-proxmox-storage every five minutes (offset 4, 30s timeout). Local scheduler overrides are supported. PVE CLI calls require root; no privileged credential or remote API setup. On non-PVE systems the jobs skip without PVE output; no packages installed. All PVE operations are GET/read-only, no guest movement, backup start, disk or cluster changes. Each API/CLI call is bounded to six seconds. No local measurement history. The size guard rejects oversized observations rather than pretending completeness; large-cluster pagination/splitting is a later extension.

`/etc/server-tools/jobs/monitoring.conf` supports `proxmox_cluster_id` (default empty: cluster name, standalone local node name; set a unique stable common namespace on all observers if names collide or are renamed) and `proxmox_ceph` (auto detects /etc/pve/ceph.conf, enabled or disabled). Separate observer UUID from target identity. Prefer one observer per cluster initially; dedup and redundancy are central responsibilities. Current node membership overrides stale LRM entries. Unmanaged stopped guests are not automatically errors. Ceph health checks use OSD-to-host mapping where available, unknown node otherwise. Ceph details are projected; no manager configuration stored. Historical tasks are repeated snapshots with UPID dedup centrally, no guaranteed exhaustive history or exact destination in this version. Backup config and task status alone cannot prove per-guest backup success; backup age, replication runtime, threshold evaluation for shared storage and actual migration source/target correlation remain integration/central-analysis work. Missing subqueries are identified in component_status; partial data cannot clear incidents. No new automatic DDL. See database-contract.md.

Offline tests: `python3 -B tests/monitoring-proxmox.py`, `bash tests/mqtt-contract.sh`; then on a PVE development host (before group activation) run `python3 -I -B jobs/monitoring-proxmox/collect.py fast` and `python3 -I -B jobs/monitoring-proxmox/collect.py storage`. Test MQTT/SQL, actual migration when available and performance separately. Synthetic fixtures contain no actual infrastructure data.

### Development acceptance – 2026-12-08

Implementation baseline c4ebcf71f2a779c0c22c39dc4c59fc9f4f6dda; [CI run 48175758494](https://github.com/Sorcanius/server-tools/actions/runs/48175758494) passed (standard, CPU, PVE, output and MQTT contracts). Operator-side six PVE offline tests and MQTT contract suite passed, both live collectors returned collection_status=ok. Live Ceph health violations were attributed to the respective OSD hosts, not the observer. Scheduler opt-in and successful execution confirmed. Initial SQL tables exist; manually verified corrected PVE schema including nullable error_code and boolean quorate/tasks_truncated. Continuous inserts after type correction, payload completeness and actual migration still unverified. Successful scheduler exit alone does not prove delivery (best-effort output). No live infrastructure details or raw logs in this repository.

Next development sequence: verify receiver records/types and null fields (including RAID), implement central current-incident deduplication and recovery, OOM counter deltas, rolling CPU policy after clarifying utilization vs load, PVE placement history and UPID deduplication, then dashboard integration and performance tests. Distinguish observed target from observer UUID, unknown/partial from recovery, historical events from current errors. Preserve the approved dashboard separation of current own-device severity, detailed incidents and related hosts, and historical counts/history (24h/7d). Do not duplicate guest failures on host overview. Per-guest backup results, runtime replication status and task coverage are not yet complete; actual migration source/destination requires further evidence. PVE CLI runs take multiple seconds; do not treat successful functionality as fulfillment of performance targets. Automatic SQL type inference, retention/compression and wider rollout remain deferred. No release to testing/main without operator approval.

## Agreed receiver-facing requirements (2026-12-10; design only)

The collectors continue to report independent observations, not local incident identities or histories. Central receivers correlate by stable target (device or cluster identity), component, affected object and fault type; severity, host name, address and free-text message are not identity fields. Independent fault types are separate unless a correlation is explicitly established. Observer identity and target identity remain distinct. Retain the last valid fault severity when samples are missing or invalid; do not lower or otherwise change it solely because time passes. Valid normal observations clear the acute condition. Missing/invalid samples cannot count as recovery; duplicate events cannot advance either fault or recovery counts. Missing communication is a distinct condition evaluated by the receiver using effective job expectations. No new time-based "unverifiable" state for existing incidents.

Receivers may distinguish current severity, maximum severity, original onset, most recent fault observation, time of severity transition and transition count. Historical correlation, tolerated recovery gaps, rolling incident counts, notification delays and routing are receiver policy, not collector responsibilities. No extra local persistent incident state. In a receiver that uses rolling fault frequency, count a qualifying incident once, not every report or severity change; keep frequency-derived warnings out of the source incident count. Own-device faults must remain separate from guest/host relationships and derived consequences. An offline device can explain missing job results without suppressing independently observed faults. Inability to reach a service is a real observation, not evidence that planned maintenance has resolved a fault; local expected service state and explicit job opt-out remain available to independent operators.

Every enabled scheduled job must report a result and expose an execution lifecycle, including no-change/unsupported/skip/failure paths. The current collector implementation is not yet compliant with that future requirement in all paths. See [scheduler design](../scheduler/README.md#beschlossen--job-telemetrie-und-ausführungskorrelation-2026-12-10). Central incident evaluation and notification implementation, new fields, receiver integration and tests remain open. No new automatic intervention, SQL changes or releases in this documentation step.
