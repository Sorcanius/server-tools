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
- launcher-update.py: gemeinsamer, gesperrter Installationspfad für den Launcher und die unabhängige Konfigurationsbibliothek.

GitHub und der Repository-Schreibzugriff sind bewusst Vertrauensinstanzen; keine manuelle Commit-Signatur erforderlich. Vor der ersten Aktualisierung auf diese Version den bestehenden Checkout und seine Eltern auf Root-Eigentum und fehlende Gruppen-/Fremdschreibrechte prüfen. Seit der Entscheidung vom 2026-12-21 wird der Launcher beim Bootstrap-Abgleich standardmäßig automatisch aktualisiert. Der ausdrückliche Befehl `manage-server-tools.sh launcher-update` bleibt erhalten. Der Dispatcher ergänzt fehlende Scheduler-Gruppen auskommentiert mit deaktiviertem Default, gleicht Credential-Vorlagen als Daten ab, erzwingt die Berechtigungsrichtlinie und richtet die verwalteten systemd-Units ein. Logrotation und gemeinsamer Konfigurationsabgleich sind implementiert.

### Dauerhafter Scheduler und getrennte Wartung (Entscheidung 2026-12-20)

Der minütliche Cron-Scheduler wird durch `server-tools-scheduler.service` ersetzt. Der eigenständige `server-tools-maintenance.timer` ist beim Boot aktiv und prüft minütlich (Sekunde 05) über den installierten Launcher die nächste Fälligkeit. Der flüchtige root-only State `/run/server-tools/locks/maintenance-next` enthält Prüfzeit, nächste Fälligkeit und Metadaten der Sync-Konfiguration, Launcher-Dateien, Checkout-/Sync-Metadaten und verwalteten Units. Fehlende, geänderte oder nicht vertrauenswürdige Metadaten, abgelaufene Fälligkeit oder Fehler erzwingen den normalen Launcher-Pfad. Git-Sync und vollständige Bootstrap-Wartung werden nach wirksamem Sync-/Retry-Intervall, mindestens stündlich beziehungsweise bei Änderung der Sync-Konfiguration geprüft. Andere Bootstrap-Pflege kann bis zum nächsten vollständigen Lauf warten. Lokale Scheduler-Overrides werden unabhängig davon vor der Planung und Job-Fälligkeit geprüft.

Vor einem Git-Checkout-Wechsel hält der Launcher die exklusive Repository-Sperre und stoppt den Scheduler-Dienst. Ein fehlgeschlagener Fetch vor Checkout-Mutation lässt den Dienst unverändert. Ein unvollständiger Checkout sperrt Dispatch und Job-Start. Nach erfolgreicher Berechtigungs-, Identitäts- und Metadatenprüfung veröffentlicht der Dispatcher die flüchtige Startfreigabe. Der Scheduler startet über den installierten, unabhängigen Launcher, der den Checkout vor Import von Python-Code prüft. Systemd startet den Dienst nach Abstürzen neu. Nur der Wartungstimer ist für Boot aktiviert; er startet den Scheduler nach validiertem Bootstrap. Die verwalteten früheren Cron-Zeilen werden entfernt, andere Cron-Jobs und Cron selbst bleiben unangetastet.

#### Migration und Rückkehr zu älterem Release

Ein alter Cron-Launcher kann die neue Version abholen und ihren Dispatcher ausführen. Dieser kann den installierten Launcher vor der systemd-Migration ersetzen. Bei Altinstallationen ist auch eine einmalige manuelle Aktualisierung zulässig; insbesondere bei einer bereits unterbrochenen Migration oder abgeschalteter Automatik. Nach Prüfung des ausgecheckten Branches und der Revision:

```bash
bash /opt/server-tools/bootstrap/manage-server-tools.sh launcher-update
bash /opt/server-tools/bootstrap/manage-server-tools.sh sync
systemctl status server-tools-scheduler.service server-tools-maintenance.timer --no-pager
journalctl -u server-tools-scheduler.service -n 40 --no-pager
```

Der Sync installiert und aktiviert die Units. Der alte verwaltete Cron-Eintrag bleibt bestehen, bis der Wartungstimer erfolgreich gestartet und als aktiv geprüft wurde. Vorhandene lokale Job- und Sync-Konfigurationen sowie der nominale Slot-/Pending-State bleiben erhalten. Ein unbekannter Cron-Eintrag oder eine fremde Unit wird nicht überschrieben; in diesem Fall ist manuelle Prüfung erforderlich.

Bei ausdrücklich gewähltem älterem Branch ohne `scheduler/daemon.py` deaktiviert der neue Launcher nach dem Sync die verwalteten Scheduler-/Wartungsunits und stellt den früheren Framework-Cron-Eintrag wieder her, bevor der alte Dispatcher startet. Anschließend den zu diesem Checkout gehörenden Launcher mit `launcher-update` übernehmen. Keine zwei aktiven Scheduler, keine automatische Release-Rückstufung. Ein manueller Sync kann bei laufenden Jobs durch die Repository-Sperre abgelehnt werden; später wiederholen.



## Sync-Konfiguration und Launcher-Aktualisierung

Der installierte Launcher nutzt eine unabhängig installierte Kopie der gemeinsamen Konfigurationsbibliothek.

Seit der Entscheidung vom 2026-12-21 ersetzt die automatische Aktualisierung die frühere reine Versionswarnung als Standard. Der Dispatcher nutzt den bereits verifizierten Checkout unter gemeinsamer Repository-Sperre und der vom aufrufenden Launcher gehaltenen Launcher-Sperre. Es gibt keinen zusätzlichen Git-Fetch, Timer, rekursiven Launcher-Aufruf oder automatischen Branchwechsel. Bei identischen installierten Komponenten bleibt es beim einfachen Versionsvergleich; der Updateprozess wird nur bei einer Abweichung gestartet. Überlappende periodische Wartungsaufrufe werden ohne Fehler beendet; ausdrücklich angeforderte Aufrufe melden eine belegte Launcher-Sperre.

- Nur die installierte Bibliothek und der Launcher werden angepasst (root:root, 0600/0700). Unveränderte Komponenten werden nicht neu geschrieben. Der Checkout muss mit dem lokalen Remote-Tracking-Ref übereinstimmen, die Quellinhalte müssen mit HEAD identisch sein; unvollständige Checkouts, unsichere Pfade/Links und ungültige Kandidaten werden abgelehnt.
- Beide Komponenten werden vor dem Austausch vorbereitet und syntaktisch überprüft. Die stabile Konfigurations-CLI (`launcher-branch`, `launcher-settings` mit drei numerischen Feldern) muss funktionieren und zwischen aufeinanderfolgenden Releases kompatibel bleiben. Automatisch wird zusätzlich die tatsächliche lokale Sync-Konfiguration geprüft.
- Die vorherige Generation wird als root-only JSON-Datei `/var/lib/server-tools/bootstrap/launcher-backup.json` gesichert; beide Dateien werden einzeln atomar ersetzt, Helper zuerst. Bei einem normalen Austauschfehler wird die vorherige Version wiederhergestellt, soweit das Dateisystem dies zulässt. Ein Stromausfall oder SIGKILL zwischen den beiden Ersetzungen ist keine atomare Paartransaktion; die kompatible CLI erlaubt dem alten Launcher, den nächsten Abgleich auszuführen. Bei nicht behebbaren Fehlern ist die manuelle Reparatur aus dem vertrauenswürdigen Checkout erforderlich. Die Sicherung ist kein automatischer Branch-/Repository-Rollback.
- Ein abgebrochener Updateversuch meldet `LAUNCHER_UPDATE_FAILED` (Stage `launcher-update`), eine weiterhin abweichende Installation `LAUNCHER_OUTDATED` (Stage `launcher-version`). Erfolgreicher Abgleich beendet die zugehörigen zuvor gemeldeten Incidents über die vorhandene Recovery-Schnittstelle. Fehlgeschlagene Wartung wird nicht als erfolgreich gecacht.
- Bereits laufender Launcher-Code beendet den begonnenen Aufruf; der nächste Start verwendet die installierte neue Version. Der Scheduler startet über den installierten Launcher.

Lokaler Opt-out in `/etc/server-tools/config/sync.conf`:

```ini
automatic_launcher_update=false
```

Der manuelle Befehl aktualisiert unabhängig von dieser Einstellung. Bei bewusst gewähltem älterem Checkout ohne automatische Updatefunktion gilt dessen eigene dokumentierte Updateprozedur.

```bash
bash /opt/server-tools/bootstrap/manage-server-tools.sh launcher-update
bash /opt/server-tools/bootstrap/manage-server-tools.sh check-config
bash /opt/server-tools/bootstrap/manage-server-tools.sh sync
```

Wenn die Sync-Konfiguration ungültig ist, kann der bereits aktualisierte Launcher ausdrücklich einmalig mit Wiederherstellungswerten synchronisieren: `/usr/local/sbin/server-tools-launcher --repair-sync`. Dies ändert keine lokalen Overrides und umgeht keine Sicherheits- oder Authentifizierungsprüfungen. Details: [Konfigurationsstandard](../docs/configuration-standard.md).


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

Launcher und Bibliothek werden gemeinsam automatisch oder ausdrücklich mit launcher-update aktualisiert. Eine Neuinstallation beginnt auf main.

Offline-Tests:
```bash
python3 -B tests/launcher-branch.py
bash -n bootstrap/server-tools-launcher.sh
```

Integrationstest in einem separaten Testsystem erforderlich: main -> testing
-> development -> main, ungültige Konfiguration, gesperrtes Repository,
fehlgeschlagener Fetch, Retry-Intervall, expliziter Repair und lokale Daten.
