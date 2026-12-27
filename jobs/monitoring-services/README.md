# monitoring-services

Vergleicht den Zustand explizit überwachter systemd-Dienste mit ihrem lokalen Sollzustand. Meldet auch Restart-Zähler, ohne Dienste neu zu starten oder zu stoppen.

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

Einstieg: [`run.sh`](run.sh), installiert unter `/opt/server-tools/jobs/monitoring-services/run.sh`.

## Datenquelle und Verarbeitung

Eine gebündelte, auf fünf Sekunden begrenzte Abfrage mit `systemctl show --property=Id,LoadState,ActiveState,SubState,UnitFileState,MainPID,NRestarts,Result,ActiveEnterTimestampMonotonic -- <Units>`. Der Collector ordnet anhand der kanonischen Unit-ID zu.

- Soll active: active/running und active/exited gelten als erfüllt; unerwartet inactive ist error.
- Soll inactive: inactive gilt als erfüllt; unerwartet active ist warning.
- Nicht geladene oder failed Units sind error; Übergangszustände und fehlende Antworten sind unknown (keine fingierte Gesundheit).

## Konfiguration

Eine JSON-Zuordnung (max. 64 kanonische .service-Unitnamen) in `/etc/server-tools/jobs/monitoring.conf`:

```ini
services='{"cron.service":"active","example.service":"inactive"}'
```

Default `{}`: kein periodischer Lauf; auch enabled=true ohne Ziele erzwingt keinen Lauf. Die Einzelprüfung funktioniert unabhängig von `monitoring-system.failed_units`. Kein automatisches Übernehmen aller Services.

## Ausgabe und Auswertung

MQTT: `home/device/server-tools/monitoring-services/<category>/<fqdn>` (Schema 2, DB-Projektion Version 3 bei neuen Ereignissen). `services` je Ziel: `name`, `expected`, `active`, `sub`, `load`, `unit_file_state`, `result`, `pid`, `restarts` (NRestarts), `active_enter_monotonic_usec`, `status`; fehlende Antwort kann nur Name/Soll/Status enthalten. `violations` beschreibt Abweichungen als `service_state`. `restarts` ist ein systemd-Zähler, keine lokal berechnete Restart-Häufigkeit.

Die höchste aktive Verletzung bestimmt die Kategorie; ohne Verletzung ist eine vollständige Beobachtung `info`, eine unvollständige `unknown`. `collection_status`, `scope`, `interval_seconds` und `violations` dienen zur Einordnung; fehlende Werte sind nicht als Nullmessung zu verstehen. Die Grenzwerte bzw. Zustandsregeln werden pro Beobachtung ausgewertet, ohne zeitliche Eskalation vor Ort.

## Diagnose und manuelle Ausführung

Lokale Datenerhebung ohne MQTT (auf dem installierten Zielsystem):

```bash
printf '{}\n' | sudo -u server-tools /usr/bin/python3 -I -B \
    /opt/server-tools/lib/monitoring-collect.py services | jq .
systemctl show cron.service -p ActiveState -p SubState -p NRestarts
```

Echte einmalige Prüfung mit dem effektiven Job-Benutzer und Timeout; die erste Zeile zeigt nur die Ausführungsparameter, die zweite sendet die fachliche Meldung und Job-Run-Telemetrie. Auch bei deaktiviertem periodischem Job möglich, ohne ihn zu aktivieren:

```bash
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-services
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-services --apply
sudo tail -n 50 /var/log/server-tools/jobs/monitoring-services.log
```

Ein erfolgreicher Prüflauf bestätigt die Übertragung, nicht zwingend einen gesunden Messwert. Siehe [manuelle Prüfungen](../../scheduler/README.md#job-telemetrie).
