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
