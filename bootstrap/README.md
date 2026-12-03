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

Die Installation richtet Grundpakete, Systembenutzer, Verzeichnisse, Checkout, Launcher und Cron ein.

MQTT-Zugangsdaten anschließend lokal bearbeiten:

```bash
nano /etc/server-tools/credentials/mqtt.env
```

Status und manueller Sync:

```bash
bash /opt/server-tools/bootstrap/manage-server-tools.sh status
bash /opt/server-tools/bootstrap/manage-server-tools.sh sync
bash /opt/server-tools/bootstrap/manage-server-tools.sh launcher-update
cat /etc/cron.d/server-tools
tail -n 50 /var/log/server-tools/launcher.log
```

## Dateien

- manage-server-tools.sh: Erstinstallation, Status, manueller Sync.
- server-tools-launcher.sh: unabhängiger Starter, lokal installiert unter /usr/local/sbin/server-tools-launcher.
- dispatch.sh: zentral aktualisierbarer Einstiegspunkt.
- sync-env.py: allgemeiner Abgleich aller `config/*.env.example` mit den lokalen Credential-Dateien, atomar und mit root-only Backup bei Änderungen.
- setup-mqtt-env.sh: kompatibler manueller Einstieg für den Abgleich von mqtt.env (Python 3 erforderlich).
- apply-permissions.sh: setzt und verifiziert nach jedem Sync die lokalen Least-Privilege-Dateirechte.

Der Launcher wird nicht automatisch selbst aktualisiert. GitHub und der Repository-Schreibzugriff sind bewusst Vertrauensinstanzen; keine manuelle Commit-Signatur erforderlich. Vor der ersten Aktualisierung auf diese Version den bestehenden Checkout und seine Eltern auf Root-Eigentum und fehlende Gruppen-/Fremdschreibrechte prüfen. Nach einer Änderung des versionierten Launchers erfolgt die bewusste Aktualisierung mit `manage-server-tools.sh launcher-update`. Der Dispatcher ergänzt fehlende Scheduler-Gruppen lokal deaktiviert, gleicht alle ENV-Vorlagen ab, erzwingt die Berechtigungsrichtlinie und ruft den zentralen Scheduler auf. Logrotation und Vorlagenabgleich für andere Dateiformate bleiben noch offen.


## Sync-Konfiguration und Launcher-Aktualisierung

Der installierte Launcher nutzt eine unabhängig installierte Kopie der gemeinsamen Konfigurationsbibliothek. Nach einer Änderung des Launchers oder der Bibliothek:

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

Der aktualisierte Launcher liest die Branch-Auswahl ausschließlich aus
`/etc/server-tools/config/branch.conf` (root:root, 0600).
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

Die Datei ist bewusst nicht Teil der automatischen sync.conf-Reconciliation:
ein älterer Checkout kann die lokale Kanalwahl daher nicht entfernen. Bei
`--repair-sync` wird ausdrücklich einmalig main verwendet; die lokale
Kanalwahl bleibt erhalten. Für eine dauerhafte Rückkehr zunächst branch=main
setzen und dann normal synchronisieren.

Der bisherige installierte Launcher kennt die Branch-Auswahl noch nicht.
Solange diese Änderung nur in testing liegt, müssen der überprüfte Launcher
und die dazugehörige lib/config.py aus demselben testing-Commit auf dem
Testsystem manuell und unter den bestehenden Launcher-/Repository-Locks
installiert werden. Keine automatische Selbstaktualisierung. Erst danach
branch.conf setzen, check-config prüfen und sync ausführen. Eine Neuinstallation
beginnt weiterhin auf main. Nach Freigabe in main reicht die reguläre,
ausdrückliche launcher-update-Prozedur auf bestehenden Systemen.

Offline-Tests:
```bash
python3 -B tests/launcher-branch.py
bash -n bootstrap/server-tools-launcher.sh
```

Integrationstest in einem separaten Testsystem erforderlich: main -> testing
-> development -> main, ungültige Konfiguration, gesperrtes Repository,
fehlgeschlagener Fetch, Retry-Intervall, expliziter Repair und lokale Daten.
