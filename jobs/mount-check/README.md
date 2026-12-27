# mount-check

Generischer Mount-Check mit gezieltem Reparaturversuch für zusätzliche Mounts aus `/etc/fstab`. `/` wird nie angefasst.

Seit der Entscheidung vom 2026-12-26 werden Einträge mit der Mountoption `noauto` sowie Einträge vom Dateisystemtyp `swap` übersprungen (weder Prüfung noch Reparatur). Die übersprungenen Einträge werden im Job-Log kenntlich gemacht. Andere zusätzliche Mountpoints werden wie bisher geprüft und bei Bedarf repariert, auch wenn `nofail` gesetzt ist. `details.checked` zählt nur tatsächlich geprüfte Mountpoints; wenn bei einem direkten Aufruf oder einer Konfigurationsänderung während des Starts keine verbleiben, meldet der Job `info` mit `reason=no_mountpoints` und Exit-Code 0.

MQTT-Service `mount-check` (Schema 2). Erfolg mit `details.exit_code=0`, Fehler mit `1`, `2` oder `3`. `details.legacy_status` enthält denselben numerischen bisherigen Status; reparierte und fehlgeschlagene Mountpoints sind Arrays. Die definierten Nachrichtenfelder stehen unter `db`.

Der Scheduler steuert den stündlichen Lauf und einen Standard-Random-Delay von bis zu 300 Sekunden. Das Script selbst enthält keinen Start-Delay mehr.

Die zentrale Konfigurationsauflösung (Entscheidung 2026-12-26) schaltet den
periodischen Job bei nachweislich leerer Auswahl automatisch ab. Ein
konfigurierter, aber aktuell nicht gemounteter Mountpoint bleibt prüfpflichtig;
ungültige oder nicht lesbare fstab-Einträge gelten nicht als leer.
Die bestehende Gruppenfreigabe und explizite lokale Deaktivierung bleiben
wirksam. Änderungen an /etc/fstab invalidieren den Scheduler-Plan und die
Startvalidierung.

Der manuelle Prüflauf über `tools/system-failed/monitoring-reset.sh mount-check --apply`
(Entscheidung 2026-12-27, Uhrzeit unbekannt) setzt über den Job-Runner
`SERVER_TOOLS_MANUAL_CHECK=true`. Der reguläre fachliche Check wird auch
bei deaktiviertem periodischem Job ausgeführt. Er prüft dieselbe Auswahl
aus fstab, führt aber **keine Reparatur** aus: ein nicht erreichbarer oder
nicht gemounteter Zielpfad wird direkt als Fehler gemeldet. Bei nachweislich
leerer Auswahl wird die echte Meldung `info / no_mountpoints` übertragen.
Die fachliche Meldung muss bestätigt sein, bevor ein erfolgreicher Jobabschluss
gemeldet werden kann; Zeitplan und Konfiguration bleiben unverändert.

## Quellen und Befehle

Der Job liest die konfigurierte Mount-Auswahl mit `findmnt --fstab --tab-file /etc/fstab --noheadings --raw --output TARGET,FSTYPE,OPTIONS`.
Für jeden ausgewählten Zielpfad prüft er `mountpoint -q` und die
Erreichbarkeit mit `timeout 5 stat`. Im regulären Lauf versucht er bei
fehlendem Mount `timeout 30 mount <Mountpoint>`; bei nicht erreichbarem
Mount ermittelt `systemd-escape --path --suffix=mount` die Mount-Unit und
der Job führt `systemctl reset-failed` sowie `timeout 30 systemctl restart`
für diese Unit aus. Nach zwei Sekunden wird erneut geprüft. Ein
uninterruptibler Kernelzugriff kann einen Timeout überdauern.

Gruppe `base`, root, nominell jede Stunde zur Minute 0, 600 s Timeout,
300 s Fallback-Delay (automatischer Offset ist standardmäßig aktiv),
Job-Run-Telemetrie true. [Lokale Konfiguration](../README.md#betrieb-und-konfiguration).
Die Zielauswahl wird über /etc/fstab gesteuert, nicht über monitoring.conf;
`mount-check.enabled=false` in jobs.local.conf deaktiviert den Einzeljob.

## Ausgabe und Diagnose

MQTT-Topic `home/device/server-tools/mount-check/<category>/<fqdn>`.
Kategorie success bei erreichbaren Mounts, warning bei erfolgreicher Reparatur,
error bei weiterhin fehlenden/nicht erreichbaren Mounts, unknown bei
Fstab-Fehler, info bei keiner Auswahl. `details.checked`, `repaired`,
`failed`, `reason`, `legacy_status` werden in die DB-Projektion übernommen;
Arrays sind dort JSON-Text. Keine direkte Datenbankverbindung.

```bash
findmnt --fstab --tab-file /etc/fstab --output TARGET,FSTYPE,OPTIONS
mountpoint -q /mnt/example; echo "$?"
timeout 5 stat /mnt/example
sudo tail -n 50 /var/log/server-tools/jobs/mount-check.log
```

Echte einmalige Nur-Lese-Prüfung mit Vorschau und anschließender bewusster
Ausführung (MQTT mit Zustellbestätigung, keine Reparatur):

```bash
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh mount-check
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh mount-check --apply
```

Das direkte `run.sh` ohne manuellen Prüfmodus kann Mounts reparieren und
verändern; für die Diagnose den oben gezeigten manuellen Prüflauf verwenden.
