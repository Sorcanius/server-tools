# Arbeitsregeln für KI-Assistenten

- Vor Änderungen README.md, AGENTS.md aus main (soweit vorhanden) und development sowie relevante Dokumentation lesen. Bei abweichenden Regeln gilt die strengere Regel.
- Jede schreibende Aktion erfordert ausdrückliche Zustimmung des Repository-Eigentümers.
- Versionierte Inhalte ausschließlich auf development ändern. Repository und Zielbranch vor jeder Schreiboperation prüfen und development explizit angeben. Bei unklarem Ziel oder fehlender Prüfung abbrechen; niemals implizit den Default-Branch verwenden.
- testing und main sind strikt read-only für KI-Assistenten. Ausschließlich der Eigentümer übernimmt Änderungen von development nach testing und anschließend nach main.
- Keine Branch-Löschungen, Force-Pushes, Änderungen an Schutzregeln oder Merges in testing/main. Pull Requests zur Nutzerfreigabe nur nach ausdrücklicher Zustimmung.
- Nach Änderungen Commit und Zielbranch verifizieren. Änderungen gezielt halten und relevante Tests durchführen; Testergebnisse und Einschränkungen transparent dokumentieren.
- Keine Zugangsdaten, privaten Schlüssel, privaten Infrastrukturinformationen oder Inhalte aus privaten Repositories veröffentlichen. Sicherheits- und Berechtigungsmodell sowie bestehende Konfigurationsstandards beachten.
- Diese Regeln vor dem ersten Schreibzugriff in jedem Chat erneut lesen. Die freigegebene Fassung in main ist verbindlich; strengere Regeln aus development gelten bereits vor Freigabe.

## Produktgrundsätze und Abgrenzung

- server-tools ist öffentliche, generische Software für unabhängige Betreiber. Ein fremder Betreiber muss die Software anhand der Dokumentation verstehen, installieren und in seiner eigenen Umgebung einsetzen können.
- Betreiberautonomie ist ein eigenständiges Entwicklungsziel: zentrale betriebliche Vorgaben sind grundsätzlich sinnvolle Defaults, keine erzwungenen Betriebsentscheidungen. Betreiber müssen ausreichend dokumentierte lokale Konfigurationsmöglichkeiten erhalten, um zentrale Vorgaben bewusst zu überschreiben, Funktionen abzuwählen oder an eigene Anforderungen anzupassen, ohne den versionierten Checkout zu bearbeiten. Gültige lokale Overrides haben Vorrang und bleiben bei Updates erhalten. Fehlende Override-Möglichkeiten sind bei Entwicklung und Review zu berücksichtigen; notwendige Grenzen (Sicherheit, Berechtigungen, stabile Schnittstellenverträge) sind zu begründen und zu dokumentieren.
- Quellcode, generische Architektur, Schnittstellen, Standardkonfigurationen, Softwaretests, Entwicklungsentscheidungen und Software-TODOs gehören in dieses Repository. Konkrete Installationen, gerätespezifische Konfigurationen, betriebliche Aufgaben und allgemeines, nicht implementationsbezogenes Fachwissen gehören nicht hierher.
- Keine privaten oder beruflichen Infrastrukturinformationen, Geheimnisse oder nicht zur Veröffentlichung freigegebenen Inhalte übernehmen. Generische Verbesserungen aus anderen Einsatzumgebungen sind nur bei zulässiger Veröffentlichung aufzunehmen.
- Der Projektkontext allein autorisiert keine Veröffentlichung oder Schreiboperation. Eine ausdrückliche Ablagesperre (Projektpräfix N) ist ausnahmslos zu beachten; Projektpräfix S kennzeichnet Softwareentwicklung, ohne die inhaltliche Zuordnung oder Zustimmungspflicht aufzuheben.
