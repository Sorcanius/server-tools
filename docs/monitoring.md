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

LXC retains CPU, memory, filesystem, network and cgroup-scoped block I/O, inventory, explicitly selected services and paths, uptime and reboot-required checks. Existing collector scope detection still omits unsupported host counters and host time synchronization inside containers. Profiles do not grant host privileges or restart services.

Explicit assignments in `/etc/server-tools/scheduler/jobs.local.conf` override profile defaults, for example:

```ini
monitoring-smart.enabled=true
monitoring-system.failed_units=true
monitoring-services.enabled=false
```

A disabled group always blocks its jobs, including locally enabled ones. Hardware collectors still require supported scope/interfaces even when explicitly enabled. Since the 2026-12-26 decision, periodic SMART, path and selected-service jobs are automatically disabled when their respective validated target configuration is empty. Explicit enabled overrides do not bypass this prerequisite. Invalid configuration is not treated as empty; an otherwise enabled job retains its diagnostic execution. Filesystem capacity monitoring is independent of additional fstab mounts; RAID and Proxmox retain their existing profile rules. To monitor only selected services in a standard profile, use `monitoring-system.failed_units=false` and configure `services` below. This suppresses both global systemd-state and failed-unit queries; their output fields become null, never a fabricated healthy zero. Uptime and reboot-required remain collected.

The job runner passes the validated setting to the collector as `SERVER_TOOLS_FAILED_UNITS`, including across user switches and timeouts. Direct manual collector/legacy runner calls default to failed-unit collection; set `SERVER_TOOLS_FAILED_UNITS=false` explicitly for a manual LXC test. The validated monitoring profile is also passed as `SERVER_TOOLS_MONITORING_PROFILE` to scheduled collectors and guided manual checks; direct collector calls may set it explicitly (see the block I/O contract below).

Config snapshots include `details.monitoring_profile`, effective job enablement and `activation_reason`, and the system job's `failed_units_enabled` inside `jobs` (also in the existing serialized `db.jobs`). The profile itself stays in details; no new top-level database projection field is introduced. Snapshots enumerate allowed fields explicitly and do not automatically copy every configuration value.

## Effective numeric thresholds (decision 2026-12-21)

The periodic `config-snapshot` includes `effective_thresholds` in each of the `monitoring-cpu`, `monitoring-memory` and `monitoring-filesystem` job rows, including disabled jobs. These are the validated central defaults with active local overrides applied, grouped by metric and severity (`warning`, `error`, `critical`; `null` disables that level). They are also available through the existing `db.jobs` JSON. Thresholds are read only when a snapshot is due; since the decision of 2026-12-31 (time unknown), invalid threshold configuration is reported as null for the affected jobs with a configuration error while the remaining snapshot is still published. No invented values are used. Existing fields and the CPU collector's `details.effective_thresholds` remain unchanged.

Numeric threshold violations in CPU, memory and filesystem monitoring additionally contain `threshold`, the effective limit of the highest reached severity. The existing `metric`, `severity`, `value` and optional `target` fields remain unchanged. No additional evaluation, time tolerance or severity levels are introduced; non-numeric violations retain their existing contract.

## Default cadence (seconds)

| Component | Interval |
| --- | ---: |
| heartbeat (existing base group) | 60 |
| monitoring-cpu | 60 |
| monitoring-memory (RAM, swap, OOM, PSI) | 60 |
| monitoring-services | 60 |
| monitoring-io (network, block I/O, PSI) | 60 |
| monitoring-filesystem | 300 |
| monitoring-paths | 300 |
| monitoring-system | 300 |
| monitoring-raid | 300 |
| monitoring-smart | 1800 |
| monitoring-inventory | 3600 |
| monitoring-proxmox (proxmox profile) | 60 |
| monitoring-proxmox-storage (proxmox profile) | 300 |

Hardware checks are conditional on supported interfaces and permissions. Proxmox-specific checks run in separate jobs.

## RAM measurement (decision 2026-12-24)

For `scope=cgroup-v2-visible-root`, `ram_used_bytes` estimates cache-adjusted
resident RAM as `max(0, memory.current - (file - shmem))`, using the
`file` and `shmem` counters in the same `memory.stat` snapshot.
The method is identified by `memory_method=cgroup-file-minus-shmem-estimate`.
Regular file cache is excluded, while shared memory (including tmpfs and
memfd-backed application memory) remains included. This is not a guarantee
that all excluded cache can be reclaimed immediately or without I/O.
`ram_available_bytes` is the nonnegative difference between the known
RAM capacity and this estimate, not a measure of guaranteed free RAM.
If either cache counter is missing or they are inconsistent, the collector
uses the explicitly labelled previous `cgroup-inactive-file-estimate`
when a valid inactive-file counter exists; otherwise RAM usage and available
RAM are null, with `memory_method=cgroup-memory-unknown` and a partial
observation. RAM/swap threshold configuration and capacity discovery
(cgroup limits, trusted LXCFS fallback) are unchanged.
For `scope=system`, `MemTotal - MemAvailable` remains unchanged.

Existing scalar database fields retain their names and types:
`ram_current_bytes` is gross cgroup RAM and `ram_cache_bytes` is the full
`file` counter, including shared memory. The existing `swap_in_pages`
and `swap_out_pages` fields now also carry cumulative cgroup counters
(`pswpin` and `pswpout`) when present. They are page counts, not rates;
receivers must handle counter resets and scope changes when deriving rates.
Absent counters are null rather than zero. No new database projection
columns are introduced by this change (`db_version: 3`).

Additional cgroup diagnostics in `details` only:
`ram_shmem_bytes`, `ram_file_cache_bytes`, `ram_working_set_bytes`
(`max(0, memory.current - inactive_file)`), `ram_inactive_file_bytes`,
`ram_active_file_bytes`, `ram_swap_cached_bytes` and `memory_events`
(cumulative counters from the visible root, including descendants).
Missing measurements remain null; an invisible ancestor's limits and
events cannot be inferred. No additional kernel-file reads are required.

## Local service monitoring

Services: locally configured expected active/inactive state; active/running and active/exited satisfy active, inactive/dead satisfies inactive; unexpected inactive or failed is error, unexpected active warning. Transient states require explicit handling. Monitoring never assumes that inactive means intentionally stopped.

## Expected path monitoring (decision 2026-12-19)

`monitoring-paths` is part of all enabled monitoring profiles and runs every five minutes by default. It runs as `server-tools`, separately from `mount-check` and filesystem capacity monitoring. Add a single active assignment to `/etc/server-tools/jobs/monitoring.conf`:

```ini
paths='["/mnt/example","/opt/example/status.txt"]'
```

All entries in the list default to `warning`. Alternatively, select the severity per path:

```ini
paths='{"/mnt/example":"warning","/mnt/backup":"error","/mnt/data":"critical"}'
```

- **warning**: an expected path is unavailable, but operation can continue.
- **error**: an expected function is impaired or unavailable; timely intervention is required.
- **critical**: essential functionality or data is at immediate risk; prompt intervention is required.

The default `{}` selects no paths. Since the decision of 2026-12-26, the scheduler does not launch a periodic job with no configured paths; this replaces the previous periodic healthy empty observation. A direct collector call or a removal racing with a scheduled launch still returns the existing empty observation (`collection_status=ok`, `category=info`, empty paths and violations). Up to 32 explicit absolute paths (maximum 1024 UTF-8 bytes each, no control characters) are supported. Identical target entries (including repeated list entries) are collapsed to one check; identical service declarations, path-user assignments and SMART device paths likewise. Conflicting declarations remain configuration errors (decision 2026-12-31, time unknown). Invalid settings are configuration errors. To disable the job independently, set `monitoring-paths.enabled=false` in `/etc/server-tools/scheduler/jobs.local.conf`.

The read-only metadata lookup follows symlinks. Existing directories and files are accepted; it does not verify object type, mount identity, source, contents or read/write access. A directory may still exist after the loss of its underlying mount, including bind mounts passed to an LXC; use a path inside the expected data, if available, to detect that distinction. No directories or files are created; no mounts or services are repaired. Each lookup has a two-second subprocess timeout; the scheduler default timeout is 90 seconds for the complete job. As with other filesystem checks, an uninterruptible kernel operation can outlast a process timeout.

### Optional path-specific identity (decision 2026-12-22)

The job itself remains unprivileged. If an application account can traverse a
restricted directory but the job account cannot, add an optional local map
`path_users` (default `{}`) alongside the existing `paths` declaration:

```ini
paths='{"/srv/example/.marker":"error","/mnt/other":"warning"}'
path_users='{"/srv/example/.marker":"appuser"}'
```

Only already configured paths may have an identity override. Values must be
explicit non-root account names (ASCII letters, digits, underscores, dots or
hyphens, beginning with a letter or underscore, at most 64 characters).
Since the decision of 2026-12-27 (time not recorded), numeric user IDs can
also be specified as strings with a leading `#`, followed by a canonical
decimal UID from 1 to 4294967294 (no leading zeros). UID 0, bare numeric IDs
and explicit group IDs are not allowed. The numeric value is passed directly
to `sudo -n -u`; no local user account is created or required by Server-Tools.
For example:

```ini
paths='{"/srv/example/.marker":"error","/mnt/other":"warning"}'
path_users='{"/srv/example/.marker":"appuser","/mnt/other":"#12345"}'
```

All other paths use the usual job identity. The job neither changes ownership
or permissions of a monitored path nor installs software or grants privileges.

The operator must install sudo if necessary and add an exact local rule using
`visudo -f /etc/sudoers.d/server-tools-path-probe`, for example:

```sudoers
server-tools ALL=(appuser) NOPASSWD: NOSETENV: /opt/server-tools/lib/monitoring-path-probe.py --unprivileged /srv/example/.marker
```

For a numeric UID, the corresponding exact sudoers grant is:

```sudoers
server-tools ALL=(#12345) NOPASSWD: NOSETENV: /opt/server-tools/lib/monitoring-path-probe.py --unprivileged /mnt/other
```

If that UID has no local account, sudo version 1.8.30 or later requires
`runas_allow_unknown_id` (disabled by default). Enable it only for the job
account if necessary, with narrowly scoped grants such as the one above;
review any other grants for that account first, especially unrestricted
runas lists:

```sudoers
Defaults:server-tools runas_allow_unknown_id
```

This setting is a local operator decision and is never installed automatically.
A numeric UID does not set a matching GID; for an unknown account, sudo may
retain the invoking account's group identity instead of selecting the target
UID's group. This option is intended for paths accessible with the selected
UID; it does not emulate a full container user/group identity.

Use one exact command per approved path and identity; do not grant unrestricted
sudo, shell/Python access, or wildcard command arguments. Escape sudoers special
characters literally if required. The root-owned helper is executable by the
target account, performs only one metadata lookup, follows symlinks, and
refuses delegated execution as UID 0. No file contents or mount sources are
read. The permission rule and target pathname belong to local administration,
not the versioned checkout. Check the rule (after `visudo -c`) without publishing:

```bash
runuser -u server-tools -- /usr/bin/sudo -n -u appuser -- /opt/server-tools/lib/monitoring-path-probe.py --unprivileged /srv/example/.marker
echo "$?"
# Numeric UID example:
runuser -u server-tools -- /usr/bin/sudo -n -u '#12345' -- /opt/server-tools/lib/monitoring-path-probe.py --unprivileged /mnt/other
echo "$?"
```

Exit 0 means present, 10 means missing, 11 means inaccessible; other errors
from sudo or the helper are inaccessible. A denied or unavailable delegation
is never retried with another identity and produces the existing configured
violation. Delegated probes have the same two-second timeout. The actual
visible path is evaluated anew each run, not a second bind mount or cached
marker; this is not a guarantee of filesystem identity or file contents.
The alternate account remains local, and the observation and configuration
snapshot retain the same existing fields and semantics.

Each observation includes a row per configured path in `details.paths` (also serialized in `db.paths`): `path`, `configured_severity`, `status` and `exists` (true, false or null). Status is `ok`, `missing`, `inaccessible`, `timeout` or `unknown` (probe execution failed unexpectedly). Missing, inaccessible and timed-out paths add a `path_exists` violation with the individually configured severity and the status as value. Unknown probe results are not assumed to be missing; failed or indeterminate lookups lead to a partial collection. Healthy paths are included on every run, even when other paths are unavailable. The highest configured violation determines the observation category; a fully healthy observation is `info`. The configuration snapshot includes the active declarations with path and severity, not file content. Invalid active declarations are reported as null with a per-job configuration error, not as an empty list; all other job rows are still published (decision 2026-12-31, time unknown). See [scheduler snapshots](../scheduler/README.md#vollständige-konfigurationssnapshots).

## CPU collector (decision 2026-12-19)

The collector reads aggregate /proc/stat for non-container systems, or the visible cgroup-v2 root in supported containers. Container measurement is explicitly scoped; do not assume host-wide proc load, iowait or steal values are valid in a container. Verify scope during integration. Unsupported or ambiguous scopes remain unknown. CPU utilization is calculated from cumulative counters between consecutive successful reference captures, without an in-run sleep. The actual elapsed monotonic time is reported as `sample_duration_s`; container usage is the change in CPU microseconds divided by elapsed time and CPU capacity, while system usage, iowait and steal are ratios of tick deltas. The job cadence and cumulative counter output fields are unchanged. Existing CPU, normalized 5-minute load, iowait and steal thresholds apply to valid observations.

The dispatcher provisions `/run/server-tools/monitoring-cpu` (root:server-tools 0770). The collector atomically replaces a single private `reference.json` (0600), not a measurement history. The directory is recreated after reboot; no persistent samples, extra service or timer are needed. A missing, invalid or incompatible reference (boot identity, scope, capacity, decreasing counters or nonpositive duration) yields `collection_status=unknown`, null utilization/interval measurement fields and no violations. A valid current reference is retained for the next run. Failed reads or writes are unknown; a later successful capture may span more than one scheduled interval. Concurrent calls are serialized with a nonblocking directory lock; a busy call reports unknown. Manual calls use the same reference and therefore change the next measurement interval; run as the configured job account. Only endpoint changes in capacity/scope can be detected; changes that revert between captures are not observable. The CPU observation retains effective thresholds in details; the configuration snapshot additionally reports them in the CPU job row. Local warning/error severity does not imply a failed collector process.

## Standard collectors

The additional standard jobs use `lib/monitoring-collect.py` and the shared output runner. Enable the monitoring group locally; per-job overrides remain available. For controlled testing disable the group before sync, then enable after offline checks.

The dispatcher reconciles `/etc/server-tools/jobs/monitoring.conf` (root:server-tools 0640). Example active overrides (JSON as a literal single-quoted string):

```ini
services='{"cron.service":"active"}'
paths='{"/mnt/example":"warning"}'
smart_devices='[]'
filesystem_types='["ext4","xfs","btrfs","zfs"]'
```

By default no services or SMART devices are selected; filesystems include common local types and overlay, not network mounts. Explicitly configure canonical systemd unit names; aliases may not match the returned Id. SMART requires smartmontools installed by the operator and a non-container system with explicitly selected block-device or NVMe controller paths. The root SMART job does not auto-scan, start self-tests, install packages or modify disks. Standby skip relies on supported smartctl/device interfaces; verify actual no-wakeup behavior before enabling on sleeping disks. Software RAID currently covers Linux md only. ZFS pool and hardware controller health are not covered. Filesystem command timeout 2s per mount; scheduler provides overall timeout. No service restarts or other repair actions.

Offline: python3 -B tests/monitoring-collect.py; python3 -B tests/monitoring-cpu.py; bash tests/mqtt-contract.sh; bash tests/output-contract.sh.

## Shared block I/O contract (decision 2026-12-29, time unknown)

The existing `monitoring-io` job uses the validated monitoring profile and
the detected collector scope together. The old container behavior
(`block_io=null` unconditionally) is replaced by cgroup-v2 block accounting.

| Profile | Required scope | Counter source |
| --- | --- | --- |
| `enabled` (VM or bare metal) | `system` | `/proc/diskstats` and `/sys/block` |
| `proxmox` (host) | `system` | Same, with separate RBD guest candidates |
| `lxc` | `cgroup-v2-visible-root` | `/sys/fs/cgroup/io.stat` |
| `disabled` | — | No scheduled monitoring job |

No new job, timer, privilege, local state or configuration read by the
unprivileged collector is required. The scheduler binds the profile to the
validated start proof and IO execution token. Scope is still checked on every
collection; a mismatch does not fall back to host-wide counters.
An unsupported, absent, unreadable or malformed cgroup I/O sample or a
profile/scope mismatch produces `block_io=null` while retaining independently
available network and PSI data. A successfully read empty `io.stat` produces
`[]`, not null. A positive or zero counter is a measured value.

All block rows in `details.block_io` and the existing JSON-serialized
`db.block_io` share this layout (no DB projection version or column change):

| Field | Type | Meaning |
| --- | --- | --- |
| `name` | string | System block name; cgroup uses canonical decimal `major:minor`; optional names are separate metadata |
| `major`, `minor` | integer | Local kernel block-device number |
| `read_bytes`, `write_bytes` | nonnegative integer | Cumulative bytes; diskstats sectors × 512 or cgroup `rbytes`/`wbytes` directly |
| `read_ops`, `write_ops` | nonnegative integer | Cumulative operations; cgroup `rios`/`wios` |
| `read_ms`, `write_ms`, `in_flight`, `io_ms`, `weighted_io_ms` | integer or null | Existing diskstats measurements; null for cgroup, which cannot supply these fields |
| `io_layer` | string | Accounting layer, defined below |
| `counter_generation` | string or null | Local counter-generation hint, defined below |
| `rbd` | optional object | Existing kernel RBD mapping metadata; not synthesized from cgroup device numbers |
| `storage` | object or null | Optional local storage topology and usage markers, described below |

Identity remains on the event: `system.device_id` / `db.device_id` (durable UUID),
`system.hostname` / `db.hostname`, FQDN, and the observation's `boot_id`.
Rows inherit that identity; neither per-device IDs nor hostnames are duplicated
inside the array.

Accounting layers:

- `device_io`: regular system block devices and every visible LXC cgroup
  block device, including a container's RBD-backed device. On a standard
  Linux system RBD is also a device of that system.
- `logical_io`: additional stacked system devices matching `dm-N` or `mdN`,
  partition counters, and otherwise excluded loop/ram/zram devices if explicitly
  observed as active swap block devices. Other loop/ram/zram devices remain excluded.
- `proxmox_guest_io`: RBD devices on a Proxmox host whose mapping is not
  confirmed as a snapshot. This is a candidate accounting layer, not a
  confirmed guest assignment. The existing RBD metadata and its verification
  status remain necessary for image attribution.
- `snapshot_io`: RBD devices on a Proxmox host with a verified non-head
  snapshot name (mapping status `ok` or `partial`).

Different layers can describe the same underlying I/O; the counters are not
independent amounts to sum across host and guest or stacked devices.

On native whole block devices `counter_generation` is `diskseq:<decimal>` when
the device number and disk sequence match before and after the sample, else
null. For partitions it is `partition:<parent_diskseq>:<st_dev>:<st_ino>`
when the parent sequence and partition sysfs directory identity agree at the
sample endpoints; otherwise null. This is a local lifetime hint, not an
immutable identity. In cgroups it is `cgroup:<st_dev>:<st_ino>` from the visible root before
and after reading io.stat. This identifies the cgroup accounting lifetime,
not an immutable physical device; cgroup inode or block-number reuse is
not fully detectable. Generation values are strings, scoped to the emitting
device and boot. Each rate-capable counter is cumulative, so valid deltas
require comparable identities, layers, counter generations and boot IDs,
positive elapsed time, and nondecreasing counters. Null generation is not
proof that two samples share a lifetime. Historical rows without the new
fields retain the previous contract and must not be assigned invented values.

Direct collector calls default to the legacy/scope-based profile `unknown`
when the environment variable is absent (system RBD is treated as a guest
candidate for compatibility; visible cgroups use io.stat). Manual checks use the
effective profile; for a disabled group an explicit one-shot check uses this
scope-based fallback. To reproduce a configured profile directly without
MQTT, for example on an LXC system:

```bash
printf '{}\n' | runuser -u server-tools -- env SERVER_TOOLS_MONITORING_PROFILE=lxc \
    /usr/bin/python3 -I -B /opt/server-tools/lib/monitoring-collect.py io | jq .
```

Offline tests: `python3 -B tests/monitoring-collect.py`,
`python3 -B tests/scheduler-launch-check.py`, `python3 -B tests/scheduler-config.py`
and `bash tests/mqtt-contract.sh`.

## Storage topology and swap accounting (decision 2026-12-30, time unknown)

The existing IO, filesystem and memory collectors stay independent. No new
job, MQTT topic, counter sampling cadence, DB projection column, privilege or
state file is introduced. Existing whole-device counters and Cgroup counters
are preserved. Additional native partition rows use `io_layer=logical_io`,
so consumers must select the desired accounting layer rather than sum every
row. The same applies to a directly observed loop/ram/zram swap block device.

Each block row can carry a `storage` object within the existing `block_io`
array. Its metadata is best effort, not an atomic inventory or a stable
global identity:

| Field | Type | Meaning |
| --- | --- | --- |
| `kernel_name` | string or null | Locally visible sysfs block name (not a replacement for `name`) |
| `dm_name` | string or null | Device-mapper name if readable |
| `device_kind` | string or null | `disk`, `stacked`, or `partition`, derived from sysfs |
| `backing_devices` | array of `major:minor` strings or null | Immediate lower-layer devices from sysfs slaves, or the parent of a partition; empty array means no dependencies observed, null means unavailable |
| `mount_role` | string or null | `root`, `mounted`, or `none` for an exact match in the collector's own mount namespace; null if unavailable or ambiguous |
| `swap_role` | string or null | `device` for an active dedicated swap block device, `file_backing` for a matched backing filesystem of a swap file, `mixed` for both, `none` for no exact match in a fully resolved system swap list; null if not ascertainable |

The collector reads selected sysfs attributes and mountinfo as its existing
unprivileged account. On a system it resolves active `/proc/swaps` entries
using metadata-only stat calls. A swap file's filesystem is not a dedicated
swap block device, and a negative exact match does not imply absence of
swap on underlying devices. The immediate dependencies can overlap among
rows; never count a device and its lower layers as independent I/O.
If the storage identity is unstable during native counter capture, metadata
is null. In a container only sysfs entries for already observed cgroup
device numbers are queried; host-wide counters and host swap tables are
never used. A container's local mount match may still be available even when
sysfs metadata is inaccessible. Container `swap_role` remains null: an
authoritative host-side assignment requires matching the actual host, time
and device identity. No mapping is inferred from a device name.

`monitoring-filesystem` adds integer `major` and `minor` (or null when
unavailable) to each existing `filesystems` item from mountinfo. A filesystem
device number can be virtual and need not correspond to a block row. Existing
filesystem type configuration and source path redaction remain unchanged.

IO pressure remains the existing system or cgroup `io_psi`, not a per-device
or swap-specific measurement. `monitoring-memory` already exposes
`memory_psi`, `swap_in_pages` and `swap_out_pages` from system vmstat or
cgroup memory.stat when supplied by the kernel. These count logical pages
and are not equivalent to actual block-device bytes (e.g. swap files or
compressed swap); page size is available from `monitoring-inventory`.
Unsupported cgroup diskstats timings, swap page counters and pressure
remain null, never synthesized.

## Kernel RBD mapping metadata (decision 2026-12-23)

The existing 60-second `monitoring-io` job additionally captures local kernel
RBD mapping metadata for every whole `rbdN` block device in its usual
`block_io` sample. The collector reads only selected attributes in
`/sys/block/rbdN` and `/sys/block/rbdN/device` as the existing unprivileged
job account. No Ceph command, Proxmox API call, elevated permission, state file,
new job, extra timer or separate event is required. The shared block I/O contract above extends container and other block-device
counters. Existing job enablement and cadence overrides remain applicable.

The existing counters, device name, major/minor and event-level `boot_id`
remain unchanged. A new optional `rbd` object is added inside the corresponding
row in `details.block_io` and identically in the existing JSON-serialized
`db.block_io` (`db_version: 3`; no new database projection column).
Older observations and non-RBD devices do not contain this object.

| Field | Type | Meaning |
| --- | --- | --- |
| `cluster_fsid` | string or null | Ceph cluster identity |
| `pool`, `pool_id` | string or null | Pool name and numeric ID |
| `namespace` | string or null | Pool namespace; empty string is the default namespace, null means unavailable |
| `image`, `image_id` | string or null | Ceph image name and image ID |
| `snapshot`, `snapshot_id` | string or null | Mapped snapshot name (kernel head marker retained) and ID |
| `diskseq` | decimal string or null | Local kernel block-device generation, scoped to the node and boot |
| `vmid_hint` | integer or null | Candidate guest ID from an exact `vm-N-disk-M` image name; not proof of guest ownership |
| `source` | string | `node` for direct observations; `reconstructed` reserved for historically reconstructed metadata |
| `status` | string | `ok`, `partial`, `unverified`, or `unknown`, as defined below |

Pool, snapshot and disk sequence numbers are transmitted as lossless decimal
strings. Image identity is scoped by cluster, pool and namespace; a local
`rbdN` name or major/minor pair is reusable, not a persistent image identity.
Different image IDs and snapshot IDs remain distinguishable.

For direct node observations, the collector reads the local device number
and disk sequence before reading its mapping attributes and checks both
again after reading `/proc/diskstats`. Status `ok` means both endpoint
checks agree with the counter row and all mapping attributes were readable.
`partial` means the generation checks succeeded but at least one attribute
is missing. `unverified` means attributes were readable and the device
number matched at both endpoints, but disk sequence was unavailable.
`unknown` means no mapping attributes could be read or the device changed,
disappeared or could not be matched to the counter row. Inconsistent metadata
is discarded, not guessed. Missing attributes are null; unavailable mapping
metadata does not change the overall I/O collection status or remove the
counter row. The provenance field distinguishes direct observations from
reconstruction without requiring a second shape for historical data.
Reconstructed metadata must preserve unavailable identifiers as null and
must not claim a directly observed kernel generation.

Local read-only check, without MQTT publication:

```bash
printf '{}\n' | runuser -u server-tools -- /usr/bin/python3 -I -B \
    /opt/server-tools/lib/monitoring-collect.py io | jq '.block_io[]? | select(.rbd != null)'
```

Offline checks: `python3 -B tests/monitoring-collect.py` and
`bash tests/mqtt-contract.sh`.

## SMART monitoring

The default cadence remains 1800 seconds, root, with the existing 300-second
scheduler timeout. Configure physical devices explicitly, for example:

```ini
smart_devices='["/dev/nvme0n1","/dev/disk/by-id/ata-example"]'
```

A valid empty list disables the periodic SMART job in the effective scheduler
plan and configuration snapshot, even with an explicit job enablement override.
It does not change any local configuration file. A change in effective enablement or activation reason of any conditional job
also makes the next configuration snapshot due, independently of its normal period. Invalid configuration is not treated as an empty list.
A race with removal of the last device after launch validation suppresses
the scheduled empty observation; no raw disk commands are issued.

To explicitly send one observation using the current configuration, regardless
of the scheduler's group or job enablement, run as root:

```bash
sudo /opt/server-tools/tools/monitoring-smart/send.sh
```

The manual job shares the normal repository and SMART job locks. It refuses to
overlap a running SMART observation and respects the configured output switch.
A successful manual send reports broker acknowledgement, not any application
processing beyond MQTT. An empty list sends an `info` observation with
`collection_status=not_configured`, `disks=[]`, `violations=[]` and no
scheduled interval. Invalid configuration or inaccessible devices are not
reported as healthy. The manual tool changes neither configuration nor scheduler
state.

The collector uses smartctl extended read-only information, with the existing
eight-second per-device timeout and standby guard. It accepts block-device
paths and explicitly configured NVMe controller character-device paths. No
automatic selection, self-tests or disk modification. For drives or bridges
without supported standby detection, verify behavior before use.

The existing `disks` array keeps its current fields and adds:

- Hardware identification (decision 2026-12-21), obtained from the same SMART
  response without any additional device query: `model`, `manufacturer` (only
  explicitly reported manufacturer or non-generic vendor; no inference from model
  names), `firmware_version`, `protocol`, and `drive_type` (`nvme`, `hdd`,
  `sata_ssd`, `ssd` or null if not reliably identifiable). `capacity_bytes` is
  the reported user capacity; `nvme_total_capacity_bytes` is the separately
  reported NVMe controller capacity, not a substitute for namespace capacity.
- `temperature_sensors_c`: NVMe sensors indexed from 1, preserving null
  positions; `ata_temperature_sensors_c`: clearly identified ATA temperature
  attributes by attribute ID. Primary temperature remains `temperature_c`.
- `temperature_warning_threshold_c`, `temperature_critical_threshold_c`,
  `temperature_operating_min_c`, `temperature_drive_trip_c`, lifetime min/max and lifetime
  over-/under-limit minutes, where reported. For older smartctl NVMe
  implementations the exact Celsius Identify threshold lines in the local
  JSON-enclosed text output are used if structured limits are unavailable.
- `percentage_used` (NVMe / standardized endurance statistic),
  `available_spare_percent`, `available_spare_threshold_percent`.
- `warning_temperature_minutes`, `critical_temperature_minutes`,
  `error_log_entries`, `unsafe_shutdowns`, `interface_crc_errors`,
  `scsi_grown_defects`,
  alongside the original media/sector counters.

Unsupported/absent optional values are null on a valid observation, not zero;
no raw logs or arbitrary vendor-specific attributes are sent. Serial numbers
are confined to protected static inventory metadata, not the dynamic disk row.
A device SMART failure or active NVMe Critical Warning remains critical; a
current ATA pre-failure threshold warning or pending/uncorrectable sectors
retains an active violation. Temperature is additionally evaluated as described
below; no new local wear thresholds or lifetime-counter alarms are introduced.
Standby, timeouts and invalid observations remain partial/unknown.

Offline: `python3 -B tests/monitoring-collect.py`,
`bash tests/monitoring-smart-output.sh`, `bash tests/mqtt-contract.sh`.

## Proxmox monitoring

Two opt-in root jobs in group `monitoring`, selected by `monitoring=proxmox`: monitoring-proxmox each minute (55s timeout), monitoring-proxmox-storage every five minutes (offset 4, 45s timeout). Local scheduler overrides are supported. PVE CLI calls require root; no privileged credential or remote API setup. On non-PVE systems the jobs skip without PVE output; no packages installed. All PVE operations are GET/read-only, no guest movement, backup start, disk or cluster changes. Each API/CLI call is bounded to six seconds. No local measurement history; a volatile timestamp bounds HA configuration reads. The size guard rejects oversized observations rather than pretending completeness; pagination and splitting are not supported.

`/etc/server-tools/jobs/monitoring.conf` supports `proxmox_cluster_id` (default empty: cluster name, standalone local node name; set a unique stable common namespace on all observers if names collide or are renamed) and `proxmox_ceph` (auto detects /etc/pve/ceph.conf, enabled or disabled). Separate observer UUID from target identity. Current node membership overrides stale LRM entries. Unmanaged stopped guests are not automatically errors. Ceph health checks use OSD-to-host mapping where available, unknown node otherwise. Ceph details are projected; no manager configuration stored. Historical tasks are repeated snapshots; no guaranteed exhaustive history or exact destination. Missing subqueries are identified in component_status.

Offline tests: `python3 -B tests/monitoring-proxmox.py`, `bash tests/mqtt-contract.sh`; then on a PVE host (before group activation) run `python3 -I -B jobs/monitoring-proxmox/collect.py fast` and `python3 -I -B jobs/monitoring-proxmox/collect.py storage`. Verify local collection and MQTT publishing separately. Synthetic fixtures contain no actual infrastructure data.



## Additional monitoring evidence (decision 2026-12-28/29, time unknown)

All fields below are additive; existing scopes, intervals (except hourly
inventory), health rules, and serialized JSON arrays/objects remain compatible.
Receivers must accept new projected db fields before enabling downstream
evaluation. Do not treat an omitted field, an unknown/partial observation, or a
stale snapshot as positive evidence.

### Kernel I/O evidence

The existing monitoring-io job reads the local kernel journal with a bounded
incremental cursor, only in system scope (never host kernel logs in LXC).
Decision 2027-01-01 (time unknown): the central default is now
`io_kernel_events=auto`, replacing `enabled`. Only the kernel-event collection
is affected; block/network counters and PSI remain enabled as before.

| Mode in `/etc/server-tools/jobs/monitoring.conf` | Physical system | Detected VM | Proxmox profile | Container |
| --- | --- | --- | --- | --- |
| `auto` (default) | enabled | not applicable | enabled | not applicable |
| `enabled` | enabled | enabled | enabled | not applicable |
| `disabled` | not applicable | not applicable | not applicable | not applicable |

Use an active local `io_kernel_events="enabled"` assignment in a VM with
passed-through physical storage, or `io_kernel_events="disabled"` to opt out.
No automatic passthrough detection. Existing active local overrides remain
effective; commented defaults do not override the new central value.
A bounded `systemd-detect-virt --vm` probe is performed only when needed in auto
mode. Confirmed VM/non-VM results are cached in a private runtime file for the
current boot; an unsuccessful/ambiguous probe is not cached and leaves
collection enabled. The explicit Proxmox profile is treated as a host.
An intentional opt-out in system scope clears the local cursor/activation
marker (also on automatic VM opt-out). No privilege elevation or journal-group changes are
performed automatically. The server-tools account needs verified access to the
kernel journal (root or an existing systemd-journal/adm membership). Operators
must review the broad system-log read access before granting it. Otherwise
`io_event_status=unknown`; existing I/O counters remain independently valid.
Since the decision of 2026-12-31 (time unknown), an enabled, applicable kernel
event collection reporting unknown adds a Warning violation
(`metric=io_event_coverage`, `target=kernel_journal`, `value=io_event_reason`).
This reports unavailable monitoring coverage, not damage to a disk; the overall
observation category is warning while performance collection remains ok.
A successful subsequent observation removes the violation. A successful
intentional opt-out or container scope emits `io_event_status=not_applicable`,
`io_events=null` and reason `disabled_by_config`, `virtual_machine` or
`container_scope` (replacing the former explicit opt-out status `disabled`).
This is not evidence that the disk is healthy or that an existing disk fault
has resolved. A failed cursor/activation cleanup emits unknown with reason
`checkpoint_deactivation_failed` and a coverage warning instead. Partial coverage
continues to be reported separately. Journal permissions are not changed automatically.
One bounded journal read per usual observation (4 s timeout, at most 1001
records); a failed seek may require a second bounded read. First activation
anchors the current boot without publishing older entries; a later boot reads
the available current-boot journal. Cursor loss, truncated tail and missing
access are explicitly partial/unknown, not healthy. A maximum of 64 events per
observation bounds payload size; excess available records are retried from
the last consumed cursor. Only after MQTT QoS-1 acknowledgement does the
cursor advance; retransmitted kernel events retain event IDs and timestamps.
The runtime cursor lives under /run/server-tools/monitoring-io; a tiny durable
activation marker is written once per boot, under /var/lib/server-tools/monitoring-io.

New fields: `io_event_status`, `io_event_reason`, `io_events` (array or null).
An event has a stable SHA-256 ID derived from boot and journal cursor, original
UTC `started_at=ended_at`, severity warning, typed kind and explicit kernel
device target or null. No raw messages or speculative physical disk identity.
Recognized patterns include explicit block/media errors, CRC/communication
errors, failures/timeouts and filesystem errors or error-induced read-only
remounts. Unrecognized or ambiguous messages are not evidence of failure.
Distinct journal records remain distinct; exact cursor replays are deduplicable.
There is no general kernel event correlation ID for deduplicating related but
distinct records.

`io_active_faults` and `io_active_fault_status` separately report a confirmed
ongoing filesystem failure when an explicit kernel read-only remount is
followed by a matching device and read-only superblock. The Error state is
observed, not inferred from arbitrary mounted-read-only filesystems. Recovery
requires the same observed mount(s) to be read-write; `ended_observed_at`
records the first proof of recovery, not an invented exact transition time.
Unmapped/disappearing devices and mounts are unknown. Other point events
do not establish sustained failure. These event/state fields are separate
from ordinary sample `violations` and category, which must not turn a point
event into a false continuous violation.

### Launcher inventory

Hourly monitoring-inventory includes `launcher`: status and installed/expected
SHA-256 identities for launcher and configuration helper, checkout branch,
revision and timestamp of the privileged observation. The existing root
dispatcher checks both files against the synchronized checkout after its
regular launcher reconciliation; manual launcher-update also refreshes this
evidence. The unprivileged inventor reads a protected root-owned group-readable
file, without GitHub calls or access to either installed root-only file.
Evidence from a different branch, revision, boot or older than two hours is
unknown, not current. A missing/invalid component is an Error; outdated or
unknown is Warning, current is OK. A syntax-valid content mismatch cannot
prove malicious damage rather than an older version. The inventory check
itself neither installs nor starts a launcher; if the launcher disappears
between privileged observations, its exact absence cannot be verified until
the next privileged check. Existing LAUNCHER_OUTDATED/recovery events remain
unchanged; consumers should correlate them with inventory launcher_version
rather than count the same condition twice. Local `launcher_inventory=disabled`
opts out of inventor evaluation.

### SMART temperature and static identity

Local `smart_temperature_overrides` maps exact configured device paths to
complete warning/error/critical °C specifications (null disables a level).
Then valid manufacturer limits: two ordered limits give warning=lower−10,
error=lower, critical=upper; one gives critical=limit, error=limit−10,
warning=limit−20. Only semantically suitable 20–150 °C manufacturer operating/
critical/trip limits are used; inconsistent limits fall back explicitly.
The configurable `smart_temperature_defaults` has the three ordered levels
for each reliably identified type: HDD 45/55/60, SATA SSD 50/60/70, NVMe
60/70/80. Unknown type without suitable manufacturer/local limits has no
fabricated threshold. Thresholds increase strictly when enabled. Composite/
current drive temperature is evaluated with >=; auxiliary sensors are
informational unless comparable limits are available. `smart_temperature_c`
violations include the actual value, target, severity and threshold.

Each valid SMART row includes `disk_identity` and `identity_quality` (hash
of hardware identifier or model+serial first, then by-id, by-path, device
path); ambiguous duplicates have null identity and explicit ambiguous quality.
A physical-path identity means connection, not proof of the same medium.
`disk_metadata_id` identifies the static metadata version; effective limits
and their source remain in the measurement. Data comes from the same existing
smartctl call. The root SMART job atomically caches typed hardware, serial,
hardware identifier, effective limits and their observed timestamp for the
hourly inventory under /var/lib/server-tools/public/smart-inventory.json
(root:server-tools 0640). `smart_inventory` describes configured devices,
last actually observed per-device metadata, and coverage/status; no new SMART
calls, no invented metadata from standby, no raw logs. A stale or changed
device configuration is not represented as a fresh sample. Inventory
publishes the latest cache snapshot; dynamic fields remain during compatibility
migration, including effective thresholds and identity. The receiver can use
metadata versions for historical association; it must not assume a metadata
snapshot received later applied retroactively to prior observations.

### HA configuration and reboot evidence

The existing five-minute monitoring-proxmox-storage job requests
/cluster/ha/resources and /cluster/ha/rules once per hour (manual check may
request immediately), using the already-read cluster guest resources. Its
`ha_configuration` contains resources with SID, guest ID/type/name/current
node/status, HA desired state/group and rules with membership, comments,
disabled state, node priorities/strictness and resource affinity;
`ha_config_observed_epoch_s` is the actual observation time. No rule evaluation,
placement change or new affinity violation. Missing API data is separate
partial/unknown evidence. Only a broker-acknowledged observation advances the
hourly marker. Disable with `proxmox_ha_config=disabled`.

monitoring-system adds `reboot_evidence`: marker mtime and validated deduplicated
package names from /run/reboot-required.pkgs (null when inaccessible/unknown).
The existing reboot_required Warning is unchanged; no arbitrary journal/package
logs or update origin guesses. No additional needrestart scan.
