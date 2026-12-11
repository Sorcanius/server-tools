# Framework-Abschluss vor dem ersten Release

Implementierung in development; keine Freigabe ohne Integrationstest.
Fachliche Projekte, Tools, Jobs und Services bleiben getrennt.

## Implementiert – gemeinsam zu prüfen
- Git-Dateiattribute, Python-Cache, Gitignore, LF und EditorConfig.
- Drei Release-Kanäle; Branch-Metadaten für nicht privilegierte Sender.
- Permanente Installations-UUID, automatische Nachrüstung im Dispatcher,
  explizite Regeneration auf Klonen und DB-Vertrag V3 für neue Events.
- Gemeinsame Konfigurationspflege für Sync, Scheduler und Credentials.
- Strukturierte Framework-Fehler, Wiederholungsbegrenzung und Recovery.
- Logrotate täglich, 14 Generationen, 10 MiB bei Aufruf, copytruncate.
- Framework-Abhängigkeiten automatisch ergänzen; APT-Fehlerretry begrenzt.
- Checkout-Sperre und Integritätsprüfung; bestehende Repository-Locks.
- Status/Health-Check rein diagnostisch; explizites Launcher-Update.
- Framework-Deinstallation mit Dry-Run und Erhalt lokaler Daten.
- CI und Offline-Tests.

## Vor Freigabe
- Offline-Tests und CI vollständig prüfen.
- DevContainer: Sync, Launcher-Update, Health-Check, Scheduler-Overrides,
  MQTT als root und server-tools ohne Ausgabe von Geheimnissen prüfen.
- Tatsächliche Logrotation, konkurrierende Locks, unterbrochener Checkout,
  Launcher-/Helper-Update bei Unterbrechung und frische Installation in
  entbehrlicher Testinstanz prüfen.
- Deinstallation ausschließlich in entbehrlicher Instanz testen.
- Branch Protection und Release-Tags erst beim offiziellen Release.
- Altlastenbereinigung und fachliche Migration separat.

## Offene Migration – DB-Vertrag V3

- [x] Gemeinsame V3-Projektion, UUID und zentrale Serialisierung komplexer
  Felder implementiert; V1/V2-Queue-Kompatibilität im Code erhalten.
- [x] Isolierte Offline-Tests `tests/device-id.sh` und `tests/mqtt-contract.sh`
  am 2026-12-06 erfolgreich ausgeführt (temporäre Verzeichnisse, simuliertes
  Publishing; kein Zugriff auf Produktivsysteme).
- [ ] Live-Dispatcher, Berechtigungen und unveränderte UUID nach erneutem
  Sync auf development-Geräten prüfen; Klon-Regeneration isoliert prüfen.
- [ ] Node-RED, SQL-Typen, bestehende Daten, persistente Queues und
  Versionskompatibilität einschließlich langfristiger Sender prüfen.
- [ ] Integrationstests vor Übernahme nach testing abschließen; zentrale
  UUID-Doppelbelegungsprüfung und eindeutiges Backfill separat umsetzen.
  Details: [DB-Vertrag V3](database-contract.md).

## Grenzen
- Checkout-Schutz ist kein atomarer Austausch des gesamten Baums.
- Launcher und Helper werden einzeln atomar installiert; gemeinsamer
  atomarer Versionswechsel ist noch nicht implementiert.
- Unsicherer Checkout: lokale Fehlerprotokollierung statt Ausführung seines Codes.
- Logrotation ist keine kontinuierliche Speichergrenze.
- Externe Shell-ENV-Verbraucher müssen vor Rollout separat geprüft werden.

## Geplant – strukturierte Aktionshistorie (2026-12-07)

- [x] Mindestumfang V1 beschlossen (2026-12-10): tatsächliche automatisierte Eingriffe erfassen, getrennt von regulären Prüfungen und Job-Lifecycle-Telemetrie. Pro Aktion mindestens Zeitpunkt, Gerät, Komponente, Aktion und Ergebnis. Ziel: nachvollziehbare Aktionshistorie, keine zusätzliche automatische Fehlerbehebung.
- [ ] V1 implementieren: tatsächlich installierte Debian-Paketupdates, Zomboid-Updates und ausgelöste Neustarts, Mount-Wiederherstellungen, Framework-Versionswechsel und Wiederherstellungen sowie freigegebene automatische Dienst-Start-/Stop-Versuche. Regelmäßige Prüfungen ohne Änderung bleiben in den regulären Job-/Messdaten; fehlgeschlagene Eingriffsversuche mit Ergebnis erfassen. Weitergehende Lifecycle- und Korrelationsfelder unten bleiben Entwurfsaufgaben, keine Voraussetzung für komplexe zusätzliche Telemetrie.
- [ ] Schnittstellenentwurf prüfen: action_id (stabile Vorgangs-ID über mehrere Ereignisse), action, action_target, action_reason, action_status, action_duration_s. Noch keine verbindlichen Feldnamen, Statuswerte oder DB-Version beschlossen. Bestehende servicebezogene Felder action (Framework/PV) haben bereits andere Semantik; Kollisionen ausdrücklich auflösen. Versionsstrategie und additive/inkompatible Änderungen gemäß Datenbankvertrag dokumentieren, vorhandene Queues und Empfänger berücksichtigen.
- [ ] Lebenszyklus modellieren: erkannt/angefordert, begonnen/ausgelöst, unterlassen, fehlgeschlagen, ausgeführt und nachweislich verifiziert. Wiederholungen und mehrere Ereignisse derselben Aktion korrelieren; eindeutige event_id pro Ereignis beibehalten, action_id nicht als Ereignis-ID verwenden. Keine Erfolgsmeldung ohne entsprechende Evidenz, keine ungesicherten Geheimnisse in Ziel/Grund/Meldung.
- [ ] Fachliche Quellen prüfen: Project Zomboid (Server-/Modupdate, Countdown, kontrollierter Restart, Dienstbereitschaft), Debian-Update (APT-Wartung gegenüber tatsächlich veränderten Paketen), Mount-Check (Reparatur und erneute Erreichbarkeitsprüfung), Framework (Recovery, Sync/Branch-Wechsel), erkannte Systemneustarts/Identitätsänderungen sowie künftiges Dienstmonitoring mit Neustartversuchen. Aus Beobachtungen keine ausgeführten server-tools-Aktionen ableiten. Vorhandenes Verhalten und lokale Betreiberentscheidungen erhalten.
- [ ] Gemeinsame Projektion, Dokumentation, Offline-Contract-Tests und kontrollierte Integrationstests ergänzen; Fehler- und Abbruchpfade, Duplikate, null/fehlende Werte, alte Nachrichten und unabhängige Betreiberumgebungen berücksichtigen. Keine automatische DDL oder zusätzliche Empfängerabhängigkeit ohne dokumentierte Migration.
- [ ] Empfänger-/Dashboard-Auswertung zunächst anhand tatsächlich vorhandener Meldungen möglich; textbasierte Klassifikation als Übergangslösung kennzeichnen. Ein ausgelöster Restart ist kein Nachweis der Betriebsbereitschaft; ein erfolgreich beendeter APT-Lauf ist kein Nachweis installierter Paketupdates.

Status: Entwicklungsaufgabe, keine Änderung des aktuellen MQTT-/DB-Vertrags und keine Implementierung der Aktionsfelder erfolgt.

## Geplant – austauschbare Datentransporte (nachgelagert)

- [x] Erste transportunabhängige Ausgabeschnittstelle für Jobs, Services, Projekte und Tools implementiert und mit unverändertem Heartbeat getestet; bestehende Ereignisidentität, Zeitstempel und versionierten Datenvertrag erhalten.
- [ ] MQTT als Standardtransport und vorerst einzigen produktiven Transport beibehalten; bestehende Sender und Empfänger kompatibel halten.
- [ ] Optionale Transportmodule für PostgreSQL, HTTP/API und lokale JSON-Ausgabe bei konkretem Bedarf entwickeln. Transportwahl lokal konfigurierbar machen; keine zusätzlichen Pflichtabhängigkeiten für MQTT-Betreiber.
- [ ] Sicherheitsmodell, Fehlerbehandlung, Zustellbestätigung, Wiederholungen, Duplikate und transportübergreifende Contract-Tests vor Implementierung spezifizieren.

Status: erste Output-Fassade mit MQTT-Backend implementiert und Offline-/Heartbeat-Live-Test auf development erfolgreich. Weitere Transporte und vollständige interne Aufteilung zurückgestellt. Bestehender Vertrag bleibt erhalten.

## Monitoring

Architektur, Intervalle, Auswertungsregeln, Performanceziele und offene Tests: [Monitoring](monitoring.md). CPU als erste Komponente; weitere Jobs erst nach Implementierung registrieren. Datenbankoptimierung zurückgestellt.

## Beschlossene nächste Entwicklung (2026-12-10)

- [ ] [Scheduler](../scheduler/README.md): deterministischer UUID-Faktor, kürzester regulärer Slotabstand bei unregelmäßigen Plänen, rückwärtsgerichtete Cron-Prüfung und sekundengenauer asynchroner Start; bestehende lokale Overrides, Locks und Catch-up erhalten.
- [ ] Einheitliche optionale Start-/End-Telemetrie im Job-Runner, allgemeine technische Fehler zentral, fachliche Informationen im Job; Soft-Limit-Warning ohne Abbruch, bestehende Timeouts beibehalten.
- [ ] Vollständiger effektiver Job-/Dienstkonfigurationssnapshot bei Start, Änderung und periodisch (stündlicher Default, lokal überschreibbar).
- [ ] [Monitoring](monitoring.md): neutrale Geräte-Offline-Semantik, Dienst-Sollzustand, monitoring_only als sicherer Standard, maximal ein freigegebener Eingriff je Störung, Aktionshistorie und Deaktivierungsprozess.
- [ ] Empfängervertrag, zentrale Auswertung und kontrollierte Abnahmetests; keine automatische DDL oder Freigabe.
- [ ] Noch separat konzeptionell besprechen: Benachrichtigungen und endgültige Dashboard-Struktur V3.1.

Der aktuelle Implementierungsstand ist in den verlinkten Entwicklungsabschnitten dokumentiert; Live-Abnahme und Freigabe bleiben offen.

### Central evaluation implementation (2026-12-11)

- [x] Optional separate PostgreSQL view/function layer, source adapters for explicit hyphen/underscore table naming, full snapshot validation and initial reachability/job/service/current fault/history evaluation; synthetic SQL test suite added.
- [ ] Complete target-level PVE consolidation, rolling CPU/OOM analysis, exact schedule/missing-run and inferred fault history, frequency-derived warnings.
- [ ] Receiver-side installation, actual data and grants, query performance and dashboard acceptance on development; no sender DDL or changes to existing raw tables.

### Development test gate (2026-12-11)

Initial central evaluation, rolling CPU/OOM, Proxmox target consolidation and cron-aware missing-report/current job-fault views are implemented on development; see [database README](../database/README.md) for precise limitations. Begin controlled integration acceptance before further automatic service intervention development. Verify checkout/branch, local overrides and stable UUID, scheduler with existing delays and opt-in automatic delay, functional events plus job-run correlation, valid complete config-snapshot including disabled jobs, actual receiver types/records and optional SQL installation, then exercise offline, missing reports, service expectations, CPU/OOM and PVE cases. Existing receiver tables are not rewritten. Automatic service intervention and structured action-history sender development remain separate; no promotion without operator approval. Inferred fault history, detailed slot reconciliation, PVE-to-device mapping, policy overrides and Grafana integration still open.
