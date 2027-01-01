# tools

Manuell gestartete, generische administrative Werkzeuge.

Ein Tool gehört hierher, wenn es unabhängig von einem bestimmten Projekt auf verschiedenen Systemen sinnvoll eingesetzt werden kann.

Beispiel:

- `pi-usb-disk-check/`
- [`legacy-check/`](legacy-check/README.md) – rein lesende Inventur bekannter Altlasten.

Projektbezogene Werkzeuge liegen stattdessen unter:

```text
projects/<projekt>/tools/
```

## Failed systemd units

Added 2026-12-18. Manual only; no scheduler integration.

```bash
bash /opt/server-tools/tools/system-failed/system-failed-list.sh
sudo bash /opt/server-tools/tools/system-failed/system-failed-reset.sh
```

The reset tool lists the current failed units, requires confirmation and resets only the listed names. It does not restart or disable units. Resetting also clears systemd start-rate counters; it does not repair underlying faults. The final list shows remaining failures.

### Manual monitoring reset (decision 2026-12-21)

`system-failed/monitoring-reset.sh` supports three operations. The isolated reset sends a deliberately asserted healthy observation for exactly one supported fault object (SMART extension: decision 2026-12-24, time not recorded; interactive selection and additional isolated state resets: decision 2026-12-27, time not recorded) on the local device, even when the object has been removed from configuration or is still unhealthy. The isolated reset does not measure, repair, start or stop anything. Later regular observations can report a continuing fault again. The real check mode executes a registered job once (extended by decision 2027-01-01, time not recorded; resetter 1.2.0). It does not change scheduler activation or schedule, but the selected workload can make system changes. The known diagnostic jobs retain their non-repairing mode.

```bash
sudo bash /opt/server-tools/tools/system-failed/monitoring-reset.sh
bash /opt/server-tools/tools/system-failed/monitoring-reset.sh service example.service
sudo bash /opt/server-tools/tools/system-failed/monitoring-reset.sh service example.service active --apply
sudo bash /opt/server-tools/tools/system-failed/monitoring-reset.sh path "/mnt/example" error --apply
bash /opt/server-tools/tools/system-failed/monitoring-reset.sh smart /dev/example
sudo bash /opt/server-tools/tools/system-failed/monitoring-reset.sh smart /dev/example --apply
bash /opt/server-tools/tools/system-failed/monitoring-reset.sh raid md127
bash /opt/server-tools/tools/system-failed/monitoring-reset.sh system reboot-required
sudo bash /opt/server-tools/tools/system-failed/monitoring-reset.sh mount-check
sudo bash /opt/server-tools/tools/system-failed/monitoring-reset.sh mount-check --apply
sudo bash /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-cpu --apply
sudo bash /opt/server-tools/tools/system-failed/monitoring-reset.sh check debian-update
sudo bash /opt/server-tools/tools/system-failed/monitoring-reset.sh check debian-update --apply
sudo bash /opt/server-tools/tools/system-failed/monitoring-reset.sh job debian-update
sudo bash /opt/server-tools/tools/system-failed/monitoring-reset.sh job debian-update --apply
```

With no arguments (or `--interactive`), a guided numbered menu opens. It lists configured service units, paths and exact SMART aliases from the effective monitoring configuration, including their declared state/severity, or existing Linux md array names from sysfs. It never scans disks or probes targets. A manual entry remains available for removed targets or unavailable configuration. Choose 0 to go back/exit. The exact payload is displayed before explicit confirmation (j/ja; default no), then the menu reopens. EOF cancels. Root is required for publication and normally for automatic target discovery. With positional arguments and without `--apply`, the tool shows the proposed payload only. The optional expected service state defaults to `active` (alternative `inactive`); the path severity defaults to `warning` (alternatives `error` and `critical`). Use the exact monitored object name. The manual event uses the ordinary component contract (`monitoring-services`, `monitoring-paths`, `monitoring-smart`, `monitoring-raid` or `monitoring-system`, `info`, exit code 0, target-specific healthy row, empty violations, no scheduled interval). The message starts with `Manual monitoring reset` in both details and the existing DB message projection; `details.manual_reset=true` additionally identifies the override. It shares repository and job locks and requires root and broker acknowledgement for publication. Broker acknowledgement does not confirm downstream processing. For SMART, use the exact configured or previously reported `/dev/...` path (including any alias); the device need not still exist. The reset accepts no extra option and asserts health and sector recovery for that disk only (`passed=true`, `nvme_critical_warning=0`, `pending=0`, `uncorrectable=0`). These are synthetic values, not measurements; no temperatures, wear data or other device counters are fabricated. RAID asserts only `array_state=active` and `degraded=0` for one named Linux md array. System reset asserts only `reboot_required=false`; it does not assert a failed-unit list or touch systemd. These are explicit synthetic state assertions, not measurements or repairs.

**Real checks:** CPU, RAM/swap, filesystem usage, mount-check, I/O, Proxmox and Proxmox storage open a genuine one-shot check in the numbered menu. Menu item 13 also offers all registered jobs, including disabled ones. The previously allowlisted monitoring collectors, heartbeat and mount-check remain diagnostic jobs; other workloads are marked as potentially modifying. The `check JOB_ID` command previews the registered script path, effective execution user, timeout, optional expected duration, activation reason, execution mode and one-time invocation; `--apply` or menu confirmation invokes the same job runner with a new run ID and real lifecycle telemetry. The alias `mount-check` selects that job. Root is required for the preview and execution. This deliberately runs even if the configured schedule/profile has disabled the job; the tool itself does not change the schedule or activation. The configuration is rechecked under the repository lock before execution.

Normal collectors publish actual values, actual violations and explicit empty or not-applicable observations (when supported by the component). A missing or unreadable configuration is not silently converted to a healthy measurement. A Proxmox non-applicable observation does not assert the health or identity of an unknown cluster. The manual mount check never mounts or restarts anything; it reports absent/unreachable configured mounts as failures, and sends `info` / `no_mountpoints` when no relevant mount exists. A technical job success means the diagnostic ran and published its observation, not that every checked condition is healthy. The final job lifecycle message must also be acknowledged by the broker; the tool reports an unconfirmed or skipped execution as unsuccessful. This acknowledgement does not confirm downstream processing. Registered package and game updates can be executed in this mode only on explicit request; these are real maintenance operations, not read-only checks, and can install/remove packages or restart services. They retain their normal functional publication contract (possibly best effort); an acknowledged lifecycle completion is not proof of receipt of every functional message. Unregistered job IDs and arbitrary caller-supplied script paths are rejected. Use a real execution to resolve a technical job failure whenever appropriate, rather than issuing a synthetic reset.

**Manual technical job failure reset** (decision 2026-12-30, time not recorded; resetter 1.1.0): menu item 14 and `job JOB_ID [--apply]` select exactly one registered local scheduler job, including disabled jobs and package/update jobs. The validated, read-only job inventory is used for discovery and validation; root is required. Preview without `--apply`, explicit confirmation in the menu, and a second registration check under the shared repository lock precede publication. The selected job's own lock prevents a reset during an active run. No job script is invoked, no schedule/configuration is changed, and no successful run or healthy measurement is asserted. The event is published to `job-run/info/...` and is a distinct operator reset, not lifecycle telemetry. The recipient must support this event type; a broker acknowledgement alone does not establish that the technical fault was cleared. The reset applies only to the technical execution-result fault; deadlines, missing reports, missing completions, runtime violations and actual measurements remain independent. Later failed runs may establish a new technical fault. See the [event contract](../scheduler/README.md#job-telemetrie).

SMART temperature/wear and individual failed units reported by the system collector cannot be forcibly cleared by the isolated reset. The real check mode may report current measurements, but never invents measurements or clears missing individual objects through unrelated healthy results.

Offline tests: `bash tests/monitoring-reset.sh` and `bash tests/manual-check.sh`.


## Launcher-Reparatur

Manueller Abgleich des unabhängig installierten Launchers und der Konfigurationsbibliothek nach einer Framework-Migration. Standardmäßig rein lesend; --apply ist für die Reparatur erforderlich. Das Werkzeug selbst ist kein Scheduler-Job; der reguläre Dispatcher hat einen separaten automatischen Abgleich.

```bash
bash /opt/server-tools/tools/launcher-repair/repair.sh
bash /opt/server-tools/tools/launcher-repair/repair.sh --apply
```

Siehe [Anleitung und Sicherheitsvoraussetzungen](launcher-repair/README.md).
