# bootstrap

## Erstinstallation (Debian, Raspberry Pi OS, Proxmox/LXC)

Bei einem öffentlichen Repository als root ausführen:

```bash
apt-get update && apt-get install -y curl ca-certificates
umask 077
curl --proto '=https' -fsS https://raw.githubusercontent.com/Sorcanius/server-tools/main/bootstrap/manage-server-tools.sh -o /root/manage-server-tools.sh
bash /root/manage-server-tools.sh install
```

Bei einem privaten Repository [manage-server-tools.sh](https://github.com/Sorcanius/server-tools/blob/main/bootstrap/manage-server-tools.sh) im angemeldeten Browser als Raw-Datei herunterladen, auf das Zielgerät nach /root/manage-server-tools.sh übertragen und als root mit dem letzten Befehl starten.

Der Installer prüft anonymen HTTPS-Zugriff. Ist er möglich, stehen HTTPS (Standard, ohne Credentials) und SSH zur Auswahl. Andernfalls kann SSH eingerichtet werden; ein fehlgeschlagener HTTPS-Test beweist nicht, dass das Repository privat ist.

Für SSH den angezeigten öffentlichen Schlüssel unter [Settings → Deploy keys](https://github.com/Sorcanius/server-tools/settings/keys) hinzufügen, Gerätenamen als Titel verwenden, **Allow write access deaktiviert lassen** und im Terminal Enter drücken.

Der Modus steht lokal unter /etc/server-tools/config/github.conf. Ein Wechsel erfolgt ausschließlich ausdrücklich:

```bash
sudo /opt/server-tools/bootstrap/manage-server-tools.sh auth ssh
sudo /opt/server-tools/bootstrap/manage-server-tools.sh auth https
```

SSH funktioniert für Public und Private. HTTPS funktioniert nur bei anonym erreichbarem Repository. Bei einem Wechsel zu Private müssen HTTPS-Clients vorher auf SSH umgestellt werden. Es gibt keinen automatischen Fallback bei Authentifizierungsfehlern.

Der private Schlüssel liegt unter /etc/server-tools/credentials/github.key (root:root, 600). Nur github.key.pub an GitHub übertragen. Der GitHub-Hostschlüssel wird fest hinterlegt; unbekannte oder geänderte Hostschlüssel werden nicht akzeptiert. Bei legitimer Rotation muss github_known_hosts nach Prüfung lokal aktualisiert werden.

Die Installation richtet Grundpakete, Systembenutzer, Verzeichnisse, Checkout, Launcher und die systemd-Ausführungsinfrastruktur ein.

MQTT-Zugangsdaten anschließend lokal bearbeiten:

```bash
nano /etc/server-tools/credentials/mqtt.env
```

Status und manueller Sync:

```bash
bash /opt/server-tools/bootstrap/manage-server-tools.sh status
bash /opt/server-tools/bootstrap/manage-server-tools.sh sync
bash /opt/server-tools/bootstrap/manage-server-tools.sh launcher-update
systemctl status server-tools-scheduler.service server-tools-maintenance.timer --no-pager
tail -n 50 /var/log/server-tools/launcher.log
```

## Dateien

- manage-server-tools.sh: Erstinstallation, Status, manueller Sync.
- server-tools-launcher.sh: unabhängiger Starter, lokal installiert unter /usr/local/sbin/server-tools-launcher.
- dispatch.sh: zentral aktualisierbarer Einstiegspunkt.
- sync-env.py: allgemeiner Abgleich aller `config/*.env.example` mit den lokalen Credential-Dateien, atomar und mit root-only Backup bei Änderungen.
- setup-mqtt-env.sh: kompatibler manueller Einstieg für den Abgleich von mqtt.env (Python 3 erforderlich).
- apply-permissions.sh / apply-permissions.py: prüfen die endgültige Least-Privilege-Richtlinie bei jedem vollständigen Bootstrap-Abgleich und korrigieren nur Abweichungen.
- maintenance.py: entscheidet anhand von Dateimetadaten über die Fälligkeit des vollständigen Bootstrap-Abgleichs.

Der Launcher wird nicht automatisch selbst aktualisiert. GitHub und der Repository-Schreibzugriff sind bewusst Vertrauensinstanzen; keine manuelle Commit-Signatur erforderlich. Vor der ersten Aktualisierung auf diese Version den bestehenden Checkout und seine Eltern auf Root-Eigentum und fehlende Gruppen-/Fremdschreibrechte prüfen. Nach einer Änderung des versionierten Launchers erfolgt die bewusste Aktualisierung mit `manage-server-tools.sh launcher-update`. Der Dispatcher ergänzt fehlende Scheduler-Gruppen auskommentiert mit deaktiviertem Default, gleicht Credential-Vorlagen als Daten ab, erzwingt die Berechtigungsrichtlinie und richtet die verwalteten systemd-Units ein. Logrotation und gemeinsamer Konfigurationsabgleich sind implementiert.

### Dauerhafter Scheduler und getrennte Wartung (Entscheidung 2026-12-20)

Der minütliche Cron-Scheduler wird durch `server-tools-scheduler.service` ersetzt. Der eigenständige `server-tools-maintenance.timer` ist beim Boot aktiv und prüft minütlich (Sekunde 05) über den installierten Launcher die nächste Fälligkeit. Der flüchtige root-only State `/run/server-tools/locks/maintenance-next` enthält Prüfzeit, nächste Fälligkeit und Metadaten der Sync-Konfiguration, Launcher-Dateien, Checkout-/Sync-Metadaten und verwalteten Units. Fehlende, geänderte oder nicht vertrauenswürdige Metadaten, abgelaufene Fälligkeit oder Fehler erzwingen den normalen Launcher-Pfad. Git-Sync und vollständige Bootstrap-Wartung werden nach wirksamem Sync-/Retry-Intervall, mindestens stündlich beziehungsweise bei Änderung der Sync-Konfiguration geprüft. Andere Bootstrap-Pflege kann bis zum nächsten vollständigen Lauf warten. Lokale Scheduler-Overrides werden unabhängig davon vor der Planung und Job-Fälligkeit geprüft.

Vor einem Git-Checkout-Wechsel hält der Launcher die exklusive Repository-Sperre und stoppt den Scheduler-Dienst. Ein fehlgeschlagener Fetch vor Checkout-Mutation lässt den Dienst unverändert. Ein unvollständiger Checkout sperrt Dispatch und Job-Start. Nach erfolgreicher Berechtigungs-, Identitäts- und Metadatenprüfung veröffentlicht der Dispatcher die flüchtige Startfreigabe. Der Scheduler startet über den installierten, unabhängigen Launcher, der den Checkout vor Import von Python-Code prüft. Systemd startet den Dienst nach Abstürzen neu. Nur der Wartungstimer ist für Boot aktiviert; er startet den Scheduler nach validiertem Bootstrap. Die verwalteten früheren Cron-Zeilen werden entfernt, andere Cron-Jobs und Cron selbst bleiben unangetastet.

#### Migration und Rückkehr zu älterem Release

Ein bestehender Launcher kann die neue Version abholen, aber die neue Unit noch nicht betreiben. Der erste Sync kann daher mit `launcher-update required` enden. Nach Prüfung des ausgecheckten Branches und der Revision:

```bash
bash /opt/server-tools/bootstrap/manage-server-tools.sh launcher-update
bash /opt/server-tools/bootstrap/manage-server-tools.sh sync
systemctl status server-tools-scheduler.service server-tools-maintenance.timer --no-pager
journalctl -u server-tools-scheduler.service -n 40 --no-pager
```

Der zweite Sync installiert und aktiviert die Units. Vorhandene lokale Job- und Sync-Konfigurationen sowie der nominale Slot-/Pending-State bleiben erhalten. Ein unbekannter Cron-Eintrag oder eine fremde Unit wird nicht überschrieben; in diesem Fall ist manuelle Prüfung erforderlich.

Bei ausdrücklich gewähltem älterem Branch ohne `scheduler/daemon.py` deaktiviert der neue Launcher nach dem Sync die verwalteten Scheduler-/Wartungsunits und stellt den früheren Framework-Cron-Eintrag wieder her, bevor der alte Dispatcher startet. Anschließend den zu diesem Checkout gehörenden Launcher mit `launcher-update` übernehmen. Keine zwei aktiven Scheduler, keine automatische Release-Rückstufung. Ein manueller Sync kann bei laufenden Jobs durch die Repository-Sperre abgelehnt werden; später wiederholen.



## Sync-Konfiguration und Launcher-Aktualisierung

Der installierte Launcher nutzt eine unabhängig installierte Kopie der gemeinsamen Konfigurationsbibliothek.

Seit der Entscheidung vom 2026-12-20 prüft der Dispatcher beim vollständigen Bootstrap-Abgleich, ob der installierte Launcher und die installierte Bibliothek ihren Dateien im aktuellen Checkout entsprechen. Fehlende, nicht verifizierbare oder abweichende Komponenten werden als `warning` unter `server-tools-launcher` gemeldet (`stage=launcher-version`, `error_code=LAUNCHER_OUTDATED`, `exit_code=0`). Der bestehende Incident-State begrenzt identische MQTT-Versuche auf einmal je 900 Sekunden, sofern ein Abgleich stattfindet. Sobald beide Komponenten wieder übereinstimmen, wird beim nächsten vollständigen Abgleich `success` mit `error_code=FRAMEWORK_RECOVERED` und `recovered_error_code=LAUNCHER_OUTDATED` gesendet. Der Versionshinweis allein stoppt keine Jobs und ändert weder Launcher noch Bibliothek. Ein tatsächlich inkompatibler Launcher kann weiterhin den Scheduler-Start mit `SCHEDULER_FAILED` verhindern. Die Prüfung benötigt keinen zusätzlichen periodischen Job.

Nach einer Änderung des Launchers oder der Bibliothek:

```bash
bash /opt/server-tools/bootstrap/manage-server-tools.sh sync
bash /opt/server-tools/bootstrap/manage-server-tools.sh launcher-update
bash /opt/server-tools/bootstrap/manage-server-tools.sh check-config
bash /opt/server-tools/bootstrap/manage-server-tools.sh sync
```

Wenn die Sync-Konfiguration ungültig ist, kann der bereits aktualisierte Launcher ausdrücklich einmalig mit Wiederherstellungswerten synchronisieren: `/usr/local/sbin/server-tools-launcher --repair-sync`. Dies ändert keine lokalen Overrides und umgeht keine Sicherheits- oder Authentifizierungsprüfungen. Der Launcher wird weiterhin nicht automatisch aktualisiert. Details: [Konfigurationsstandard](../docs/configuration-standard.md).


## Release-Kanäle

Das Repository hat drei dauerhafte Branches:
- development: neue Funktionen und Änderungen.
- testing: gezielt übernommene Entwicklungsstände für Integrationstests.
- main: getestete und freigegebene Änderungen für produktive Systeme.

Freigaben erfolgen über Pull Requests; keine unfertigen Änderungen gemeinsam
mit einer einzelnen fertigen Funktion promoten. Nach einem Fix in main die
Änderung auch in testing und development übernehmen.

Der aktualisierte Launcher liest die Branch-Auswahl aus
`/etc/server-tools/config/sync.conf` (root:root, 0600).
Ohne Datei bzw. aktiven Eintrag gilt main. Auf einem ausdrücklich dafür
vorgesehenen Testsystem:

```ini
branch=testing
```

Zulässig sind nur main, testing und development. Der Launcher lädt nur den
gewählten Branch (keine Tags). Ein Wechsel löst beim nächsten Launcher-Aufruf
einen Sync aus; bei Fehlschlag gilt das Retry-Intervall. Ein Checkout des
falschen Branches wird nicht an den Dispatcher übergeben. Ungültige oder
unsichere Branch-Konfigurationen verhindern den normalen Lauf. Scheduler-Gruppen
bleiben separat und lokale Dateien bleiben bei einem Branchwechsel erhalten;
auf Testsystemen Gruppen und lokale Zugangsdaten vor dem ersten Lauf prüfen.

Die Branch-Auswahl erfolgt ausschließlich über sync.conf. Ohne aktiven
branch-Eintrag gilt main. Bei --repair-sync wird einmalig main verwendet;
lokale Einstellungen bleiben erhalten.

Launcher und Bibliothek müssen ausdrücklich gemeinsam mit launcher-update
aktualisiert werden. Eine Neuinstallation beginnt auf main.

Offline-Tests:
```bash
python3 -B tests/launcher-branch.py
bash -n bootstrap/server-tools-launcher.sh
```

Integrationstest in einem separaten Testsystem erforderlich: main -> testing
-> development -> main, ungültige Konfiguration, gesperrtes Repository,
fehlgeschlagener Fetch, Retry-Intervall, expliziter Repair und lokale Daten.
