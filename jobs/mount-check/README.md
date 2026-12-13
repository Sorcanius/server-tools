# mount-check

Generischer Mount-Check mit gezieltem Reparaturversuch für zusätzliche Mounts aus `/etc/fstab`. `/` wird nie angefasst.

MQTT-Service `mount-check` (Schema 2). Erfolg mit `details.exit_code=0`, Fehler mit `1`, `2` oder `3`. `details.legacy_status` enthält denselben numerischen bisherigen Status; reparierte und fehlgeschlagene Mountpoints sind Arrays. Die freigegebenen DB-Felder stehen unter `db`.

Der Scheduler steuert den stündlichen Lauf und einen Standard-Random-Delay von bis zu 300 Sekunden. Das Script selbst enthält keinen Start-Delay mehr.

## Offene Entwicklung – überlagerte Bind-Mounts (2026-12-13)

Betreiberentscheidung vom 2026-12-13: funktionierende Mount-Konfiguration vorerst unverändert lassen; generische Erkennung und mögliche Abhilfe später in server-tools untersuchen. Keine Implementierung oder automatische Bereinigung freigegeben.

In einem Linux-System mit CIFS-Quellverzeichnissen, rekursiven Bind-Mounts und verschachtelten Zielen wurden wiederholte Einhängungen desselben übergeordneten Mountpoints festgestellt. Der erwartete untergeordnete Mount blieb in der Kernel-Mount-Tabelle vorhanden, war über seinen Pfad aber nicht erreichbar. Gezieltes Entfernen ausschließlich der zusätzlichen übergeordneten Mount-Ebenen stellte die ursprüngliche Hierarchie ohne Neustart wieder her. Wiederholtes `mount -a` und die CIFS-Unterverzeichnis-Erkennung in libmount (beobachtet mit util-linux 2.38.1) sind plausible Ursachen; der genaue Auslöser ist noch nicht isoliert reproduziert.

- [ ] Erkennung vorhandener Mounts bei CIFS-Unterverzeichnis-Binds und wiederholtem Mounten in einer isolierten Testumgebung reproduzieren; Alternativen über systemd und gezielte idempotente Mount-Operationen prüfen.
- [ ] Mount-Check um Erkennung mehrfacher Mount-Ebenen und verdeckter erwarteter Mounts erweitern. Kernel-Mount-IDs, Parent-IDs und tatsächlich über den Pfad erreichbare Mount-ID vergleichen; normale autofs/CIFS-Überlagerungen und legitime Mehrfachmounts nicht pauschal als Fehler einstufen. `mountpoint` und `stat` allein genügen nicht zur Identitätsprüfung.
- [ ] Diagnose und Warnung über die vorhandene MQTT-Schnittstelle vorsehen; Ausgabe und lokale Konfiguration gemäß Framework-Standard gestalten. Mount-Namespaces, rekursive Bind-Mounts, Abhängigkeiten, Propagation, Read-only-Anforderungen und Timeouts berücksichtigen.
- [ ] Sichere, idempotente Wiederherstellung konzipieren, zunächst nur Diagnose bzw. Dry-Run. Keine zusätzlichen Mounts erzeugen und keine aktiven oder absichtlich überlagerten Mounts automatisch entfernen. Gezielte Bereinigung nur nach gesonderter Freigabe und explizitem lokalem Opt-in; bei unklarer Identität, aktiver Nutzung oder Fehler abbrechen. Keine pauschalen rekursiven oder Lazy-Unmounts.
- [ ] Offline-/Integrationstests für wiederholte Ausführung, verdeckte Unter-Mounts, Automounts, aktive Nutzung und Fehlerpfade ergänzen. Tatsächliche Reparaturversuche und verifizierte Ergebnisse in die geplante strukturierte Aktionshistorie integrieren.

Status: zurückgestelltes Software-TODO; keine Änderung am bestehenden Job, keine Bestätigung der libmount-Ursache und keine Änderung einer laufenden Installation.
