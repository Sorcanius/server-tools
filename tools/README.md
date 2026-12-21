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

`system-failed/monitoring-reset.sh` sends a deliberately asserted healthy observation for exactly one named service or expected path on the local device, even when the object has been removed from configuration or is still unhealthy. It does not measure, repair, start or stop anything and does not change configuration or scheduler state. Later regular observations can report a continuing fault again.

```bash
bash /opt/server-tools/tools/system-failed/monitoring-reset.sh service example.service
sudo bash /opt/server-tools/tools/system-failed/monitoring-reset.sh service example.service active --apply
sudo bash /opt/server-tools/tools/system-failed/monitoring-reset.sh path "/mnt/example" error --apply
```

Without `--apply`, the tool shows the proposed payload only. The optional expected service state defaults to `active` (alternative `inactive`); the path severity defaults to `warning` (alternatives `error` and `critical`). Use the exact monitored object name. The manual event uses the ordinary component contract (`monitoring-services` or `monitoring-paths`, `info`, exit code 0, target-specific healthy row, empty violations, no scheduled interval). The message starts with `Manual monitoring reset` in both details and the existing DB message projection; `details.manual_reset=true` additionally identifies the override. It shares repository and job locks and requires root and broker acknowledgement for publication. Broker acknowledgement does not confirm downstream processing. No other metrics are supported by this tool.

## Launcher-Reparatur

Manueller Abgleich des unabhängig installierten Launchers und der Konfigurationsbibliothek nach einer Framework-Migration. Standardmäßig rein lesend; --apply ist für die Reparatur erforderlich. Das Werkzeug selbst ist kein Scheduler-Job; der reguläre Dispatcher hat einen separaten automatischen Abgleich.

```bash
bash /opt/server-tools/tools/launcher-repair/repair.sh
bash /opt/server-tools/tools/launcher-repair/repair.sh --apply
```

Siehe [Anleitung und Sicherheitsvoraussetzungen](launcher-repair/README.md).
