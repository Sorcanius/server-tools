# Dashboard-Performance: abgebrochener Ausgangsbenchmark 2026-12-15

Status: Ausgangsbenchmark, bestätigte Soll-Architektur und Fortschrittsprotokoll der Betreiber-Referenzimplementierung. Schritte 1–4 lokal umgesetzt und gemessen; Schritt 5 vorbereitet. Keine Übernahme der lokalen SQL-Implementierung in den versionierten Installer und keine Release-Freigabe. Quelle: vom Betreiber bereitgestelltes PostgreSQL-NOTICE-Protokoll eines realen Dashboard-Benchmarks; anonymisierte Software-Messwerte ohne Geräte-, Netzwerk- oder Zugangsdaten. Entscheidungsdatum: 2026-12-15 (genaue Uhrzeit unbekannt).

## Kontext und Abgrenzung

- 65 Abfragen vorgesehen, 46 mit Laufzeit abgeschlossen, Abfrage 47 manuell abgebrochen, 48–65 nicht erreicht.
- Historische Testspanne: eine Stunde; Live-Panels und feste rollierende Fenster können abweichen. Gemessen mit EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) laut Fehlerkontext. Die vollständigen Pläne, Cachebedingungen und Datenmengen sind für diesen Lauf nicht dokumentiert.
- Summe der 46 gemeldeten Laufzeiten: 2413.024 s; keine vollständige Wall-Clock-Zeit, keine Laufzeit des abgebrochenen Statements enthalten.
- Die Messung betrifft eine weiterentwickelte Betreiber-Auswertung mit Dashboard-Views und calc_state_periods, nicht die unveränderte versionierte server_tools_eval-Vorschau. Die aktuelle Repository-Implementierung unter database/ ist älter und verwendet gewöhnliche Views. Vor Übernahme von SQL müssen aktueller Entwicklungsstand, tatsächliche Definitionen und Schnittstellen abgeglichen werden. Diese Notiz ergänzt den Entwicklungsbedarf aus database/README.md; sie ersetzt keine bestehende Implementierung.

## Messwerte

Alle Werte in ms, Reihenfolge wie im NOTICE-Protokoll. Panel-Abfragen tragen im Original den Zusatz [A].

| Lauf | Panel-ID | Abfrage | Laufzeit (ms) |
| ---: | ---: | --- | ---: |
| 1 | – | Variable: device | 8.578 |
| 2 | – | Variable: sektor1_modus | 133.951 |
| 3 | 2 | Geräte gesamt | 2.929 |
| 4 | 3 | Online | 5.437 |
| 5 | 4 | Verspätet | 1.901 |
| 6 | 5 | Offline | 2.602 |
| 7 | 6 | Zeitfehler | 2.168 |
| 8 | 7 | Geräteinventar · letzter Heartbeat pro UUID | 2.629 |
| 9 | 8 | Branch-Verteilung | 2.842 |
| 10 | 9 | Betriebssysteme | 2.343 |
| 11 | 10 | Ausgerollte Git-Revisionen | 20.579 |
| 12 | 12 | Heartbeat-Zustandsverlauf je Gerät | 1247953.420 |
| 13 | 13 | Heartbeat-Abstand (Ist) | 34890.198 |
| 14 | 14 | Heartbeat-Abstand / Sollintervall | 28756.382 |
| 15 | 15 | System-Uptime | 4175.669 |
| 16 | 16 | Empfangene Heartbeats je Zeitbucket | 3820.937 |
| 17 | 17 | Erkannte Neustarts / Uptime-Rückgänge | 30198.128 |
| 18 | 18 | Branch- und Commit-Wechsel | 19998.505 |
| 19 | 20 | Letzter Job-Status je Gerät und Service (Live) | 437.518 |
| 20 | 21 | Kritische Ereignisse | 1.116 |
| 21 | 22 | Fehler | 1.095 |
| 22 | 23 | Warnungen | 0.804 |
| 23 | 24 | Wartungsereignisse nach Kategorie | 3.526 |
| 24 | 25 | Warnungen und Fehler · Ereignisdetails | 1.019 |
| 25 | 27 | Datenqualität · UUID und DB-Vertrag | 22449.587 |
| 26 | 29 | Unbekannt | 4.258 |
| 27 | 30 | Identitätsänderungen · Hostname / FQDN / IP / MAC | 19847.769 |
| 28 | 31 | Prüfhinweise · mehrere UUIDs mit gleichem aktuellem FQDN | 42.012 |
| 29 | 33 | Zomboid-Restarts ausgelöst | 2.356 |
| 30 | 34 | Mount-Reparaturen erfolgreich | 1.794 |
| 31 | 35 | Wartung / Reparatur fehlgeschlagen | 2.139 |
| 32 | 36 | Framework-Wiederherstellungen | 1.348 |
| 33 | 37 | Aktionshistorie · letzter dokumentierter Stand je Ereignis | 1.277 |
| 34 | 38 | Geräte mit aktiven Störungen | 4173.498 |
| 35 | 39 | Aktuelle eigene Störungen | 4256.972 |
| 36 | 40 | Proxmox · aktuelle Zielstörungen | 2.503 |
| 37 | 41 | Überwachte Dienste · Soll / Ist | 1.989 |
| 38 | 42 | Konfigurierte Jobs · aktiv und deaktiviert | 5989.506 |
| 39 | 43 | Job-Erwartung · letzte Evidenz und Fristen | 31440.991 |
| 40 | 44 | Job-Ausführungen · Lifecycle | 789.512 |
| 41 | 45 | Störungshistorie · eigene Geräte | 178.902 |
| 42 | 46 | Fehlerhäufigkeit · 24 h / 7 Tage | 79.454 |
| 43 | 47 | Proxmox · Zielstörungshistorie | 125260.776 |
| 44 | 48 | Proxmox · Fehlerhäufigkeit | 146137.488 |
| 45 | 49 | Proxmox · zuletzt beobachtete Objekte | 431801.571 |
| 46 | 50 | Proxmox · beobachtete Platzierungswechsel | 250134.370 |
| 47 | nicht im Log angegeben | Proxmox-Tasks (v_dashboard_pve_tasks) | abgebrochen |
| 48–65 | unbekannt | nicht erreicht | nicht gemessen |

Abbruch: SQLSTATE 57014, canceling statement due to user request; PL/pgSQL inline_code_block, Zeile 124, EXECUTE. Abfrage: v_dashboard_pve_tasks, Filter started_at innerhalb der Teststunde, ORDER BY started_at DESC LIMIT 500. Keine Zeit für dieses Statement ableiten. Die anfängliche NOTICE zu nicht vorhandenem pg_temp ist kein Abbruchgrund.

## Priorisierung

- P0: Panel 12 (Heartbeat-Zustandsverlauf) 1247.953 s. Zustandsintervalle statt wiederholter Suche nach einzelnen Heartbeat-Meldungen. Frühere Definition zeigte Rasterpunkte und LATERAL-Lookups; Ausführungsplan zur Bestätigung erforderlich.
- P0: Proxmox Panels 47–50 zusammen 953.334 s; besonders 49 und 50, zusätzlich abgebrochene Task-Abfrage. Zielstörungen und Häufigkeiten aus vorberechneten Zeiträumen; zuletzt beobachtete Objekte und Platzierungswechsel auf Eignung für stabile Zustands-/Inventarperioden prüfen. Tasks sind einzelne Ereignisse; deduplizierte Task-Evidenz und frühzeitige Zeitfilter prüfen, ohne Teilmeldungen oder Korrekturen zu verlieren.
- P1: Panels 13, 14, 17, 18, 27, 30, 43 (ca. 20–35 s). Zustandswechsel und Konfiguration möglichst aus Zeiträumen; tatsächliche Heartbeat-Abstände und Uptime-Deltas benötigen Einzelmesswerte oder entsprechend vorberechnete Ereignisse. Zeitfilter vor teuren Fensterberechnungen, notwendige Vorgängerwerte am Rand und deterministische Deduplizierung berücksichtigen. Job-Erwartung mit vorberechneten Konfigurations-/Erreichbarkeitsepochen prüfen.
- P2: Panels 15, 16, 38, 39, 42 (ca. 4–6 s); aktuelle Störungen und Job-Konfiguration aus Zeiträumen, Messwerte und Buckets zeitlich begrenzen.
- Panel 10 mit 20.579 ms ist entgegen dem anfänglichen Verdacht kein vorrangiges Laufzeitproblem. Schnelle Abfragen erhalten und auf Regressionen prüfen.

## Bestätigte Architekturentscheidung (2026-12-15; Uhrzeit unbekannt)

Die Zeitraumtabelle `calc_state_periods` ist zunächst die einzige persistente berechnete Datenbasis für Zustände und deren Historie. Diese ausdrückliche Entscheidung konkretisiert die bisherige Vorgabe, möglichst viele Dashboard-Abfragen auf die Zeittabelle umzustellen.

- Alle für die zustandsbezogene Auswertung benötigten Informationen zunächst in der Zeittabelle abbilden, einschließlich Normalzuständen, Konfiguration, Identität, Inventar, Job-Zuständen und Proxmox-Zielzuständen. Fehlende benötigte Attribute zuerst dort ergänzen.
- Jeder fachliche Zustand besitzt einen Gültigkeitsbeginn (`started_at`, von) und ein Gültigkeitsende (`ended_at`, bis). Solange er fortbesteht oder noch kein gültiger Nachfolgezustand vorliegt, bleibt das Ende offen (NULL). Bei einem fachlichen Wechsel wird der vorherige Zeitraum geschlossen und der neue begonnen. Unveränderte Zustände sollen nicht allein durch neue Beobachtungen unnötig aufgeteilt werden; benötigte Evidenz bleibt erhalten.
- Aktuelle Abfragen wählen ausschließlich den letzten relevanten Stand je vollständigem fachlichem Schlüssel: insbesondere Geräte-/Zielidentität, Zustandstyp, Service, Metrik und Target, soweit für den jeweiligen Typ relevant. Zeitliche Gültigkeit und eindeutige Reihenfolge beachten; bei mehreren Kandidaten deterministisch den jüngsten gültigen wählen. Ein geschlossener letzter Zeitraum darf nicht als aktuell gültig ausgegeben werden, wenn seine Gültigkeit bereits beendet ist. Historische Abfragen nutzen Intervallüberlappung.
- Gemeinsame, möglichst schlanke Basis-Views auf der Zeittabelle sind zulässig; sie dienen der Projektion, Filterung und Wiederverwendung einheitlicher SQL-Schnittstellen. Keine erneute umfangreiche Zustandsrekonstruktion bei jedem Dashboard-Aufruf. Bestehende Basis-Views bevorzugt weiterverwenden.
- Keine separate aktuelle Zustandstabelle, zusätzliche persistente Zwischentabelle oder materialisierte View als vorsorgliche Optimierung. Eine separate Zustandstabelle erst erwägen, wenn Messungen nach dem Umbau zeigen, dass die Zeittabelle allein nicht mehr ausreicht. Einführung erst nach einer neuen Entscheidung des Eigentümers.
- Rohdaten bleiben unveränderte Primärquelle für den inkrementellen Berechnungsjob und tatsächlich benötigte Originalmessreihen/Einzelereignisse. Berechnete Zustandsinformationen zunächst in der Zeittabelle ablegen; keine zweite Zustandsablage. Bei echten Einzelmessungen und Ereignissen keine künstlichen Zustandswechsel erfinden.
- **Live-Ergänzung (bestätigt am 2026-12-15; Uhrzeit unbekannt):** Jede zustandsbezogene aktuelle oder historische Dashboard-Abfrage ergänzt bei Bedarf den noch nicht verarbeiteten Zeitraum vom jeweils relevanten, gültigen `refresh_cursor` bis zum Abfragezeitpunkt bzw. Ende des abgefragten Zeitfensters aus den Rohdaten. Vorberechnete Historie nicht erneut auswerten. Notwendige Anker aus der Zeittabelle und Grenzwerte einbeziehen; Übergang lückenlos und dedupliziert halten. Neue Geräte, Konfigurationswechsel und rein zeitabhängige Übergänge berücksichtigen. Verspätete Meldungen mit Ereigniszeit vor dem Cursor erfordern die überlappende Delta-Verarbeitung; deren unmittelbare Sichtbarkeit ist nicht generell garantiert. Ungültige Cursor oder unvollständige Initialisierung ausdrücklich behandeln, keine stillschweigende Vollständigkeitsbehauptung.
- Fehlende/ungültige Meldungen nicht als Normalzustand interpretieren. Ausbleibende Heartbeats und zeitabhängige Job-Fristen auch ohne neue Meldung korrekt berücksichtigen. Bestehende Dashboard-Verträge, Beobachter-/Zielidentität, Gültigkeitsregeln und Konfigurationswechsel bewahren. Keine willkürliche Verkürzung der Historie oder neue erfundene Zustände.

Diese Entscheidung ist ein bestätigter Soll-Stand. Der nachstehende Fortschritt dokumentiert die lokal bestätigte Teilumsetzung, nicht die Freigabe. Die ältere versionierte SQL-Vorschau unter database/ bleibt bis zur gezielten Migration unverändert.

## Verbindliche Umsetzungsreihenfolge (2026-12-15)

Die Abhängigkeitsanalyse dient dazu, gemeinsame Datenzugriffe vor einzelnen Panels zu optimieren. Vor dem Umbau je Bereich tatsächliche Definitionen, Zustandstypen, Schlüssel, Zeitspalten, Indizes, Vollständigkeit und Aktualität der Zeittabelle mit dem versionierten Stand abgleichen. Je Schritt fachliche Ergebnisgleichheit und Laufzeit kontrollieren.

| Reihenfolge | Bereich | Maßnahme |
| ---: | --- | --- |
| 1 | Gemeinsame Availability-Basis | Erreichbarkeit aus `availability` beziehen; `v_device_reachability` und abhängige Geräteübersicht auf schlanke Zugriffe auf die Zeittabelle umstellen. |
| 2 | Heartbeat-Zustandsverlauf | `f_dashboard_heartbeat_state` (Panel 12) auf Gültigkeitsintervalle umstellen; Zeitgrenzen, Gerätefilter, normale Phasen, Karenzzeit, Offline ohne neue Meldung und Aktualisierungsrückstand prüfen. |
| 3 | Git- und Identitätswechsel | Identitätszeiträume (`identity`) für Panels 18 und 30 nutzen. |
| 4 | Gemeinsame Proxmox-Störungshistorie | `pve_fault` als Basis für aktuelle Zielstörungen, Historie und Fehlerhäufigkeit (Panels 40, 47, 48); Severity, Zielschlüssel und Wiederherstellung korrekt erhalten. |
| 5 | Proxmox-Inventar und Platzierung | `pve_object` für jüngsten Objektstand und Platzierungswechsel (Panels 49, 50); fehlende benötigte Zustandsattribute in der Zeittabelle ergänzen. |
| 6 | Job-Zustände und deren Speicherung | Konfiguration, Ausführungen, Meldefristen und technische Zustände aus der Zeittabelle lesen; unnötige Aufteilung fachlich unveränderter `job_reporting`-Zeiträume gesondert untersuchen und reduzieren, ohne benötigte Evidenz/Fristen zu verlieren. |
| 7 | Verbleibende Rohdatenabfragen | Unter anderem Heartbeat-Abstände, Uptime, Zählwerte und Proxmox-Tasks effizient auswerten; Zeitfilter früh anwenden, erforderliche Vorgänger und Deduplizierung erhalten. Zustandsanteile zuerst in die Zeittabelle verlagern. |
| 8 | Nicht mehr benötigte Subviews | Abhängigkeiten erneut prüfen und redundante Logik identifizieren; keine Entfernung ohne Prüfung der Verbraucher und Schnittstellen. |
| 9 | Vollständiger Vergleichsbenchmark | Gleiche Testspanne und vergleichbare Bedingungen; verbleibende Abfragen 47–65 vervollständigen. Prüfen, ob die Zeittabelle allein ausreicht; erst bei nachgewiesenem Bedarf über separate Zustandstabelle entscheiden. |

## Abnahme und Benchmark-Verfahren

- Einzelne Abfragen oder kleine Gruppen mit begrenzter Laufzeit und unabhängig dauerhaft gesicherten Ergebnissen; Abbrüche als solche markieren. Keine unkontrollierten parallelen Vollbenchmarks auf der produktiven Datenbank. Datenaufnahme und Aktualisierungsrückstand parallel beobachten.
- Pläne zunächst mit EXPLAIN ohne ANALYZE, anschließend kontrolliert ANALYZE/BUFFERS prüfen. Ergebnisgleichheit, Laufzeit, Aktualisierungsaufwand und schnelle Panels als Regressionen prüfen. Keine pauschalen Indexänderungen ohne Planbefund.
- Bestätigte Einzelmessungen siehe Fortschrittsprotokoll unten. Ein vollständiger Wiederholungsbenchmark und allgemeine Laufzeitziele stehen noch aus. Die Reihenfolge und der Verzicht auf eine separate Zustandstabelle bleiben gültig.


## Fortschritt der Referenzimplementierung (2026-12-15)

Die nachfolgenden Ergebnisse stammen aus vom Betreiber bestätigten COMMIT-Meldungen und EXPLAIN-Exporten. Sie dokumentieren die lokal getestete Empfänger-Auswertung, nicht die ältere versionierte `server_tools_eval`-Implementierung. Die Originalmesswerte des Ausgangsbenchmarks bleiben unverändert.

### Status in verbindlicher Reihenfolge

| Schritt | Status | Nachweis / Restaufgabe |
| ---: | --- | --- |
| 1 | Lokal umgesetzt, gemessen | Gemeinsame Availability-Basis; regulären Delta-Refresh nach sämtlichen Änderungen noch ausdrücklich kontrollieren. |
| 2 | Lokal umgesetzt, gemessen | Heartbeat-Verlauf, Panel 12; geänderte fachliche Semantik durch Konfigurationskarenz. |
| 3 | Lokal umgesetzt, gemessen | Git-/Identitätswechsel, Panels 18 und 30; Panel 18 in Grafana bestätigt. |
| 4 | Lokal umgesetzt, gemessen | PVE-Störungshistorie und Häufigkeit, Panels 47 und 48; vollständiger historischer Alt-/Neu-Vergleich weiterhin offen. |
| 5 | In Arbeit | PVE-Objektdetails-Patch vorbereitet, Ausführung und Backfill nicht bestätigt. Panels 49 und 50 noch nicht umgestellt. |
| 6 | Offen | Job-Zustände, Meldefristen und unnötige Periodenaufteilung. |
| 7 | Offen | Einzelmesswerte, verbleibende Rohdatenabfragen einschließlich PVE-Tasks. |
| 8 | Offen | Redundante Subviews erst nach erneuter Abhängigkeitsprüfung entfernen. |
| 9 | Offen | Vollständiger Vergleichsbenchmark aller 65 Abfragen, Regressionen und Refresh-Aufwand. |

### 1. Availability-Basis

- Beide Refresh-Funktionen `f_refresh_state_periods` und `f_refresh_state_periods_delta` um `heartbeat_observation` ergänzt: Service heartbeat, Metrik reported_interval, Target leer. Gemeldetes Intervall in state_value, tatsächlicher letzter gültiger Heartbeat in last_observed_at; unverändertes Intervall verlängert die Beobachtung ohne neue Periode. Errechneter Offline-Zeitpunkt bleibt davon getrennt. Inkrementelle Initialisierung erfolgreich, keine vollständige historische Rekonstruktion des gemeldeten Intervalls bestätigt.
- `v_device_reachability` verwendet Heartbeat-Evidenz, Identität und Konfigurationssnapshot aus der Zeittabelle plus neue gültige Heartbeat-/Konfigurationsmeldungen seit dem Delta-Cursor. Fristen werden auch bei fehlender neuer Meldung bis jetzt berechnet. Alt-/Neu-Vergleich aller beobachteten Geräte ohne Abweichung, transaktionaler Austausch bestätigt (142 ms Patch-Ausführung, nicht die Abfragelaufzeit).
- Bei ungültigem Cursor enthält diese View noch einen historischen Rückfallpfad; bei gültigem Cursor zeigen die Pläne dessen Nichtausführung. Diese Ausnahme später auf konsistente Fehler-/Fallback-Politik prüfen. `v_dashboard_devices` profitiert vom zentralen Zugriff.
- SQL_ASCII: Funktionsprüfsummen serverseitig ermitteln, Ersetzung ASCII-only durchführen; UTF-8-Hash des exportierten Textes kann abweichen. Patch mit Advisory Lock und Transaktion schützen, bei aktivem Refresh nicht erzwingen. TimescaleDB-Fehler XX000 "unsupported subplan type for SkipScan: Result" im ersten View-Patch durch Materialisierung des begrenzten Rohdatenfensters vor DISTINCT ON sowie GROUP BY/MAX in der Legacy-Auswahl umgangen. Keine globale Deaktivierung von SkipScan erforderlich.

### 2. Heartbeat-Verlauf

- `f_dashboard_heartbeat_state(timestamptz,timestamptz,text[])` mit unveränderter Rückgabeschnittstelle time, metric, status auf `availability`-Perioden umgestellt. Vor Cursor gespeicherte Intervalle, ab Cursor begrenzte Heartbeat-/Konfigurationsereignisse plus Anker. Bestehende Gerätefilter und Zeitraster erhalten; fehlende historische Evidenz bleibt unbekannt. Ungültiger Cursor löst einen Fehler aus statt Vollscan.
- Statuscodes 0 unbekannt, 1 online, 2 verspätet, 3 offline. Neue Logik berücksichtigt konfigurierte Karenzzeiten, anders als die bisherige nur auf gemeldetem Intervall basierende Verlaufsfunktion; deshalb ist vollständige numerische Gleichheit mit der alten Funktion kein Abnahmekriterium. Fachliche Grenzfälle gezielt prüfen.
- Lokaler Patch erfolgreich, 2410 eindeutige Zustandszeitpunkte im Test. Vergleichsbenchmark für die ursprüngliche Stunde: 27.107 ms Ausführungszeit. SQL-Dateien vollständig ausführen (abgeschnittene Dollar-Quotes verursachen 42601); mehrdeutige PL/pgSQL-Rückgabespalten qualifizieren.

### 3. Git- und Identitätswechsel

- Neue gemeinsame `v_dashboard_identity_transitions` aus identity-Perioden und Heartbeat-Differenz seit Cursor; daraus `v_dashboard_revision_changes` und bestehende `v_dashboard_identity_changes`. Relevante Metriken git_branch, git_commit, hostname, fqdn, ip, mac. Leere Beobachtungen entsprechend der bestehenden Periodenlogik nicht als Wechsel werten.
- `v_dashboard_heartbeat_changes` bleibt für Heartbeat-Abstände und Uptime unverändert. Panel 30 benötigt keine Grafana-SQL-Änderung. Panel 18 auf v_dashboard_revision_changes umgestellt; Spalten time, fqdn, previous_git_branch, git_branch, previous_git_commit, git_commit; Zeitfilter und Gerätefilter erhalten, Format Table.
- Grafana-DB-Rolle benötigt SELECT auf neue Views entsprechend Least Privilege. Dashboard-Variable device ist im Dashboard verfügbar, nicht automatisch in Explore oder pgAdmin. Erfolgreicher Test im Dashboard bestätigt. Vergleichsstunde: fünf Git-Wechsel, keine sonstigen Identitätswechsel. Tatsächlicher Wechsel innerhalb des Live-Deltas im Test nicht beobachtet; Grenzfall noch testen.
- Bei ungültigem Cursor liefern die neuen Views keine Ergebnisse; kein Vollscan. Konsistente Kennzeichnung fehlender Daten später prüfen.

### 4. PVE-Störungen

- Ausschließlich zentrale `v_pve_fault_history` ersetzt: gespeicherte pve_fault-Zeiträume und begrenzte neue Rohdatenpunkte werden zusammengeführt. Zusammenhängende Störung bis zur ersten gültigen Normalmeldung als eine Episode, Severity-Eskalation nicht als neue Episode. Zielidentität, Peak-Severity und Fehlerhäufigkeit erhalten.
- `v_pve_fault_frequency` und Dashboard-Views profitieren indirekt. Panel 40 (bereits schnelle aktuelle Störungen) unverändert; Panels 47 und 48 ohne Grafana-Änderungen. Lokaler transaktionaler Patch erfolgreich, aktueller Störungsvergleich ohne Abweichung; historische Ergebnisgleichheit mit vollständiger Legacy-Rohdatenrekonstruktion nicht nachgewiesen.
- Bei ungültigem Cursor keine Ergebnisse statt Vollscan. Sequenzieller Scan der Zeittabelle derzeit akzeptabel; zusätzlichen Index mit führendem state_type erst bei nachgewiesenem Bedarf prüfen.

### 5. PVE-Inventar und Platzierung: nächster Arbeitspunkt

- Bestehende pve_object-Zeiträume decken Name, Node/Platzierung, Status und weitere vorhandene Zustände ab, nicht jedoch alle für vollständige Objektübersicht und Gastidentität benötigten Informationen. Gasttyp und UID aus Rohdaten vorhanden. Platzierungswechsel müssen zwischen tatsächlicher Migration und Wiederverwendung einer VMID unterscheiden. Beobachter-/Zielidentität, widersprüchliche gleichzeitige Meldungen und Teilberichte berücksichtigen.
- Vorbereiteter Patch `pve-05a-objektdetails-refresh.sql` (lokaler Entwurf, noch nicht ausgeführt): innerhalb der Zeittabelle guest.placement als stabiler Von/Bis-Zustand mit Node, Typ und UID; guest.snapshot, node.snapshot, storage.snapshot, ha-service.snapshot, osd.snapshot für die letzte vollständige Objektbeobachtung einschließlich Beobachter, Ereignis-ID und JSON. Fortlaufende Messwertänderungen in Snapshots nicht als neue historische Zustandsperiode interpretieren. Die eigentliche Messwerthistorie bleibt in Rohdaten. Historische stabile Zusatzattribute bei Bedarf separat innerhalb derselben Tabelle abbilden.
- Entwurf installiert `f_refresh_pve_object_details(p_minutes integer DEFAULT 30, p_automatic boolean DEFAULT false)`, nutzt eigenen refresh_cursor (internal / pve_object_detail) innerhalb der Zeittabelle, ergänzt beide regulären Refresh-Funktionen und schützt neue Detailzeilen vor generischem Neuaufbau. Kein Backfill und keine Dashboard-View-Änderung in der Installationstransaktion. Die Definitionen sind an den aktuellen lokalen Funktionsstand und SQL_ASCII-Prüfsummen gebunden; nicht ungeprüft als allgemeine Migration ausführen.
- **Fortsetzung:** Zuerst bestätigen, ob der Patch erfolgreich installiert wurde. Falls noch nicht, vor Ausführung aktuellen Funktionsstand, Sperren und Prüfsummen kontrollieren. Danach kontrollierte historische Erstbefüllung (30-Minuten-Abschnitte, initial 30 s statement_timeout):
  ```sql
  BEGIN ISOLATION LEVEL REPEATABLE READ;
  SET LOCAL statement_timeout = '30s';
  SELECT servertoolsdb.f_refresh_pve_object_details(30);
  COMMIT;
  ```
  Laufzeit und Fortschritt prüfen, Abschnittsgröße erst anhand der Ergebnisse erhöhen. Bei Fehler ROLLBACK; keinen Cursor manuell vorsetzen. Nach vollständiger Aufholung Detail-Cursor, reguläre Weiterführung, Wiederanlauf/Überlappung und aktuelle/ historische Ergebnisqualität prüfen. Anschließend erst v_pve_latest_objects / v_pve_guest_placement_changes bzw. ihre Dashboard-Verbraucher auf Zeittabelle plus Rohdatendifferenz umstellen und Panels 49/50 messen. Keine separate persistente Tabelle.
- Baseline 49: 431801.571 ms; 50: 250134.370 ms. Nachher-Werte fehlen.

### Bestätigte Nachmessungen

Ausführungs- und Planungszeiten aus EXPLAIN (ANALYZE, BUFFERS), ms. Die historischen Nachmessungen verwenden dieselbe ursprüngliche Stunde (18:30:13.654328 bis 19:30:13.654328 UTC am 2026-12-15), die Fehlerhäufigkeit ihr rollierendes Fenster. Einige Nachmessungen sind View-Tests mit SELECT *, nicht exakt dieselbe Spaltenprojektion/Sortierung des ursprünglichen Panels; daher indikative Einzelvergleiche und kein Ersatz für vollständigen identischen Dashboard-Benchmark.

| Panel / View | Ausgangswert ms | Ausführung neu ms | Planung neu ms |
| --- | ---: | ---: | ---: |
| v_device_reachability | nicht separat gemessen | 1.938 | 5.372 |
| v_dashboard_devices | nicht separat gemessen | 3.231 | 18.964 |
| 12 Heartbeat-Verlauf | 1247953.420 | 27.107 | 0.105 |
| 18 Git-Wechsel | 19998.505 | 47.468 | 12.335 |
| 30 Identitätswechsel | 19847.769 | 221.750 | 1.704 |
| 47 PVE-Zielstörungshistorie | 125260.776 | 32.093 | 5.534 |
| 48 PVE-Fehlerhäufigkeit | 146137.488 | 34.684 | 5.719 |
| Summe der fünf Panel-Nachmessungen | 1559197.958 | 363.102 | 25.397 |

Summe der gemessenen Ausführungszeiten dieser fünf Panel-Vergleiche: rund 25 min 59 s auf 0.363 s. Kein allgemeines SLA; gesamte Dashboard-Performance, weitere Zeitfenster, Last bei Rückstand, verspätete Meldungen, Cursor-Ausfälle und regulärer Refresh müssen weiter geprüft werden.

### Übernahme in die versionierte Software

Die lokale SQL-Auswertung und die ursprünglichen Operator-Patches sind nicht in den generischen Installer integriert. Vor der späteren Übernahme müssen die aktuelle vollständige Empfänger-DDL, SQL-Funktionen, Views, Tests, Rechte und Migrationspfade mit dem Repository-Stand abgeglichen und bereinigt werden. Lokale Prüfsummen-Patches sind kein portables Installationsskript. Keine privaten Gerätedaten, Rohdatenexporte oder lokalen Infrastrukturdetails in das öffentliche Repository aufnehmen. Diese Fortschrittsaktualisierung ist ausschließlich Dokumentation; keine neuen SQL-Änderungen oder DB-Tests durch den Repository-Commit.
