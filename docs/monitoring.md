# Monitoring – local operation

Heartbeat stays a lightweight liveness signal. Independent monitoring jobs use the existing scheduler, local group opt-in and per-job enabled/schedule/timeout overrides, and the transport-neutral output API. The monitoring group defaults to disabled. No local measurement history. Collect read-only kernel counters first, batch related values, bound potentially slow calls, avoid unnecessary processes and never wake sleeping disks merely for SMART where supported. No automatic SMART self-tests. Hardware-specific dependencies remain optional.

## Monitoring profiles (decision 2026-12-18)

Select one explicit profile in `/etc/server-tools/scheduler/scheduler-groups.conf`:

| Setting | Default checks |
| --- | --- |
| `monitoring=disabled` | All jobs in the monitoring group disabled |
| `monitoring=enabled` | Standard Linux monitoring, including SMART, md RAID and failed systemd units |
| `monitoring=lxc` | Standard monitoring without SMART, md RAID or blanket failed-unit collection |
| `monitoring=proxmox` | Standard monitoring plus both Proxmox jobs |

Profiles are resolved centrally in `scheduler/configuration.py` before planning, launch validation and snapshots. No automatic detection or profile migration occurs. `enabled` always means standard Linux monitoring. The independent `proxmox` group has been removed. Operators previously using `proxmox=enabled` must explicitly set `monitoring=proxmox`; the normal config reconciliation marks the removed key DEPRECATED without converting it.

LXC retains CPU, memory, filesystem, network I/O, inventory, explicitly selected services, uptime and reboot-required checks. Existing collector scope detection still omits unsupported host counters and host time synchronization inside containers. Profiles do not grant host privileges or restart services.

Explicit assignments in `/etc/server-tools/scheduler/jobs.local.conf` override profile defaults, for example:

```ini
monitoring-smart.enabled=true
monitoring-system.failed_units=true
monitoring-services.enabled=false
```

A disabled group always blocks its jobs, including locally enabled ones. Hardware collectors still require supported scope/interfaces even when explicitly enabled. To monitor only selected services in a standard profile, use `monitoring-system.failed_units=false` and configure `services` below. This suppresses both global systemd-state and failed-unit queries; their output fields become null, never a fabricated healthy zero. Uptime and reboot-required remain collected.

The job runner passes the validated setting to the collector as `SERVER_TOOLS_FAILED_UNITS`, including across user switches and timeouts. Direct manual collector/legacy runner calls default to failed-unit collection; set `SERVER_TOOLS_FAILED_UNITS=false` explicitly for a manual LXC test. Scheduler profile selection only affects scheduler-managed runs.

Config snapshots include `details.monitoring_profile`, effective job enablement and the system job's `failed_units_enabled` inside `jobs` (also in the existing serialized `db.jobs`). The profile itself stays in details; no new top-level database projection field is introduced. Snapshots enumerate allowed fields explicitly and do not automatically copy every configuration value.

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
| monitoring-proxmox (proxmox profile) | 60 |
| monitoring-proxmox-storage (proxmox profile) | 300 |

Hardware checks are conditional on supported interfaces and permissions. Proxmox-specific checks run in separate jobs.

## Local service monitoring

Services: locally configured expected active/inactive state; active/running and active/exited satisfy active, inactive/dead satisfies inactive; unexpected inactive or failed is error, unexpected active warning. Transient states require explicit handling. Monitoring never assumes that inactive means intentionally stopped.

## CPU collector

The collector reads aggregate /proc/stat for non-container systems, or the visible cgroup-v2 root in supported containers. Container measurement is explicitly scoped; do not assume host-wide proc load, iowait or steal values are valid in a container. Verify scope during integration. Unsupported or ambiguous scopes remain unknown. A short in-run sample provides local CPU utilization; cumulative counters are included in the output. No persistent samples. Current configured instantaneous CPU, normalized 5-minute load, iowait and steal thresholds remain in use where applicable. Effective thresholds in details only. Local warning/error severity does not imply a failed collector process.

## Standard collectors

The eight additional standard jobs use `lib/monitoring-collect.py` and the shared output runner. Enable the monitoring group locally; per-job overrides remain available. For controlled testing disable the group before sync, then enable after offline checks.

The dispatcher reconciles `/etc/server-tools/jobs/monitoring.conf` (root:server-tools 0640). Example active overrides (JSON as a literal single-quoted string):

```ini
services='{"cron.service":"active"}'
smart_devices='[]'
filesystem_types='["ext4","xfs","btrfs","zfs"]'
```

By default no services or SMART devices are selected; filesystems include common local types and overlay, not network mounts. Explicitly configure canonical systemd unit names; aliases may not match the returned Id. SMART requires smartmontools installed by the operator and a non-container device with explicitly selected block-device paths. The root SMART job does not auto-scan, start self-tests, install packages or modify disks. Standby skip relies on supported smartctl/device interfaces; verify actual no-wakeup behavior before enabling on sleeping disks. Software RAID currently covers Linux md only. ZFS pool and hardware controller health are not covered. Filesystem command timeout 2s per mount; scheduler provides overall timeout. No service restarts or other repair actions.

Offline: python3 -B tests/monitoring-collect.py; python3 -B tests/monitoring-cpu.py; bash tests/mqtt-contract.sh; bash tests/output-contract.sh. Current inventory is deliberately minimal.

## Proxmox monitoring

Two opt-in root jobs in group `monitoring`, selected by `monitoring=proxmox`: monitoring-proxmox each minute (55s timeout), monitoring-proxmox-storage every five minutes (offset 4, 30s timeout). Local scheduler overrides are supported. PVE CLI calls require root; no privileged credential or remote API setup. On non-PVE systems the jobs skip without PVE output; no packages installed. All PVE operations are GET/read-only, no guest movement, backup start, disk or cluster changes. Each API/CLI call is bounded to six seconds. No local measurement history. The size guard rejects oversized observations rather than pretending completeness; pagination and splitting are not supported.

`/etc/server-tools/jobs/monitoring.conf` supports `proxmox_cluster_id` (default empty: cluster name, standalone local node name; set a unique stable common namespace on all observers if names collide or are renamed) and `proxmox_ceph` (auto detects /etc/pve/ceph.conf, enabled or disabled). Separate observer UUID from target identity. Current node membership overrides stale LRM entries. Unmanaged stopped guests are not automatically errors. Ceph health checks use OSD-to-host mapping where available, unknown node otherwise. Ceph details are projected; no manager configuration stored. Historical tasks are repeated snapshots; no guaranteed exhaustive history or exact destination. Missing subqueries are identified in component_status.

Offline tests: `python3 -B tests/monitoring-proxmox.py`, `bash tests/mqtt-contract.sh`; then on a PVE host (before group activation) run `python3 -I -B jobs/monitoring-proxmox/collect.py fast` and `python3 -I -B jobs/monitoring-proxmox/collect.py storage`. Verify local collection and MQTT publishing separately. Synthetic fixtures contain no actual infrastructure data.

