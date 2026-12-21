# system-monitor configuration

Shared threshold configuration for monitoring-cpu, monitoring-memory and monitoring-filesystem; see ../../docs/monitoring.md.

- Central defaults: `/opt/server-tools/config/system-monitor-thresholds.conf`.
- Local overrides: `/etc/server-tools/jobs/system-monitor.conf`.
- Dispatcher creates missing local files, refreshes commented defaults, and
  appends new keys as comments. Active local assignments are never rewritten.
- Remove the leading # and edit a value to override it. Comment it out again
  to inherit the central default. Use null to disable a severity level.
- Values are percentages except normalized load (a factor); comparisons use >=.
- Unknown active keys, duplicate assignments, invalid numbers and thresholds
  not increasing by severity are rejected when reading effective settings.
- Root owns the local directory (0750) and file (0640), group server-tools.
- Collectors call the helper each run. CPU observations retain effective thresholds
  in MQTT `details`, not as a top-level `db` field. Numeric violations additionally
  include the reached `threshold`. Since the decision of 2026-12-21, the periodic
  configuration snapshot includes effective thresholds in the corresponding job
  rows (`details.jobs` and serialized `db.jobs`), without changing existing fields.

Inspect effective configuration:

```sh
/usr/bin/python3 -I /opt/server-tools/lib/system-monitor-config.py effective
```

Offline test:

```sh
python3 -B /opt/server-tools/tests/system-monitor-config.py
```
