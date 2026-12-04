# Framework-Abschluss vor dem ersten Release

Implementierung in development; keine Freigabe ohne Integrationstest.
Fachliche Projekte, Tools, Jobs und Services bleiben getrennt.

## Implementiert – gemeinsam zu prüfen
- Git-Dateiattribute, Python-Cache, Gitignore, LF und EditorConfig.
- Drei Release-Kanäle; Branch-Metadaten für nicht privilegierte Sender.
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

- [ ] Bestehende Sender und gemeinsame MQTT-Projektion auf den neuen flachen
  DB-Vertrag migrieren; komplexe Werte als JSON-Strings (SQL TEXT).
- [ ] Node-RED, SQL-Typen, bestehende Daten, persistente Queues und
  Versionskompatibilität prüfen; PV-Experiment in die allgemeine Lösung überführen.
- [ ] Offline- und Integrationstests vor Übernahme einer V3-Implementierung
  nach testing abschließen. Details und vollständige Aufgabenliste:
  [DB-Vertrag V3](database-contract.md#todo--migration-bestehender-implementierungen-auf-v3).

## Grenzen
- Checkout-Schutz ist kein atomarer Austausch des gesamten Baums.
- Launcher und Helper werden einzeln atomar installiert; gemeinsamer
  atomarer Versionswechsel ist noch nicht implementiert.
- Unsicherer Checkout: lokale Fehlerprotokollierung statt Ausführung seines Codes.
- Logrotation ist keine kontinuierliche Speichergrenze.
- Externe Shell-ENV-Verbraucher müssen vor Rollout separat geprüft werden.
