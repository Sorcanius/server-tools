# Dashboard-Performance: abgebrochener Ausgangsbenchmark 2026-12-15

Status: Entwicklungsbefund und bestätigte Soll-Richtung, keine implementierte oder freigegebene Änderung. Quelle: vom Betreiber bereitgestelltes PostgreSQL-NOTICE-Protokoll eines realen Dashboard-Benchmarks; anonymisierte Software-Messwerte ohne Geräte-, Netzwerk- oder Zugangsdaten. Entscheidungsdatum: 2026-12-15 (genaue Uhrzeit unbekannt).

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

## Bestätigte Soll-Richtung (2026-12-15)

Möglichst alle zustandsbezogenen Dashboard-Abfragen auf die bestehende Zeitraumtabelle calc_state_periods umstellen. Keine zusätzliche Zwischentabelle, solange diese ausreicht. Rohdaten bleiben Quelle und werden für tatsächlich benötigte Einzelmesswerte/Ereignisse oder die inkrementelle Berechnung genutzt. Normale Zustände mitführen; aktueller Zustand aus geeigneten offenen Zeiträumen, Historie über Intervallüberlappung. Fehlende/ungültige Meldungen nicht als Normalzustand interpretieren. Ausbleibende Heartbeats und zeitabhängige Job-Fristen auch ohne neue Meldung korrekt berücksichtigen. Bestehende Dashboard-Verträge, Beobachter-/Zielidentität, Gültigkeitsregeln und Konfigurationswechsel bewahren. Keine willkürliche Verkürzung der Historie oder neue erfundene Zustände. Diese Soll-Entscheidung ist noch nicht implementiert.

## Nächste Schritte und Abnahme

1. Tatsächliche Struktur, Schlüssel, Zeitspalten, Indizes, Zustandstypen, Aktualisierung und Vollständigkeit von calc_state_periods sowie die Abhängigkeiten der betroffenen Dashboard-Views/Funktionen gesammelt prüfen. Mit versionierter Auswertung und bestehender Dokumentation abgleichen.
2. Panel 12 zuerst isoliert umbauen und gegen alte Ergebnisse testen (Zeitgrenzen, Zustandswechsel, Offline ohne neue Meldung, Gerätefilter, normale Phasen). Danach Proxmox-Block nach gemeinsamer Ursache gruppieren; keine pauschalen Indexänderungen ohne Planbefund.
3. Übrige langsame Abfragen nach gemeinsamen Quellen gruppieren; Datenbasis für Einzelmesswerte nur bei Bedarf ergänzen. Fachliche Semantik und vollständige Historie beibehalten.
4. Benchmark robust wiederaufnehmen: einzelne Abfragen/kleine Gruppen mit begrenzter Laufzeit und unabhängig dauerhaft gesicherten Ergebnissen; Abbrüche als solche markieren. Vergleich mit gleicher Testspanne und vergleichbaren Bedingungen. Keine unkontrollierten parallelen Vollbenchmarks auf der produktiven Datenbank. Datenaufnahme und Aktualisierungsrückstand parallel beobachten.
5. Pläne (zunächst EXPLAIN ohne ANALYZE, dann kontrolliert ANALYZE/BUFFERS), Ergebnisgleichheit, Laufzeit, Aktualisierungsaufwand und schnelle Panels als Regressionen prüfen. Danach verbleibende Abfragen 47–65 vervollständigen. Es gibt noch keine bestätigten Performance-Verbesserungen oder Laufzeitziele.

Keine produktive DDL, keine SQL-Codeänderung und keine Tests im Rahmen dieser Dokumentation.
