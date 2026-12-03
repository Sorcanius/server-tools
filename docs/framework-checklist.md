# Framework-Checkliste vor dem ersten Release

Geltungsbereich: Installation, Sync, Branches, Dateirechte, Konfiguration,
Bibliotheken, Scheduler-Infrastruktur, Logs, Tests und Dokumentation.
Fachliche Projekte, Tools, Services und Jobs bleiben separat.

## Implementiert, Integrationstest erforderlich
- Git-Ausführungsattribute an apply-permissions.sh angeglichen.
- Python-Bytecode bei regulären Aufrufen und Tests unterdrückt.
- Branch-Metadaten für nicht privilegierte MQTT-Sender über öffentliche Datei.
- Gitignore, LF-Regeln und EditorConfig.
- GitHub Actions: Offline-Framework-Tests.
- Status/Health-Check und aktualisierte Hauptdokumentation.

- Zentrale Logrotation: tägliche Prüfung über das System-logrotate, 14 Generationen,
  maxsize 10M, gzip mit delaycompress, copytruncate für offene Logdateien.
  Integrationstest und Prüfung vorhandener lokaler Regeln erforderlich.

- Framework-Fehlerbehandlung: strukturierte Fehler für Sync, Konfiguration,
  Dispatcher, Berechtigungen, Abhängigkeiten, Logrotation und Scheduler.
  MQTT-Versuche pro Stufe/Fehlercode auf 900 s begrenzt; Recovery nach erfolgreicher
  Stufenprüfung. Unsichere oder unvollständige Checkouts bleiben lokal protokolliert.
  Explizites Launcher-Update und Integrationstests erforderlich.

## Weitere Arbeitspakete
- Konfigurationsverwaltung: Scheduler-Overrides und Credential-Dateien
  getrennt prüfen; keine Auswertung beliebiger Shell-Daten durch neue Parser.
- Abhängigkeiten: Bootstrap-Mindestpakete und zentralen Paketabgleich
  unterscheiden; Paketfehler, APT-Locks und erneute Prüfung testen.
- Sync-Abbruch während Reset/Checkout, Wiederanlauf und Sperren mit Langläufern
  testen; atomare Checkout-Strategie erst nach Prüfung der Dienstpfade.
- Launcher-Update bei Unterbrechung und Versionskonflikt testen.
- Deinstallationskonzept: geplante Jobs stoppen, keine gemeinsam genutzten
  Pakete entfernen, lokale Daten standardmäßig erhalten, Dry-Run.
- Vor Release: Branch Protection und Release-Tags bewusst konfigurieren.

Keine persönlichen Einstellungen oder Zugangsdaten ins Repository übernehmen.
Freigabe erst nach Tests auf development und testing.
