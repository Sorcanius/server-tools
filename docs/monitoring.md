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
- [ ] CPU collector and contract, offline tests and development opt-in integration.
- [ ] Remaining collectors, performance, PVE and central evaluation/dashboard.
