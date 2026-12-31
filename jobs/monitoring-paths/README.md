# monitoring-paths

Prüft, ob explizit erwartete Pfade als Dateien oder Verzeichnisse existieren und dem Prüfbenutzer zugänglich sind. Geeignet für Marker innerhalb erwarteter Datenbestände; keine Mount-Identitäts- oder Inhaltsprüfung.

## Betrieb und Aktivierung

| Einstellung | Zentraler Standard |
| --- | --- |
| Gruppe | `monitoring` |
| Cron-Zeitplan | `*/5 * * * *` |
| Ausführungsbenutzer | `server-tools` |
| Timeout | 90 s |
| Random-Delay (Fallback) | 0 s |
| Job-Run-Telemetrie | `false` |

Aktivierung und lokale Zeitplan-/Job-Overrides: [Job-Betrieb](../README.md#betrieb-und-konfiguration). Die tatsächliche Startzeit kann durch die automatische Startverzögerung abweichen. Die wirksamen Profilregeln stehen unter [Monitoring](../../docs/monitoring.md#monitoring-profiles-decision-2026-12-18). 

Einstieg: [`run.sh`](run.sh), installiert unter `/opt/server-tools/jobs/monitoring-paths/run.sh`.

## Datenquelle und Verarbeitung

Die lokale Konfiguration definiert die Zielpfade. [monitoring-path-probe.py](../../lib/monitoring-path-probe.py) führt je Pfad einen lesenden Metadatenzugriff (stat, folgt Symlinks) in einem separaten, auf zwei Sekunden begrenzten Prozess aus. Es werden weder Inhalte gelesen noch Objekte erstellt oder repariert. Ein Verzeichnis kann auch ohne den erwarteten Mount existieren; daher für Mount-Verfügbarkeit möglichst einen Marker innerhalb des Datenbestands prüfen.

## Konfiguration

`/etc/server-tools/jobs/monitoring.conf`, z. B.:

```ini
# Liste: alle warning; alternativ Zuordnung zur Stufe
paths='{"/srv/example/.marker":"error","/mnt/other":"warning"}'
path_users='{"/srv/example/.marker":"appuser","/mnt/other":"#12345"}'
```

Bis zu 32 explizite absolute Pfade (je max. 1024 UTF-8-Bytes); Severity warning/error/critical. Default `{}`: keine Ziele, daher kein periodischer Lauf (auch nicht mit enabled=true). Identische Pfad- und Benutzerduplikate werden für die Prüfung zusammengefasst (Entscheidung 2026-12-31, Uhrzeit unbekannt); widersprüchliche Zuordnungen bleiben Konfigurationsfehler. Ungültige Konfiguration ist nicht leer und blockiert die Übertragung anderer Job-Konfigurationen im Snapshot nicht. Ohne path_users läuft die Prüfung als server-tools; ein optionaler Eintrag pro bereits definiertem Pfad legt einen nicht-root Benutzer oder eine kanonische numerische UID mit führendem # fest, **keine GID**.

Delegation erfordert eine gezielte lokale sudoers-Freigabe exakt für den Helper mit dem jeweiligen Pfad, z. B. mit `visudo -f /etc/sudoers.d/server-tools-path-probe` (als root):

```sudoers
server-tools ALL=(appuser) NOPASSWD: NOSETENV: /opt/server-tools/lib/monitoring-path-probe.py --unprivileged /srv/example/.marker
server-tools ALL=(#12345) NOPASSWD: NOSETENV: /opt/server-tools/lib/monitoring-path-probe.py --unprivileged /mnt/other
```

Für unbekannte UIDs kann sudo >= 1.8.30 eine gezielte lokale Freigabe `Defaults:server-tools runas_allow_unknown_id` benötigen. Keine pauschalen Rechte vergeben; genaue Voraussetzungen und Sicherheitsgrenzen unter [Pfadidentität](../../docs/monitoring.md#optional-path-specific-identity-decision-2026-12-22). Kein automatischer Wechsel auf einen anderen Nutzer bei Ablehnung; keine Änderung von Eigentümern oder Gruppen.

## Ausgabe und Auswertung

MQTT: `home/device/server-tools/monitoring-paths/<category>/<fqdn>` (Schema 2, DB-Projektion Version 3 bei neuen Ereignissen). `paths` (auch `db.paths` als JSON-Text): Pfad, konfigurierte Severity, Status (`ok`, `missing`, `inaccessible`, `timeout`, `unknown`) und `exists` true/false/null. Fehlende, nicht erreichbare und zeitüberschreitende Pfade melden `path_exists` mit der individuell konfigurierten Stufe. Unerwarteter Probefehler wird unbekannt, nicht fehlend. Bei explizit leerer Konfiguration und manueller Prüfung: leeres Array mit `info`.

Die höchste aktive Verletzung bestimmt die Kategorie; ohne Verletzung ist eine vollständige Beobachtung `info`, eine unvollständige `unknown`. `collection_status`, `scope`, `interval_seconds` und `violations` dienen zur Einordnung; fehlende Werte sind nicht als Nullmessung zu verstehen. Die Grenzwerte bzw. Zustandsregeln werden pro Beobachtung ausgewertet, ohne zeitliche Eskalation vor Ort.

## Diagnose und manuelle Ausführung

Lokale Datenerhebung ohne MQTT (auf dem installierten Zielsystem):

```bash
printf '{}\n' | sudo -u server-tools /usr/bin/python3 -I -B \
    /opt/server-tools/lib/monitoring-collect.py paths | jq .
# Optional, nach lokaler Freigabe und visudo -c:
sudo -u server-tools /usr/bin/sudo -n -u '#12345' -- \
    /opt/server-tools/lib/monitoring-path-probe.py --unprivileged /mnt/other
```

Echte einmalige Prüfung mit dem effektiven Job-Benutzer und Timeout; die erste Zeile zeigt nur die Ausführungsparameter, die zweite sendet die fachliche Meldung und Job-Run-Telemetrie. Auch bei deaktiviertem periodischem Job möglich, ohne ihn zu aktivieren:

```bash
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-paths
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-paths --apply
sudo tail -n 50 /var/log/server-tools/jobs/monitoring-paths.log
```

Ein erfolgreicher Prüflauf bestätigt die Übertragung, nicht zwingend einen gesunden Messwert. Siehe [manuelle Prüfungen](../../scheduler/README.md#job-telemetrie).
