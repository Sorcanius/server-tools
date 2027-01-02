# Arbeitsregeln für KI-Assistenten

- Vor Änderungen README.md, AGENTS.md aus main (soweit vorhanden) und development sowie relevante Dokumentation lesen. Bei abweichenden Regeln gilt die strengere Regel.
- Jede schreibende Aktion erfordert ausdrückliche Zustimmung des Repository-Eigentümers.
- Codex-Läufe und zusätzliche Agenten nur nach vorheriger, ausdrücklicher Freigabe des Eigentümers für den jeweiligen Einsatz starten oder beauftragen. Ein bestehender Auftrag, ein Repository-Eintrag oder eine Übergabe ist keine pauschale Freigabe für weitere Agenten.
- Versionierte Inhalte ausschließlich auf development ändern. Repository und Zielbranch vor jeder Schreiboperation prüfen und development explizit angeben. Bei unklarem Ziel oder fehlender Prüfung abbrechen; niemals implizit den Default-Branch verwenden.
- testing und main sind strikt read-only für KI-Assistenten. Ausschließlich der Eigentümer übernimmt Änderungen von development nach testing und anschließend nach main.
- Keine Branch-Löschungen, Force-Pushes, Änderungen an Schutzregeln oder Merges in testing/main. Pull Requests zur Nutzerfreigabe nur nach ausdrücklicher Zustimmung.
- Nach Änderungen Commit und Zielbranch verifizieren. Änderungen gezielt halten und relevante Tests durchführen; Testergebnisse und Einschränkungen transparent dokumentieren.
- Nur zur öffentlichen Verbreitung freigegebene, generische Inhalte ohne Zugangsdaten oder private Schlüssel veröffentlichen. Sicherheits- und Berechtigungsmodell sowie bestehende Konfigurationsstandards beachten.
- Diese Regeln vor dem ersten Schreibzugriff in jedem Chat erneut lesen. Die freigegebene Fassung in main ist verbindlich; strengere Regeln aus development gelten bereits vor Freigabe.

## Produktgrundsätze und Abgrenzung (2026-12-17)

Server-Tools enthält ausschließlich Informationen über die eigene Software, deren Installation, Konfiguration, Betrieb, Qualitätssicherung und Repository-Verwaltung sowie die dafür erforderlichen generischen technischen Abhängigkeiten und Schnittstellen. Alle Inhalte sind eigenständig, allgemein verständlich und unabhängig von einer konkreten Einsatzumgebung zu formulieren. Dieser Grundsatz gilt für sämtliche Dateien, einschließlich AGENTS.md, Dokumentationen, Quellcode und Kommentaren.

Zulässige Inhalte:

1. Generische ausführbare Software und Bibliotheken für Zielgeräte, einschließlich optionaler lokaler Diagnose-, Wartungs- und Reparaturwerkzeuge.
2. Generische Konfigurationen, Vorlagen, Defaults, Parameterdefinitionen und lokale Overrides.
3. Installation, Einrichtung, Aktualisierung und Deinstallation, einschließlich Bootstrap, Launcher, Dispatcher, Synchronisation, Abhängigkeiten, Berechtigungen, Cron, systemd und technischen Migrationsanleitungen.
4. Technische Dokumentation der bestehenden Software, ihrer Architektur, Abläufe, Voraussetzungen, Konfiguration, Einschränkungen und allgemeinen Fehlerbehebung.
5. Eigene Schnittstellen, Nachrichtenformate, Felddefinitionen, Datentypen, Versionen, Kompatibilitätsregeln und generische API-Anforderungen. Die Beschreibung endet an der jeweiligen Schnittstelle.
6. Generische automatisierte Softwaretests, synthetische Testdaten und CI-Workflows zur Qualitätssicherung.
7. Repository-Verwaltungsdateien, insbesondere AGENTS.md, .gitignore, .gitattributes, .editorconfig und Lizenzinformationen.

Die Punkte 8 und 9 der Abgrenzung ergeben sich aus dieser abschließenden Positivliste: Dokumentation beschreibt die bestehende Software und ihre eigenen Schnittstellen, nicht zukünftige Entwicklungen, konkrete Einsatzumgebungen oder die Verwendung ausgegebener Daten jenseits der Schnittstelle.

- Betreiberautonomie ist ein eigenständiges Entwicklungsziel: zentrale betriebliche Vorgaben sind grundsätzlich sinnvolle Defaults, keine erzwungenen Betriebsentscheidungen. Betreiber müssen ausreichend dokumentierte lokale Konfigurationsmöglichkeiten erhalten, um zentrale Vorgaben bewusst zu überschreiben, Funktionen abzuwählen oder an eigene Anforderungen anzupassen, ohne den versionierten Checkout zu bearbeiten. Gültige lokale Overrides haben Vorrang und bleiben bei Updates erhalten. Fehlende Override-Möglichkeiten sind bei Entwicklung und Review zu berücksichtigen; notwendige Grenzen (Sicherheit, Berechtigungen, stabile Schnittstellenverträge) sind zu begründen und zu dokumentieren.
- Vor jeder Aufnahme oder Änderung die Zugehörigkeit zur Positivliste prüfen. Bestehende abweichende Inhalte nur im Rahmen ausdrücklich autorisierter Bereinigungen ändern.
- Veröffentlichung und Schreiboperationen erfordern die jeweils geltende Autorisierung; Datenschutz und Vertraulichkeit bleiben verbindlich.

## Aktualität, Entscheidungszeitpunkte und Konfliktschutz (2026-12-10)

- Ziel ist der jüngste fachlich bestätigte und weiterhin gültige Anforderungs- und Entscheidungsstand, nicht die zuletzt importierte Gesprächsversion. Vor Änderungen betroffene Entscheidungen, Anforderungen, Architektur, Dokumentation und Implementierungsstand in development sowie relevante freigegebene Fassungen prüfen. Soll-Entscheidungen von tatsächlich implementiertem und freigegebenem Verhalten unterscheiden.
- Bei neuen oder geänderten relevanten Entwicklungsentscheidungen den tatsächlichen Entscheidungszeitpunkt unmittelbar in der zuständigen Dokumentation festhalten: ISO-Datum YYYY-MM-DD, bei belegter Uhrzeit ISO-8601 mit Zeitzonenoffset oder UTC. Fehlende Angaben als unbekannt kennzeichnen; keine Genauigkeit erfinden. Gesprächs-, Import- und Commit-Zeitpunkte sind nicht automatisch Entscheidungszeitpunkte.
- Nachweislich neuere, bestätigte und einschlägige Entscheidungen ersetzen widersprechende ältere Anforderungen im Rahmen ausdrücklich autorisierter Änderungen auf development. Nachweislich ältere Entscheidungen dürfen neuere nicht überschreiben, auch wenn sie später importiert werden. Ältere Ergänzungen nur übernehmen, wenn ihre fortbestehende Gültigkeit hinreichend belegt ist und sie nicht widersprechen.
- Bei einem Widerspruch mit unbekannter Reihenfolge (auch bei gleichem Datum ohne belegbare Reihenfolge), unklarer Gültigkeit oder unklarer Autorität den dokumentierten Stand unverändert lassen und den Konflikt dem Eigentümer zur Klärung vorlegen. Eine ausdrücklich aktuelle Bestätigung des Eigentümers kann die Reihenfolge klären. Nicht allein anhand von Commit-Datum, Importreihenfolge oder Branch-Zugehörigkeit entscheiden.
- Bestehende undatierte Entscheidungen genießen Bestandsschutz gegen unklare oder ältere Importe; dies ist keine Garantie ihrer sachlichen Aktualität. Keine rückwirkende Massendatierung; fehlende Zeitstempel bei regulärer Bearbeitung nur anhand belegter Quellen ergänzen.
- Abgelöste Anforderungen im aktuellen Dokumentationsstand ersetzen und die ersetzte Aussage sowie den Änderungsgrund in der Dokumentation oder einem aussagekräftigen Commit nachvollziehbar halten. Git bewahrt die Änderungshistorie; keine parallelen widersprüchlichen aktuellen Fassungen. Eine neue dokumentierte Entscheidung ist kein Nachweis ihrer Implementierung, Tests oder Freigabe.
- Die inhaltliche Konfliktprüfung vor dem Schreiben ist verbindlich. Eine spätere automatisierte Prüfung datierter Entscheidungen auf Rückdatierung kann ergänzen, ersetzt aber nicht die inhaltliche Prüfung. Zustimmungs-, Branch-, Freigabe-, Sicherheits- und Veröffentlichungsvorgaben bleiben uneingeschränkt gültig.

## Pflege des produktiven SQL-Ist-Stands (2027-01-02)

- Nach jeder bestätigten produktiven SQL-Änderung (einschließlich Hotfix, Rückbau und manuell ausgeführter Migration) ist der tatsächliche aktuelle Datenbankstand zeitnah im dafür vorgesehenen privaten Knowledge-Repository auf `development` nachzuführen. Die Nachpflege gehört zum Abschluss der jeweiligen Änderung und darf nicht erst bei einer späteren Gesamtabnahme erfolgen.
- Betroffene SQL-Definitionen und relevante Kataloginformationen konsistent aktualisieren: Tabellen und Spalten, Constraints und Indizes, Views, Funktionen und Prozeduren, Abhängigkeiten sowie gegebenenfalls Erweiterungen und geplante Datenbankjobs. Soweit verfügbar, Definitionen, Prüfsummen, Änderungsdatum und Nachweis der produktiven Übernahme dokumentieren. Unveränderte oder nicht erneut verifizierte Bereiche nicht als neu geprüft ausgeben.
- Entwürfe, Teststände und produktiv bestätigte Definitionen klar unterscheiden. Ein Commit, ein erfolgreicher CI-Test oder ein vorbereitetes SQL-Skript ist kein Nachweis der produktiven Übernahme. Fehlt eine ausreichende Bestätigung oder ein aktueller Definitionsexport, gezielt eine lesende Prüfung anfordern und die Nachpflege bis zur Klärung als offen kennzeichnen. Keine produktiven Datenbankänderungen aus dieser Arbeitsanweisung ableiten.
- Konkrete Datenbankdefinitionen und betriebliche Metadaten verbleiben ausschließlich im privaten Knowledge-Repository; im öffentlichen Server-Tools-Repository werden keine privaten SQL- oder Infrastrukturinformationen, Rohdaten oder Zugangsdaten veröffentlicht. Die bestehende Schnittstellenabgrenzung und alle Branch-, Freigabe- und Datenschutzregeln bleiben unverändert.
