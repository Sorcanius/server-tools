# system-monitor configuration

Preparation for the periodic system-monitor job. This commit supplies the
configuration lifecycle, not the metrics collector or scheduler registration.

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
- The collector will call the helper each run and include effective thresholds
  in MQTT details, never in the database allowlist.

Inspect effective configuration:

```sh
/usr/bin/python3 -I /opt/server-tools/lib/system-monitor-config.py effective
```

Offline test:

```sh
python3 -B /opt/server-tools/tests/system-monitor-config.py
```
