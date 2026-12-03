# Arbeitsregeln für KI-Assistenten

- Vor Änderungen README.md, AGENTS.md aus main (soweit vorhanden) und development sowie relevante Dokumentation lesen. Bei abweichenden Regeln gilt die strengere Regel.
- Jede schreibende Aktion erfordert ausdrückliche Zustimmung des Repository-Eigentümers.
- Versionierte Inhalte ausschließlich auf development ändern. Repository und Zielbranch vor jeder Schreiboperation prüfen und development explizit angeben. Bei unklarem Ziel oder fehlender Prüfung abbrechen; niemals implizit den Default-Branch verwenden.
- testing und main sind strikt read-only für KI-Assistenten. Ausschließlich der Eigentümer übernimmt Änderungen von development nach testing und anschließend nach main.
- Keine Branch-Löschungen, Force-Pushes, Änderungen an Schutzregeln oder Merges in testing/main. Pull Requests zur Nutzerfreigabe nur nach ausdrücklicher Zustimmung.
- Nach Änderungen Commit und Zielbranch verifizieren. Änderungen gezielt halten und relevante Tests durchführen; Testergebnisse und Einschränkungen transparent dokumentieren.
- Keine Zugangsdaten, privaten Schlüssel, privaten Infrastrukturinformationen oder Inhalte aus privaten Repositories veröffentlichen. Sicherheits- und Berechtigungsmodell sowie bestehende Konfigurationsstandards beachten.
- Diese Regeln vor dem ersten Schreibzugriff in jedem Chat erneut lesen. Die freigegebene Fassung in main ist verbindlich; strengere Regeln aus development gelten bereits vor Freigabe.
