# mount-check

Generischer Mount-Check mit gezieltem Reparaturversuch für zusätzliche Mounts aus `/etc/fstab`. `/` wird nie angefasst.

Seit der Entscheidung vom 2026-12-26 werden Einträge mit der Mountoption `noauto` sowie Einträge vom Dateisystemtyp `swap` übersprungen (weder Prüfung noch Reparatur). Die übersprungenen Einträge werden im Job-Log kenntlich gemacht. Andere zusätzliche Mountpoints werden wie bisher geprüft und bei Bedarf repariert, auch wenn `nofail` gesetzt ist. `details.checked` zählt nur tatsächlich geprüfte Mountpoints; wenn keine verbleiben, meldet der Job `info` mit `reason=no_mountpoints` und Exit-Code 0.

MQTT-Service `mount-check` (Schema 2). Erfolg mit `details.exit_code=0`, Fehler mit `1`, `2` oder `3`. `details.legacy_status` enthält denselben numerischen bisherigen Status; reparierte und fehlgeschlagene Mountpoints sind Arrays. Die definierten Nachrichtenfelder stehen unter `db`.

Der Scheduler steuert den stündlichen Lauf und einen Standard-Random-Delay von bis zu 300 Sekunden. Das Script selbst enthält keinen Start-Delay mehr.
