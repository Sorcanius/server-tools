# monitoring-smart

Liest SMART-Gesundheits- und Verschleißdaten explizit konfigurierter Datenträger. Ziel sind aktive Gerätefehler und verfügbare Betriebsdaten, nicht ein SMART-Selbsttest.

## Betrieb und Aktivierung

| Einstellung | Zentraler Standard |
| --- | --- |
| Gruppe | `monitoring` |
| Cron-Zeitplan | `7,37 * * * *` |
| Ausführungsbenutzer | `root` |
| Timeout | 300 s |
| Random-Delay (Fallback) | 0 s |
| Job-Run-Telemetrie | `false` |

Aktivierung und lokale Zeitplan-/Job-Overrides: [Job-Betrieb](../README.md#betrieb-und-konfiguration). Die tatsächliche Startzeit kann durch die automatische Startverzögerung abweichen. Die wirksamen Profilregeln stehen unter [Monitoring](../../docs/monitoring.md#monitoring-profiles-decision-2026-12-18). 

Einstieg: [`run.sh`](run.sh), installiert unter `/opt/server-tools/jobs/monitoring-smart/run.sh`.

## Datenquelle und Verarbeitung

Benötigt smartmontools (smartctl) und Zugriff auf die physischen Geräte auf einem unterstützten Nicht-Container-System. Je Gerät wird read-only `smartctl --json=o -x -n standby,0 <Gerät>` mit 8 s Timeout verwendet; Blockgeräte und explizite NVMe-Controller werden akzeptiert. Kein automatischer Scan, keine Self-Tests oder Datenträgeränderungen. Standby-Schutz gilt nur, soweit Laufwerk/Bridge ihn unterstützen; vor Aktivierung prüfen.

Gemeldeter SMART-Health-Fehler oder aktiver NVMe Critical Warning: critical; aktueller ATA-Pre-Failure-Threshold, pending/uncorrectable sectors: warning (soweit nicht schon ein anderer Health-Verstoß erfasst wurde). Temperatur wird anhand lokaler Overrides, Herstellergrenzen bzw. konfigurierbarer typbezogener Fallbacks bewertet. Betriebsstunden, Verschleiß und sonstige historische Zähler bleiben Diagnosewerte. Fehlende Werte bleiben unbekannt.

## Konfiguration

`/etc/server-tools/jobs/monitoring.conf` (bis 32 explizite Gerätepfade unter /dev):

```ini
smart_devices='["/dev/nvme0n1","/dev/disk/by-id/ata-example"]'
```

Grenzwertpriorität, Standardwerte, lokale Overrides und Datenträgeridentität: [Monitoring](../../docs/monitoring.md#smart-temperature-and-static-identity).

Default `[]`: periodischer Job automatisch aus (auch mit enabled=true). Profil lxc deaktiviert SMART standardmäßig. Kein Paket wird vom Job installiert. Stabilen Gerätepfad mit lokal geprüfter Identität auswählen.

## Ausgabe und Auswertung

MQTT: `home/device/server-tools/monitoring-smart/<category>/<fqdn>` (Schema 2, DB-Projektion Version 3 bei neuen Ereignissen). `disks`: Pfad, status/passed, Modell/Firmware/Typ/Protokoll, Kapazitäten in Bytes, Temperatur(en) und gemeldete Limits, Betriebsstunden, endurance/spare, Reallocated/Pending/Uncorrectable, NVMe-Warnung, Medien-/Fehlerzähler und weitere typisierte optionale Felder. `violations`: `smart_health` bzw. `smart_sectors`. Zusätzlich `smart_temperature_c`, effektive Temperaturgrenzen und Datenträger-/Metadatenidentität. Seriennummern nur in der geschützten statischen Inventur, keine rohen Logs. Expliziter manueller Leerlauf sendet not_configured und ein leeres Array. [Vollständige SMART-Feldbeschreibung](../../docs/monitoring.md#smart-monitoring).

Die höchste aktive Verletzung bestimmt die Kategorie; ohne Verletzung ist eine vollständige Beobachtung `info`, eine unvollständige `unknown`. `collection_status`, `scope`, `interval_seconds` und `violations` dienen zur Einordnung; fehlende Werte sind nicht als Nullmessung zu verstehen. Die Grenzwerte bzw. Zustandsregeln werden pro Beobachtung ausgewertet, ohne zeitliche Eskalation vor Ort.

## Diagnose und manuelle Ausführung

Auch lokale Abfragen greifen auf Datenträger zu; vorher Standby-Unterstützung prüfen. Der folgende Python-Aufruf sendet kein MQTT.

Lokale Datenerhebung ohne MQTT (auf dem installierten Zielsystem):

```bash
printf '{}\n' | sudo /usr/bin/python3 -I -B \
    /opt/server-tools/lib/monitoring-collect.py smart | jq .
```

Alternativer echter Einzelversand mit festem Timeout von 300 s und gemeinsamer Job-Sperre, unabhängig von periodischer Freigabe (Broker-Bestätigung erforderlich):

```bash
sudo /opt/server-tools/tools/monitoring-smart/send.sh
```

Echte einmalige Prüfung mit dem effektiven Job-Benutzer und Timeout; die erste Zeile zeigt nur die Ausführungsparameter, die zweite sendet die fachliche Meldung und Job-Run-Telemetrie. Auch bei deaktiviertem periodischem Job möglich, ohne ihn zu aktivieren:

```bash
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-smart
sudo /opt/server-tools/tools/system-failed/monitoring-reset.sh check monitoring-smart --apply
sudo tail -n 50 /var/log/server-tools/jobs/monitoring-smart.log
```

Ein erfolgreicher Prüflauf bestätigt die Übertragung, nicht zwingend einen gesunden Messwert. Siehe [manuelle Prüfungen](../../scheduler/README.md#job-telemetrie).
