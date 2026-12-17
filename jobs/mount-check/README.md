# mount-check

Generischer Mount-Check mit gezieltem Reparaturversuch für zusätzliche Mounts aus `/etc/fstab`. `/` wird nie angefasst.

MQTT-Service `mount-check` (Schema 2). Erfolg mit `details.exit_code=0`, Fehler mit `1`, `2` oder `3`. `details.legacy_status` enthält denselben numerischen bisherigen Status; reparierte und fehlgeschlagene Mountpoints sind Arrays. Die definierten Nachrichtenfelder stehen unter `db`.

Der Scheduler steuert den stündlichen Lauf und einen Standard-Random-Delay von bis zu 300 Sekunden. Das Script selbst enthält keinen Start-Delay mehr.
