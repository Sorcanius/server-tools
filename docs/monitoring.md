# Monitoring – local operation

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

## Local service monitoring

Services: locally configured expected active/inactive state; active/running and active/exited satisfy active, inactive/dead satisfies inactive; unexpected inactive or failed is error, unexpected active warning. Transient states require explicit handling. Monitoring never assumes that inactive means intentionally stopped.

## CPU collector

The collector reads aggregate /proc/stat for non-container systems, or the visible cgroup-v2 root in supported containers. Container measurement is explicitly scoped; do not assume host-wide proc load, iowait or steal values are valid in a container. Verify scope during integration. Unsupported or ambiguous scopes remain unknown. A short in-run sample provides local CPU utilization; cumulative counters permit central interval analysis. No persistent samples. Current configured instantaneous CPU, normalized 5-minute load, iowait and steal thresholds remain in use where applicable. Effective thresholds in details only. Local warning/error severity does not imply a failed collector process.

## Standard collector rollout

The eight additional standard jobs use `lib/monitoring-collect.py` and the shared output runner. Enable the monitoring group locally; per-job overrides remain available. On an already enabled development device the new scheduled jobs become eligible immediately after sync. For controlled testing disable the group before sync, then enable after offline checks.

The dispatcher reconciles `/etc/server-tools/jobs/monitoring.conf` (root:server-tools 0640). Example active overrides (JSON as a literal single-quoted string):

```ini
services='{"cron.service":"active"}'
smart_devices='[]'
filesystem_types='["ext4","xfs","btrfs","zfs"]'
```

By default no services or SMART devices are selected; filesystems include common local types and overlay, not network mounts. Explicitly configure canonical systemd unit names; aliases may not match the returned Id. SMART requires smartmontools installed by the operator and a non-container device with explicitly selected block-device paths. The root SMART job does not auto-scan, start self-tests, install packages or modify disks. Standby skip relies on supported smartctl/device interfaces; verify actual no-wakeup behavior before enabling on sleeping disks. Software RAID currently covers Linux md only. ZFS pool and hardware controller health remain extensions. Filesystem command timeout 2s per mount; scheduler provides overall timeout. No service restarts or other repair actions.

Offline: python3 -B tests/monitoring-collect.py; python3 -B tests/monitoring-cpu.py; bash tests/mqtt-contract.sh; bash tests/output-contract.sh. Current inventory is deliberately minimal.

## Proxmox monitoring

Two opt-in root jobs in group `proxmox`: monitoring-proxmox each minute (55s timeout), monitoring-proxmox-storage every five minutes (offset 4, 30s timeout). Local scheduler overrides are supported. PVE CLI calls require root; no privileged credential or remote API setup. On non-PVE systems the jobs skip without PVE output; no packages installed. All PVE operations are GET/read-only, no guest movement, backup start, disk or cluster changes. Each API/CLI call is bounded to six seconds. No local measurement history. The size guard rejects oversized observations rather than pretending completeness; large-cluster pagination/splitting is a later extension.

`/etc/server-tools/jobs/monitoring.conf` supports `proxmox_cluster_id` (default empty: cluster name, standalone local node name; set a unique stable common namespace on all observers if names collide or are renamed) and `proxmox_ceph` (auto detects /etc/pve/ceph.conf, enabled or disabled). Separate observer UUID from target identity. Current node membership overrides stale LRM entries. Unmanaged stopped guests are not automatically errors. Ceph health checks use OSD-to-host mapping where available, unknown node otherwise. Ceph details are projected; no manager configuration stored. Historical tasks are repeated snapshots; no guaranteed exhaustive history or exact destination. Missing subqueries are identified in component_status.

Offline tests: `python3 -B tests/monitoring-proxmox.py`, `bash tests/mqtt-contract.sh`; then on a PVE development host (before group activation) run `python3 -I -B jobs/monitoring-proxmox/collect.py fast` and `python3 -I -B jobs/monitoring-proxmox/collect.py storage`. Verify local collection and MQTT publishing separately. Synthetic fixtures contain no actual infrastructure data.

