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

## Launcher-Reparatur

Manueller Abgleich des unabhängig installierten Launchers und der Konfigurationsbibliothek nach einer Framework-Migration. Standardmäßig rein lesend; --apply ist für die Reparatur erforderlich. Kein Scheduler-Job und kein automatisches Launcher-Update.

```bash
bash /opt/server-tools/tools/launcher-repair/repair.sh
bash /opt/server-tools/tools/launcher-repair/repair.sh --apply
```

Siehe [Anleitung und Sicherheitsvoraussetzungen](launcher-repair/README.md).
