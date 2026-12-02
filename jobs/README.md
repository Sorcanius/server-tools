# jobs

Generische periodische Aufgaben, die auf mehreren Systemen eingesetzt werden.

Aktuell:

- debian-update/ – Debian-Updates mit MQTT-Ereignis nach Schema 2 mit DB-Feldern.
- mount-check/ – Mountprüfung und gezielte Reparatur mit MQTT-Ereignis nach Schema 2 mit DB-Feldern.

Zeitplan und Random-Delay stehen zentral in config/jobs.conf und können lokal über /etc/server-tools/scheduler/jobs.local.conf angepasst werden. Die Fachskripte enthalten keinen eigenen Start-Delay.

Geschlossene projektspezifische Systeme gehören nach projects/<projekt>/.
