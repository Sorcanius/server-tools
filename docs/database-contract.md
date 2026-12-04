# Verbindlicher MQTT-Datenbankvertrag

Äußeres MQTT-Schema 2 bleibt unverändert. Der nachfolgende DB-Vertrag Version 3 (`db_version: 3`) ist der verbindliche Soll-Standard für alle Neuentwicklungen und künftigen Erweiterungen der DB-Schnittstelle, unabhängig von Job/Service/Projekt/Tool.

**Umsetzungsstand:** Der vorhandene Code erzeugt weiterhin Version 2 (`db_version: 2`), einschließlich des erfolgreichen, noch experimentellen PV-Forecast-Tests mit serialisierten Intervallen. Die Umstellung bestehender Sender, gemeinsamer Bibliotheken und Empfänger ist eine gesonderte offene Migration. Dieses Dokument ändert keine laufende Implementierung und aktiviert Version 3 nicht. Neue oder erweiterte Schnittstellen müssen Version 3 vor ihrer Veröffentlichung tatsächlich implementieren und testen; ein bloßer Versionswechsel genügt nicht.

## Grundregeln

- Der Sender entscheidet über DB-Felder, ausschließlich über `payload.db`. Ein Feld in details allein erzeugt keine Spalte. Eine explizite, injektive Zuordnung in `lib/mqtt.sh` ist verbindlich; keine Überschneidung mit gemeinsamen Feldern. Neue Sender müssen Zuordnung, Einheiten, Datentypen und Tests ergänzen.
- SQL-Bezeichner kleingeschriebenes snake_case, möglichst kurz und eindeutig. Keine Strukturpräfixe `system_`, `details_`, `service_`. Fachliche Präfixe wie client_, disk_ oder config_ sind erlaubt. Einheiten beispielsweise _s, _ms, _bytes, _pct, _c, _w, _wh; Byte/s ausdrücklich _bytes_s, nicht bps. Keine Änderung fachlicher Einheiten durch Umbenennung. Serialisierte JSON-Objekte und -Arrays behalten ihren fachlichen Vertrag.
- Tabelle aus `service.name` (Bindestriche durch Unterstriche ersetzen; Bezeichner validieren), zeitbasierte Tabelle je Service, nicht je Host. Nur db wird gespeichert; keine zusätzliche Service-Spalte, keine MQTT-Schemaversion in db, kein redundanter UTC-/lokaler Zeitstempel. Andere Payload-Teile bleiben für fachliche Verarbeitung verfügbar.
- `time` ist Ereigniszeit in UTC als ISO-8601-String; Empfänger schreibt sie explizit als timestamptz, nicht NOW() und nicht zusätzlich als Textspalte. Zeitzonenoffset bleibt erhalten. Bei Bedarf Empfangszeit separat als bewusst vereinbartes Feld, nicht stillschweigend.
- Pflichtfeld `time`: bei Erzeugung und vor Veröffentlichung vorbereiteter Nachrichten zentral validieren. Zulässig ist ein tatsächliches Kalenderdatum (Jahr 0001–9999) in UTC mit Sekundenauflösung (`YYYY-MM-DDTHH:MM:SS+00:00` oder `Z`) und exakter Übereinstimmung mit `system.timestamp_utc`. Fehlende, leere, ungültige oder abweichende Werte verhindern die Veröffentlichung mit `INVALID_EVENT_TIME`; keine automatische Ersetzung durch die aktuelle Zeit. Auch V1-Queue-Events müssen nach der Projektion diese Prüfung bestehen. Pi-hole nutzt die Prüfung bei der Ereigniserzeugung, bevor der persistente Publisher die Nachricht erhält.
- Datentypen und Einheiten beibehalten; Integer passend zur Wertebreite (z.B. große Byte-Zähler bigint), numerische Werte numerisch, boolesch boolesch. Komplexe Werte gemäß dem nachfolgenden V3-Standard serialisieren. Null bleibt unbekannt; fehlende optionale Felder bleiben fehlend. Keine redundanten abgeleiteten Messwerte oder lokalen Schwellwerte historisieren.
- Keine Geheimnisse im DB-Objekt, keine beliebigen Details oder unbereinigten Credential-Werte. Bei inkompatibler Änderung DB-Version erhöhen und Empfänger-/Tabellenmigration dokumentieren.

## V3 – flacher DB-Block und komplexe Werte

- `payload.details` bleibt fachlich unverändert; native Arrays und Objekte sind dort zulässig.
- Jeder Wert unmittelbar unter `payload.db` ist ein JSON-Skalar (String, Zahl, Boolean oder null). Native Arrays und Objekte sind in V3 dort nicht zulässig. Explizit freigegebene komplexe Felder werden als jeweils ein gültiger, kompakter JSON-String übertragen, der sich verlustfrei zur ursprünglichen Struktur zurückwandeln lässt. Die innere Struktur wird weder geflattet noch auf zusätzliche Spalten verteilt.
- Die Serialisierung soll zentral in `lib/mqtt.sh` bei der DB-Projektion erfolgen, nach der Feldfreigabe und vor dem Versand. Bereits skalare Werte (auch gewöhnliche Strings, die wie JSON aussehen) bleiben unverändert. Keine doppelte Serialisierung. Leere Arrays und Objekte werden zu `"[]"` und `"{}"`, echtes null bleibt null, fehlende Felder bleiben fehlend.
- SQL-Zieltyp für serialisierte komplexe Werte ist `text`. Bei fachlicher Nutzung können diese ausdrücklich dokumentierten Felder mit `::jsonb` und z.B. `jsonb_to_recordset()` wieder aufgelöst werden. Keine automatische JSON-Erkennung oder Typumwandlung anhand beliebiger Textinhalte. Zeitstempel und übrige skalare Felder behalten ihre vereinbarten SQL-Typen.
- Empfänger übernehmen ausschließlich die freigegebenen DB-Felder ohne rekursives Flattening. Eine Nachricht mit n unterschiedlichen DB-Feldern erzeugt höchstens n entsprechende Spalten; die Anzahl innerer Elemente verändert das Tabellenschema nicht.
- Ereignisse mit unterschiedlichen `event_id` dürfen auch bei gleichem MQTT-Topic und kurzen Abständen nicht durch Anti-Polling zusammengefasst werden. Duplikaterkennung anhand der `event_id`; eine kurze Filterfrist ersetzt keine dauerhafte datenbankseitige Idempotenz, falls diese benötigt wird.
- Jede neue komplexe DB-Spalte ist mit Feldname, fachlicher Struktur, Transportkodierung und SQL-Typ explizit zu dokumentieren. Tests prüfen Skalare, Rückumwandlung, leere Werte, null, fehlende Felder sowie unveränderte fachliche Daten. Die Versionsangabe muss der tatsächlich erzeugten Projektion entsprechen.

Beispiel (gekürzter Ausschnitt):

```json
{
  "schema_version": 2,
  "details": {
    "intervals": [{"power_w": 300, "energy_wh": 300}]
  },
  "db": {
    "db_version": 3,
    "intervals": "[{\"power_w\":300,\"energy_wh\":300}]"
  }
}
```

## Gemeinsame Spalten (16)

| Spalte | Quelle / SQL-Typ |
| --- | --- |
| db_version | 3 (V3-Soll), 2 (bestehende V2-Sender) / integer |
| event_id | event_id / text |
| time | system.timestamp_utc / timestamptz |
| hostname | system.hostname / text |
| fqdn | system.fqdn / text |
| username | system.user / text |
| ip | system.ip / text |
| mac | system.mac / text |
| os | system.os / text |
| kernel | system.kernel / text |
| arch | system.arch / text |
| git_branch | system.git_branch / text oder null |
| timezone_offset | system.timezone_offset / text |
| category | details.category / text |
| message | details.message / text |
| exit_code | details.exit_code / integer |

`git_branch` beschreibt den tatsächlich ausgecheckten Branch. Root liest Git direkt; unprivilegierte installierte Sender lesen die vom Dispatcher publizierte Branch-Datei. Kommentiertes oder fehlendes lokales branch-Override bedeutet main als Auswahl, aber nicht als Ersatz für nicht nachweisbare Checkout-Metadaten. Bei unbekanntem Branch null statt irreführender Angabe. Git-Metadaten und lokale Sync-Konfiguration bleiben root-only.

## Services und Spaltenzuordnungen

Die Quelle ist jeweils `details.<Quellfeld>`. Gleiche Namen bleiben unverändert; die nachstehende Liste enthält ausschließlich explizit freigegebene spezifische Felder. Diese bestehenden Zuordnungen bleiben bei der V3-Migration erhalten; komplexe Werte ändern erst mit der tatsächlichen Umstellung ihre Transportkodierung und ihren SQL-Zieltyp.

### heartbeat

`uptime_seconds` → `uptime_s`, `server_tools_commit` → `git_commit`, `interval_seconds` → `interval_s`.

### pv-forecast

`forecast_id`, `generated_at_utc`, `forecast_date`, `provider`, `model_version`, `intervals`, `energy_wh`, `peak_w`, `peak_start_utc`, `complete_day`, `error_code`, `config_parameter`, `config_file`, `config_line`, `expected`, `action`.

### server-tools-launcher

`error_code`, `config_parameter`, `config_file`, `config_line`, `expected`, `action`, `stage`, `recovered_error_code`.

### debian-update

`updated`, `step`, `error`.

### mount-check

`repaired`, `failed`, `legacy_status`, `checked`, `reason`.

### project-zomboid

`available_version`, `installed_version`, `mod_check`, `mod_result`, `reasons`, `update_type`, `error`.

### pi-usb-disk-check

`disk_serial`, `disk_model`, `disk_index`, `disk_count`, `step`, `step_name`, `step_count`, `mode`, `event_type`, `step_status`, `result`, `elapsed_seconds` → `elapsed_s`, `progress_percent` → `progress_pct`, `estimated_total_seconds` → `estimated_total_s`, `eta_seconds` → `eta_s`, `offset_bytes`, `total_bytes`, `rate_bytes_per_second` → `rate_bytes_s`, `phase`, `result_grade`, `smart_health`, `reallocated`, `pending`, `uncorrectable`, `crc_errors`, `final_long_exit_code`, `destructive_test`, `information`, `log_path`, `success_count`, `failed_count`, `legacy_queue`, `previous_marker`, `initial_long_exit_code`, `progress_interval_seconds` → `progress_interval_s`, `disconnect_grace_seconds` → `disconnect_grace_s`, `chunk_mib`, `smart_restart_count`, `max_smart_restarts`.

### pihole-dns2mqtt

`timestamp` → `query_timestamp`, `request_id`, `client`, `client_id`, `client_ip`, `client_mac`, `domain`, `query_type`, `target`.


Heartbeat hat damit 19 Spalten einschließlich `time`. `interval_s` ist das nominelle, gleichmäßige Intervall aus dem effektiven Scheduler-Zeitplan (zentraler Default oder aktiver lokaler Override). Bei unregelmäßigen Zeitplänen, eingeschränkten Kalendertagen oder manuellem Aufruf ohne Scheduler-Metadaten ist es null. Es beschreibt geplante Slots, nicht tatsächlich beobachtete Abstände inklusive Random-Delay, Ausfällen oder Sommerzeitwechsel. Pi-hole `query_timestamp` ist der fachliche DNS-Zeitstempel (ISO-8601), nicht `time`. PV-Intervalle werden im V3-Soll als JSON-String in einer TEXT-Spalte gespeichert; das fachliche Array in details bleibt erhalten. Der Entwicklungstest verwendet diese Kodierung bereits bei db_version 2, ist aber keine vollständige V3-Implementierung.

## Rollout / Migration

Version 1 (`db_schema_version: 1`) ist das ursprüngliche Format, Version 2 (`db_version: 2`) die bisherige standardisierte Projektion mit nativen Arrays/Objekten (PV-Experiment ausgenommen), Version 3 (`db_version: 3`) der neue flache Soll-Standard. Während der Migration sind die tatsächlich unterstützten Versionen explizit zu unterscheiden. Neue Schnittstellen dürfen erst nach Implementierung der V3-Projektion und Prüfung der Empfänger als V3 veröffentlicht werden.

- Keine SQL-DDL durch server-tools. Bestehende Version-1-Tabellen werden nicht automatisch umbenannt, gelöscht oder überschrieben. Vor Übernahme nach testing/main Empfänger und bestehende Tabellen kontrolliert migrieren (Backup, Typen und TimescaleDB-Zeitspalte prüfen).
- Während gestaffeltem Rollout unterscheiden: Version 1 `db_schema_version: 1`, Version 2 `db_version: 2`. V1 auf V2 abbilden, einschließlich altem Ereigniszeitpunkt; zuvor gespeicherte Empfangszeiten sind nicht notwendigerweise Ereigniszeiten. Historische Daten nicht blind umschreiben. Keine Doppelspalten durch unkontrolliertes automatisches ALTER.
- Persistente V1-Queue-Events werden beim erneuten Publish aus ihrem unveränderten ursprünglichen Envelope auf Version 2 projiziert; keine aktuellen Metadaten nachtragen. Bereits vorbereitete V2-Events bleiben unverändert. Pi-hole-Langzeitprozess nach Rollout kontrolliert neu starten; bereits laufende Prozesse können den alten Code weiterverwenden.
- Offline-Contract-Test: `bash tests/mqtt-contract.sh`. Live: tatsächlichen Branch als root und server-tools vergleichen, auch ohne aktives branch-Override; SQL-Zeiten, Spaltennamen und JSONB prüfen.


## TODO – Migration bestehender Implementierungen auf V3

Noch nicht umgesetzt; keine automatische Änderung im Zuge dieser Vertragsfestlegung.

- [ ] Gemeinsame DB-Projektion in `lib/mqtt.sh` versionsbewusst erweitern, komplexe freigegebene Felder zentral serialisieren; PV-Experiment durch die allgemeine Lösung ersetzen.
- [ ] Bestehende Jobs, Services, Projekte, Tools und direkte Publisher (einschließlich Pi-hole, Mount-Check, Project Zomboid, Disk-Check und PV-Forecast) auf alle komplexen DB-Felder prüfen; einzeln migrieren und dokumentieren. Auch rein skalare Sender und Framework-Ereignisse auf Versionierung und Kompatibilität prüfen.
- [ ] Empfänger (Node-RED), automatische SQL-Tabellen-/Spaltenerstellung, Typzuordnung und bestehende Tabellen kontrolliert auf V3 vorbereiten; alte V1/V2-Daten und experimentelle PV-Daten berücksichtigen. Keine unkontrollierte Typänderung, kein Datenverlust.
- [ ] Persistente MQTT-Queues und ältere vorbereitete Nachrichten versionsbewusst behandeln; event_id und ursprüngliche Ereigniszeit bei Wiederholung erhalten. Keine ungeprüfte Neuetikettierung alter Daten als V3.
- [ ] Contract-Tests, komponentenspezifische Dokumentation und Live-Tests (JSON-String bleibt nach JSON2Object erhalten, keine zusätzlichen Spalten, verlustfreie Rückumwandlung, vollständige Ereignisübertragung) ergänzen.
- [ ] Vor Übernahme einer V3-Implementierung nach testing Empfängerkompatibilität, Versionsübergang und Datenmigration prüfen. Freigabe und Übernahme erfolgen ausschließlich durch den Repository-Eigentümer.
