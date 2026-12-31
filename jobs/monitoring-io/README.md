# monitoring-io

Sammelt Netzwerk- und Blockgeräte-I/O sowie I/O-Pressure für den sichtbaren Systembereich. Liefert kumulative Messzähler für die Beobachtung von Datenverkehr und I/O-Last, keine lokal berechneten Durchsatzraten.

## Betrieb und Aktivierung

| Einstellung | Zentraler Standard |
| --- | --- |
| Gruppe | `monitoring` |
| Cron-Zeitplan | `* * * * *` |
| Ausführungsbenutzer | `server-tools` |
| Timeout | 15 s |
| Random-Delay (Fallback) | 0 s |
| Job-Run-Telemetrie | `false` |

Aktivierung und lokale Zeitplan-/Job-Overrides: [Job-Betrieb](../README.md#betrieb-und-konfiguration). Die tatsächliche Startzeit kann durch die automatische Startverzögerung abweichen. Die wirksamen Profilregeln stehen unter [Monitoring](../../docs/monitoring.md#monitoring-profiles-decision-2026-12-18). 

Einstieg: [`run.sh`](run.sh), installiert unter `/opt/server-tools/jobs/monitoring-io/run.sh`.

## Datenquelle und Verarbeitung

- `/proc/net/dev`: Empfangs-/Sende-Bytes, Pakete, Fehler und Drops je Interface außer lo. `/sys/class/net/<interface>/` liefert MAC, Linkstatus, MTU und ggf. Geschwindigkeit in Mbit/s; `ip -j address show` ergänzt IP-Adressen.
- Auf Systemen (nicht im Container): `/proc/diskstats` zusammen mit `/sys/block`, ohne loop/ram/zram. Ganze Blockgeräte mit Major/Minor, Lese-/Schreiboperationen, Bytes (512 Byte pro Kernel-Sektor), Millisekundenzählern und laufenden Operationen.
- Im Profil `lxc` und verifiziertem sichtbaren Cgroup-v2-Root: `/sys/fs/cgroup/io.stat`. `rbytes/wbytes/rios/wios` werden auf dieselben Lese-/Schreibbytes und -operationen abgebildet. Der Gerätename ist die Major:Minor-Nummer. Nicht verfügbare Zeit- und Lastzähler sind null.
- Bei RBD-Geräten `rbdN`: zusätzliche lokale Zuordnungsdaten aus `/sys/block/rbdN/device` sowie dev/diskseq. Der Collector prüft die Gerätegeneration vor und nach dem Counter-Read; bei Wiederverwendung oder Diskrepanz werden Zuordnungsdaten verworfen, nicht die I/O-Zeile. Kein Ceph-/Proxmox-Kommando.
- PSI: `/proc/pressure/io` (System) bzw. `/sys/fs/cgroup/io.pressure` (verifizierter Container). Ist die Block-I/O-Quelle im Container nicht verfügbar, bleibt `block_io=null`; ein erfolgreich gelesenes leeres io.stat ergibt `[]`. Ein Profil-/Scope-Konflikt liefert kein Block-I/O. Keine eigene Zielauswahl oder Grenzwerte.

Zusätzlich erfasst der reguläre Job passive Kernel-I/O-Fehler im System-Scope, sofern das Jobkonto bereits verifizierten Journalzugriff hat. Seit Entscheidung 2027-01-01 (Uhrzeit unbekannt) gilt zentral `io_kernel_events="auto"`: physische Systeme und Proxmox-Hosts werden geprüft, erkannte VMs nicht. Für VMs mit durchgereichten physischen Datenträgern kann in `/etc/server-tools/jobs/monitoring.conf` aktiv `io_kernel_events="enabled"` gesetzt werden. `io_kernel_events="disabled"` beendet die Erfassung bewusst; LXC/Container bleiben unabhängig vom Override ausgeschlossen. Die normalen I/O- und Netzwerkzähler sowie PSI werden weiterhin erfasst. Keine zusätzliche Rechtevergabe, kein aktiver Datenträgertest. Ereignisse und bestätigte anhaltende Read-only-Zustände bleiben getrennt von den Leistungszählern. [Feldvertrag, Cursor und Opt-out](../../docs/monitoring.md#kernel-io-evidence).

## Ausgabe und Auswertung

MQTT: `home/device/server-tools/monitoring-io/<category>/<fqdn>` (Schema 2, DB-Projektion Version 3 bei neuen Ereignissen). `interfaces`, `block_io`, `io_psi` in `details`, strukturiert bzw. als JSON-Text in `db`. Alle Blockzeilen enthalten `io_layer` und `counter_generation` (ggf. null). Die Geräte-UUID, der Hostname und die Boot-ID stehen wie bisher im Ereignis. RBD-Zeilen enthalten optional `rbd` mit Cluster-FSID, Pool/ID, Namespace, Image/ID, Snapshot/ID, `diskseq`, `vmid_hint` (nur Hinweis), `source=node` und `status` (`ok`, `partial`, `unverified`, `unknown`).

Seit der Entscheidung vom 2026-12-29 (Uhrzeit unbekannt) gilt für
alle Profile der [gemeinsame Block-I/O-Feldvertrag](../../docs/monitoring.md#shared-block-io-contract-decision-2026-12-29-time-unknown).
Systemgeräte und Cgroup-Blockgeräte sind `device_io`; gestapelte Systemgeräte,
Proxmox-RBD-Gastkandidaten und bestätigte RBD-Snapshots werden getrennt
gekennzeichnet. Keine zusätzliche Gastzuordnung im Collector.

Keine Ressourcenverletzungen für hohe I/O-Last in diesem Job. Bei aktivierter Kernel-Fehlererfassung mit `io_event_status=unknown` (z. B. fehlender Journalzugriff) wird die Überwachungsverletzung `io_event_coverage` mit Ziel `kernel_journal` und Severity `warning` gemeldet. Die normalen Leistungsdaten bleiben gültig; eine erfolgreiche Abfrage entfernt die Warnung. Erfolgreich deaktivierte oder nicht anwendbare Erfassung meldet `not_applicable` mit Grund und `io_events=null`, keine Warnung und keine bestätigte Entwarnung für Datenträgerfehler. Eine fehlgeschlagene Deaktivierung des lokalen Cursorzustands ist dagegen eine Coverage-Warnung. Zähler beziehen sich auf die jeweilige Identität/Boot-ID; fehlende Felder oder Mapping-Metadaten dürfen nicht als 0 oder als sichere Gastzuordnung interpretiert werden. [RBD-Feldvertrag](../../docs/monitoring.md#kernel-rbd-mapping-metadata-decision-2026-12-23).

## Diagnose und manuelle Ausführung

Lokale Datenerhebung ohne MQTT (auf dem installierten Zielsystem). Das Beispiel verwendet LXC; für ein Standardsystem `enabled`, für einen Proxmox-Host `proxmox` setzen:

```bash
printf '{}\n' | sudo -u server-tools env SERVER_TOOLS_MONITORING_PROFILE=lxc /usr/bin/python3 -I -B \
    /opt/server-tools/lib/monitoring-collect.py io | jq .
```

Echte einmalige Prüfung mit dem effektiven Job-Benutzer und Timeout; die erste Zeile zeigt nur die Ausführungsparameter, die zweite sendet die fachliche Meldung und Job-Run-Telemetrie. Auch bei deaktiviertem periodischem Job möglich, ohne ihn zu aktivieren:

```bash
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-io
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-io --apply
sudo tail -n 50 /var/log/server-tools/jobs/monitoring-io.log
```

Ein erfolgreicher Prüflauf bestätigt die Übertragung, nicht zwingend einen gesunden Messwert. Siehe [manuelle Prüfungen](../../scheduler/README.md#job-telemetrie).
