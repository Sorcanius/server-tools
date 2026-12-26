# Verbindlicher Konfigurationsstandard für server-tools

Dieser Standard beschreibt die gemeinsame Konfigurationsbibliothek und die Anforderungen an automatisch verwaltete lokale Konfigurationen. Die komponentenspezifische Unterstützung ist in den folgenden Abschnitten beschrieben.

## Geltungsbereich und Verantwortlichkeiten

- Das Git-Repository ist die alleinige Quelle der zentralen Standardwerte und der gültigen Konfigurationsparameter.
- Gerätespezifische Abweichungen liegen ausschließlich unter `/etc/server-tools/`, außerhalb des Checkouts. Sie werden niemals nach Git übertragen.
- Gerätespezifisch variable betriebliche Einstellungen sollen lokal konfigurierbar sein, etwa Schwellwerte, Zeitpläne, Timeouts und Pfade. Welche Parameter eine Komponente konkret anbietet, wird gesondert festgelegt. Stabile Schnittstellen wie MQTT-Topic-Struktur, Payload-Vertrag sind keine beliebigen lokalen Overrides.
- Zugangsdaten sind ausschließlich lokal zu speichern; es gibt keine echten geheimen Standardwerte im Repo. Neue Scheduler-Gruppen sind ohne explizites lokales Opt-in deaktiviert. Bootstrap-Authentifizierung und Schlüsselmaterial behalten ihre besonderen Sicherheitsanforderungen.
- Eine gemeinsame Synchronisierungsroutine soll die Dateipflege für alle verwalteten Konfigurationen übernehmen. Fachliche Validierung und Verwendung bleiben Aufgabe der jeweiligen Komponente.

Der Dispatcher führt seit 2026-12-19 die vollständige Dateipflege bei geänderten verwalteten Dateien, Checkout-Wechsel, fehlendem Zustand, vorherigem Fehlschlag oder spätestens nach einer Stunde aus. Die unmittelbar wirksamen Einstellungen werden weiterhin bei der Nutzung gelesen und validiert. Eine erkannte Änderung der relevanten Dateimetadaten löst den Abgleich beim nächsten Dispatch aus.

## 1. Standardwerte auskommentiert hinterlegen

Bei der erstmaligen Erstellung einer lokalen Datei werden sämtliche aktuell im Repo definierten Parameter mit ihren zum Erstellungszeitpunkt gültigen Standardwerten auskommentiert eingetragen. Fehlt die Datei oder wurde sie gelöscht, wird sie beim nächsten Konfigurationsabgleich aus der dann aktuellen zentralen Vorlage neu erstellt. Ein altes Backup ist dabei keine Standardwertquelle.

Aktive Zeilen sind bewusste lokale Overrides. Kommentare sind lediglich Beispiele und wirken sich nicht auf die Laufzeit aus. Pflichtparameter ohne sinnvollen Standard erhalten einen dokumentierten Platzhalter oder keinen nutzbaren Wert; fehlende Pflichtwerte sind bei der Nutzung zu validieren.

## 2. Fehlende Parameter ergänzen

Neue oder lokal fehlende Parameter werden automatisch auskommentiert mit dem zum Ergänzungszeitpunkt aktuellen zentralen Standardwert ergänzt. Bereits vorhandene aktive oder regulär auskommentierte Parameter bleiben unverändert. Bestehende Zeilen werden nicht umsortiert. Fehlende Parameter können am Dateiende ergänzt werden.

## 3. Bestehende Kommentare nicht aktualisieren

Ändert sich ein zentraler Standardwert, werden vorhandene lokale Kommentarzeilen nicht aktualisiert. Auch Kommentare zu entfernten Parametern bleiben unverändert. Der zur Laufzeit wirksame Standard stammt stets aus dem aktuellen Repository-Stand, nicht aus einem lokalen Kommentar.

Der Dateikopf neu erstellter Dateien weist auf diese Semantik hin, beispielsweise:

```ini
# Commented values reflect the defaults at the time of insertion.
# Current defaults are always read from the repository.
# Active assignments override repository defaults.
```

Beispiel (symbolischer Parametername):

| Zustand | Zentral | Lokal | Wirksam |
| --- | --- | --- | --- |
| Erstmalige Erstellung | 300 | `# heartbeat.interval=300` | 300 |
| Zentral geändert | 200 | `# heartbeat.interval=300` | 200 |
| Lokaler Override | 200 | `heartbeat.interval=400` | 400 |
| Datei gelöscht und neu erzeugt | 200 | `# heartbeat.interval=200` | 200 |

## 4. Entfernte Parameter kennzeichnen

Nicht mehr zentral definierte aktive Parameter werden auskommentiert und mit `# DEPRECATED:` gekennzeichnet. Der vorherige Wert bleibt erhalten. Bereits auskommentierte Zeilen bleiben unverändert; keine bestehende Einstellung wird gelöscht.

```ini
# DEPRECATED: heartbeat.old_timeout=60
```

Ein später wieder eingeführter Parameter darf nicht automatisch als alter lokaler Override reaktiviert werden.

## 5. Backup vor automatischen Änderungen

Pro lokaler Konfigurationsdatei gibt es genau eine Backup-Generation der vorherigen Version. Sie wird ausschließlich vor einer tatsächlichen automatischen Inhaltsänderung einer bereits vorhandenen Datei erneuert. Bei unveränderten Dateien und erstmaliger Erstellung wird kein Backup erzeugt.

Beispiel: `/etc/server-tools/jobs/.backups/system-monitor.conf.bak`. Backups sind mindestens so restriktiv zu schützen wie die Originaldatei; insbesondere Sicherungen von Zugangsdaten dürfen nicht allgemein lesbar sein. Es erfolgt kein automatisches Wiederherstellen eines Backups bei einer absichtlich gelöschten Datei.

## 6. Atomare Dateierstellung und -änderung

Automatisch verwaltete Dateien werden atomar erstellt oder ersetzt. Die neue Datei wird vollständig in einer temporären Datei im selben Dateisystem geschrieben, geprüft und mit den vorgesehenen Besitzern und Berechtigungen versehen. Vor dem Austausch wird bei einer bestehenden Datei das Backup erstellt. Zwischenzeitliche Änderungen sind vor dem Austausch zu prüfen; eine erkannte gleichzeitige Änderung führt nicht zum Überschreiben des neuen lokalen Inhalts.

Unveränderte Dateien werden nicht neu geschrieben. Die Verarbeitung erfolgt nach Least Privilege; die Synchronisierung darf keine unsicheren Pfade oder unzulässigen Berechtigungen akzeptieren.

## 7. Wirksame Konfiguration und Validierung

| Situation | Verhalten |
| --- | --- |
| Kein aktiver lokaler Parameter | Aktuellen zentralen Standard verwenden |
| Aktiver gültiger lokaler Parameter | Lokalen Wert verwenden |
| Lokale Datei fehlt | Zentralen Standard verwenden und lokale Datei beim Abgleich erstellen |
| Zentral nicht mehr definierter aktiver Parameter | Gemäß Punkt 4 auskommentieren; nicht als Override verwenden |
| Ungültiger aktiver Wert | Konfigurationsfehler melden; kein stiller Rückfall |
| Mehrfach aktiv definierter Parameter | Konfigurationsfehler melden |
| Leerer aktiver Wert | Nach erwartetem Datentyp und Pflichtstatus validieren |

Die Synchronisierung korrigiert ungültige lokale Werte nicht eigenmächtig. Die fachliche Validierung prüft insbesondere Datentypen, Wertebereiche, Pflichtfelder und Abhängigkeiten zwischen Parametern. Ein Konfigurationsfehler beeinträchtigt die betroffene Komponente und ihre tatsächlichen Abhängigkeiten, nicht unnötig unabhängige Jobs oder Dienste.

## Einheitliche Konfigurationsfehlermeldungen

Konfigurationsfehler werden lokal geloggt und, sofern die MQTT-Verbindung verwendbar ist, einmal pro Fehlerereignis über die bestehende Ereignisschnittstelle der betroffenen Komponente mit Kategorie `error` gemeldet. Die strukturierte Meldung enthält den stabilen Fehlercode, die betroffene Datei, soweit bekannt die Zeilennummer und den Parameternamen, die erwartete Einstellung und die tatsächliche Aktion. Nicht verfügbare Angaben werden weggelassen oder mit null gekennzeichnet. Es werden ausschließlich tatsächlich bekannte Angaben gemeldet.

| Fehlercode | Bedeutung |
| --- | --- |
| CONFIG_INVALID_VALUE | Ungültiger Parameterwert |
| CONFIG_MISSING_VALUE | Notwendiger Wert fehlt |
| CONFIG_DUPLICATE_KEY | Parameter mehrfach aktiv definiert |
| CONFIG_INVALID_SYNTAX | Ungültiges Dateiformat |
| CONFIG_READ_FAILED | Konfiguration nicht lesbar |
| CONFIG_CONFLICT | Widersprüchliche Einstellungen |
| CONFIG_SYNC_FAILED | Automatische Konfigurationspflege fehlgeschlagen |

Beispiel für einen nicht vertraulichen RAM-Schwellwert:

```text
ERROR [system-monitor] CONFIG_INVALID_VALUE
File: /etc/server-tools/jobs/system-monitor.conf
Line: 12
Parameter: ram_used_percent.warning
Value: 150
Expected: numeric value between 0 and 100
Action: Job aborted
```

MQTT-Topic: `home/device/server-tools/system-monitor/error/example-host.example.org`.

Gekürzter Beispielpayload (der vollständige Event-Envelope wird weiterhin durch die gemeinsame MQTT-Bibliothek erzeugt):

```json
{
  "service": {
    "name": "system-monitor"
  },
  "details": {
    "category": "error",
    "message": "Invalid configuration value",
    "exit_code": 1,
    "error_code": "CONFIG_INVALID_VALUE",
    "config_file": "/etc/server-tools/jobs/system-monitor.conf",
    "config_line": 12,
    "config_parameter": "ram_used_percent.warning",
    "config_value": 150,
    "expected": "Numeric value between 0 and 100",
    "action": "job_aborted"
  }
}
```

Passwörter, Tokens, private Schlüssel und andere vertrauliche Werte dürfen weder in Logs noch in MQTT erscheinen. Fehlerhafte Eingabezeilen und Parser-Ausnahmen sind vor dem Logging entsprechend zu behandeln. Wenn MQTT selbst nicht verwendbar ist, ist die lokale Logmeldung der Rückfallweg. Keine rekursive MQTT-Fehlermeldung. 

## Gemeinsame Bibliothek und komponentenbezogene Ablage

Nur die Verarbeitungslogik wird zentralisiert. Die zentralen Vorlagen und lokalen Overrides bleiben den jeweiligen Komponenten zugeordnet: `jobs/<name>/`, `services/<name>/`, `projects/<name>/` und `tools/<name>/`, jeweils im Checkout bzw. unter `/etc/server-tools/`. Übergreifende Einstellungen bleiben in den Framework-Bereichen `config/` und `scheduler/`; Zugangsdaten bleiben im geschützten Bereich `credentials/`.

Die gemeinsame Bibliothek `lib/config.py` bietet die allgemeine Verarbeitung von einfachen einzeiligen `key=value`-Dateien als Daten, nicht als Shellcode. Zentrale aktive Zuweisungen definieren gültige Schlüssel und Standardwerte. Lokale aktive Zuweisungen überschreiben diese. Werte werden als Strings gelesen, damit z. B. Kennungen mit führenden Nullen, leere Werte und literal `null` nicht implizit umgewandelt werden. Datentypen, erforderliche Werte und Wertebereiche prüft die jeweilige Komponente. Unquotierte Werte werden getrimmt; ein mit Leerzeichen abgesetztes # beginnt einen Kommentar. Einfache Anführungszeichen sind literal, doppelte folgen JSON-String-Escapes. Keine Variablen- oder Kommandoexpansion.

Python-Aufrufer verwenden `effective()` und `sync()`; Shell-Aufrufer können die CLI verwenden:

```bash
python3 /opt/server-tools/lib/config.py read --defaults /path/to/defaults.conf --local /path/to/local.conf
python3 /opt/server-tools/lib/config.py sync --defaults /path/to/defaults.conf --local /path/to/local.conf --gid 0 --mode 600
```

Der lesende Aufruf liefert die effektiven Stringwerte als JSON auf stdout (nicht protokollieren, wenn vertraulich). Fehler werden als strukturierte, wertfreie JSON-Diagnosen auf stderr ausgegeben. Die Aufrufer übernehmen lokale Protokollierung, fachliche Fehler, MQTT-Publishing und die ausdrücklich freigegebene Behandlung nicht vertraulicher Werte. Der schreibende Aufruf erfordert root und bereits bereitgestellte sichere Elternverzeichnisse. Rechte werden bei neuen Dateien und Inhaltsänderungen explizit gesetzt; zu weitreichende bestehende Rechte werden abgelehnt. Ein Lock serialisiert Bibliotheksaufrufe; zusätzliche Änderungsprüfungen erkennen zwischenzeitliche manuelle Änderungen, schließen aber das sehr kleine verbleibende Zeitfenster zwischen letzter Prüfung und Austausch durch nicht kooperierende Editoren nicht vollständig. Die Backups liegen root-only unter .backups/ im jeweiligen lokalen Konfigurationsverzeichnis.

Die Bibliothek kann unabhängig getestet werden:

```bash
python3 tests/config.py
```

Die Dateisystemtests benötigen root und verwenden ein temporäres Verzeichnis unter /root. Ohne root werden sie übersprungen.


### sync.conf – Dateipflege

Der Dispatcher verwendet für die automatische Pflege von `/etc/server-tools/config/sync.conf` nun die gemeinsame Bibliothek mit der zentralen Vorlage `config/sync.conf`, root:root und Modus 0600. Vorhandene lokale aktive Werte und Kommentare bleiben erhalten; neue Schlüssel werden auskommentiert ergänzt, entfernte aktive Schlüssel gekennzeichnet und Änderungen gesichert. Fehler bei der Dateipflege werden lokal gemeldet und brechen nicht allein deshalb unabhängige Jobs ab.

### sync.conf – Launcher

Der Launcher verwendet die unabhängig installierte Kopie derselben Bibliothek unter `/usr/local/lib/server-tools/config.py` (root:root 0600; Verzeichnis 0700). Erstinstallation, ausdrückliches `launcher-update` und seit der Entscheidung vom 2026-12-21 der Dispatcher-Abgleich installieren bzw. aktualisieren beide Dateien unter Launcher- und Repository-Sperre. Der Standard `automatic_launcher_update=true` kann lokal mit `false` überschrieben werden. Die Dateien werden einzeln atomar ausgetauscht, kompatibler Helper zuerst; Fehler und Backup-Verhalten siehe [Bootstrap](../bootstrap/README.md).

Die drei Sync-Parameter müssen positive ganze Sekunden zwischen 1 und 999999 sein. Die zentrale Datei liefert aktuelle Standards; bei nicht lesbarer zentraler Datei gelten die eingebauten Wiederherstellungsstandards (3600/300/120) mit sichtbarer Fehlerdiagnose. Gültige lokale Overrides gelten auch dann. Ungültige zentrale oder lokale Werte werden nicht stillschweigend ersetzt: automatische Git-Synchronisierung wird ausgesetzt, vorhandene vertrauenswürdige Checkouts können weiterhin unabhängige Jobs dispatchen. Ein normaler manueller Sync meldet einen Fehler. `check-config` prüft die Werte ohne Git-Sync oder Jobstart. `repair-sync` erzwingt explizit einen einmaligen Sync mit Wiederherstellungswerten, ohne lokale Overrides zu ändern oder Sicherheitsprüfungen zu umgehen. Unsichere oder beschädigte nichtleere Checkouts werden weiterhin nicht automatisch gelöscht.

Launcher-Diagnosen werden lokal ausgegeben und bei vorhandenem vertrauenswürdigem Checkout über die vorhandene MQTT-Bibliothek unter dem Service `server-tools-launcher` best-effort veröffentlicht (maximal 10 Sekunden je Meldung). Bei nicht verwendbarem MQTT bleibt das lokale Log.

Tests: `python3 -B tests/config.py`, anschließend auf dem Zielgerät nach explizitem `launcher-update` die Befehle `check-config`, `sync` und bei Bedarf `repair-sync` prüfen.

### Scheduler

Die Gruppen und Job-Overrides werden aus config/jobs.conf abgeleitet und durch lib/config.py gepflegt. Gruppen bleiben standardmäßig deaktiviert. Der dauerhafte Scheduler übernimmt die effektiven Werte aus der gemeinsamen Bibliothek und hält den validierten Plan bis zu einer Metadatenänderung oder der stündlichen Vollprüfung im Speicher; bestehende aktive Freigaben bleiben erhalten. Ungültige bekannte Overrides führen zum Abbruch des Scheduler-Laufs. Die Cron-Auswertung bleibt beim Scheduler.

Für `monitoring` gelten seit Entscheidung 2026-12-18 die Werte `disabled`, `enabled`, `lxc`, `proxmox`. Die zentrale Profilauflösung setzt Jobdefaults vor expliziten lokalen Job-Overrides; die deaktivierte Gruppe bleibt die übergeordnete Sperre. Der alte Gruppenschlüssel `proxmox` entfällt ohne automatische Übertragung; der reguläre Abgleich kennzeichnet ihn gemäß Punkt 4. Siehe [Monitoring](monitoring.md).

Seit der Entscheidung vom 2026-12-26 ermittelt dieselbe Konfigurationsauflösung
den Bedarf an SMART-, Pfad-, Einzelservice- und Mount-Checks anhand der sicher
gelesenen Zielkonfiguration. Ein nachgewiesen leerer Zielbestand deaktiviert
den Job effektiv, auch bei explizitem enabled=true; fehlerhafte Eingaben
gelten nicht als leer. Lokale Gruppen-, Profil- und Deaktivierungsregeln
bleiben wirksam. Die Auflösung liefert die Freigabe und ihren Grund an
Scheduler, Startvalidierung, Inventur und Snapshot. Keine zusätzliche
Konfigurationsdatei oder weitere periodische Bedarfsabfrage. Siehe
[Scheduler](../scheduler/README.md).

### Credential-Dateien

Die bisherige ENV-Synchronisierung verwendet nun lib/config.py. MQTT-Verbraucher lesen effektive Werte über read-credentials; kein source der Credential-Datei. Mehrdeutige Shell-Expansionen und Escape-Syntax werden sowohl beim Lesen als auch beim Abgleich abgelehnt. Bestehende eindeutige Literalwerte bleiben unverändert. Bei lokalen Funktionstests keine Zugangsdaten ausgeben.
