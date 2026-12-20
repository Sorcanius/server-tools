#!/usr/bin/python3
"""Read-only inventory of known migration leftovers. Never execute legacy code."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
MAX_BYTES = 1024 * 1024
MAX_FILES = 20000
SCAN_DIRS = (
    ("/etc/cron.d", "cron.d"), ("/etc/cron.hourly", "periodic"),
    ("/etc/cron.daily", "periodic"), ("/etc/cron.weekly", "periodic"),
    ("/etc/cron.monthly", "periodic"), ("/var/spool/cron/crontabs", "cron"),
    ("/etc/systemd/system", "unit"), ("/run/systemd/system", "unit"),
    ("/usr/lib/systemd/system", "unit"), ("/lib/systemd/system", "unit"),
    ("/opt", "script"), ("/usr/local/bin", "script"),
    ("/usr/local/sbin", "script"), ("/root", "script"),
    ("/mnt/steamcmd", "project"),
)
SKIP_DIRS = {".git", ".cache", ".ssh", ".gnupg", "__pycache__", "node_modules",
             "venv", ".venv", "site-packages", "pzserver2", "server-tools",
             "backups", "backup", "credentials", "logs", "storage", "volumes",
             "data", "overlay2"}
SCRIPT_SUFFIXES = {".sh", ".h", ".py", ".pl", ".rb", ".php", ".js", ".bash",
                   ".conf", ".ini", ".service", ".timer", ".txt", ".info", ".old"}
NAME_CHARS = r"A-Za-z0-9_.-"


def rules_from(path):
    rules = []
    seen = set()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        fields = line.split("|")
        if len(fields) != 3:
            raise ValueError(f"Ungueltige Regel in Zeile {number}")
        target, kind, replacement = fields
        if (not target.startswith("/") or str(Path(target)) != target
                or ".." in Path(target).parts or target in seen
                or not replacement or
                not (kind in {"manual", "mqtt-helper", "mount-config", "zomboid", "zomboid-job", "zomboid-state"}
                     or re.fullmatch(r"job:[a-z0-9-]+", kind))):
            raise ValueError(f"Ungueltige Regel in Zeile {number}")
        seen.add(target)
        rules.append((target, kind, replacement))
    if not rules:
        raise ValueError("Keine Regeln definiert")
    return rules


def run_read(*args):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=10,
                           check=False, env={**os.environ, "LC_ALL": "C"})
        return p.returncode, p.stdout
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        return None, ""


def configured_jobs(inventory):
    """Validate the scheduler's named fields, never parse central job rows."""
    if not isinstance(inventory, dict):
        raise ValueError("Invalid scheduler inventory")
    jobs = {}
    for job, record in inventory.items():
        if (not isinstance(job, str) or not job or not isinstance(record, dict)
                or type(record.get("enabled")) is not bool):
            raise ValueError("Invalid scheduler inventory entry")
        script = record.get("script")
        if (not isinstance(script, str) or not script.startswith("/")
                or "\x00" in script or ".." in Path(script).parts):
            raise ValueError("Invalid scheduler script path")
        jobs[job] = (record["enabled"], script)
    return jobs


def read_scheduler_jobs():
    rc, output = run_read("/usr/bin/python3", "-I", "-B",
                          str(REPO / "scheduler/configuration.py"), "read-job-inventory")
    if rc == 0:
        try:
            return configured_jobs(json.loads(output))
        except (ValueError, TypeError, RecursionError):
            pass
    return None


def runtime_context():
    jobs = read_scheduler_jobs()
    cron_rc, _ = run_read("systemctl", "is-active", "--quiet", "cron.service")
    launcher = None
    try:
        lines = Path("/etc/cron.d/server-tools").read_text().splitlines()
        launcher = (cron_rc == 0
                    and os.access("/usr/local/sbin/server-tools-launcher", os.X_OK)
                    and any(not line.lstrip().startswith("#") and
                            re.search(r"(?:^|\s)/usr/local/sbin/server-tools-launcher(?:\s|$)", line)
                            for line in lines))
        if cron_rc is None or cron_rc not in (0, 3, 4):
            launcher = None
    except FileNotFoundError:
        launcher = False
    except (OSError, UnicodeError):
        pass
    rc, service = run_read("systemctl", "show", "zomboid.service",
                           "-p", "LoadState", "-p", "ActiveState", "-p", "ExecStart")
    socket_rc, _ = run_read("systemctl", "is-active", "--quiet", "zomboid.socket")
    starter = "/opt/server-tools/projects/project-zomboid/service/start-server.sh"
    service_ready = None
    if rc == 0:
        service_ready = ("LoadState=loaded" in service.splitlines()
                         and "ActiveState=active" in service.splitlines()
                         and f"path={starter} ;" in service
                         and socket_rc == 0 and Path(starter).is_file())
    manifest_ready = None
    try:
        state = Path("/var/lib/server-tools/projects/project-zomboid/server-manifest")
        if state.is_symlink() or not state.is_file():
            manifest_ready = False
        else:
            with state.open(encoding="utf-8") as f:
                obj = json.loads(f.read(4096))
            manifest_ready = (isinstance(obj, dict)
                              and isinstance(obj.get("gid"), str)
                              and bool(re.fullmatch(r"[1-9][0-9]*", obj["gid"]))
                              and isinstance(obj.get("download"), str)
                              and bool(re.fullmatch(r"[0-9]+", obj["download"])))
    except (OSError, ValueError):
        pass
    return jobs, launcher, service_ready, manifest_ready


def mount_config_state(root):
    """Compare old literal targets to the exact target list used by the new job."""
    legacy = root / "opt/mountcheck.inf"
    fstab = root / "etc/fstab"
    try:
        # Never follow an unexpected legacy symlink or read a special file.
        fd = os.open(legacy, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                return None, "Alte Mountliste ist keine regulaere Datei"
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES or b"\x00" in raw:
            return None, "Alte Mountliste nicht eindeutig lesbar"
        lines = raw.decode("utf-8").splitlines()
        targets = {line for line in lines if line and not line.lstrip().startswith("#")}
        if any(not target.startswith("/") or target != target.strip() for target in targets):
            return None, "Alte Mountliste enthaelt unklare Pfade"
        if not fstab.is_file():
            return None, "fstab fehlt oder ist nicht lesbar"
        rc, output = run_read("/usr/bin/findmnt", "--fstab", "--tab-file",
                              str(fstab), "--noheadings", "--raw", "--output", "TARGET")
        if rc != 0:
            # Empty/comment-only fstab is the one explicitly accepted empty result.
            if rc != 1 or output.strip() or any(
                    line.strip() and not line.lstrip().startswith("#")
                    for line in fstab.read_text(encoding="utf-8").splitlines()):
                return None, "fstab-Ziele nicht eindeutig ermittelbar"
        current = {line for line in output.splitlines() if line not in {"", "/", "none"}}
        missing = targets - current
        if missing:
            return False, f"{len(missing)} von {len(targets)} alten Mountpoints fehlen in neuer Pruefliste"
        return True, f"Alle {len(targets)} alten Mountpoints in neuer Pruefliste vorhanden"
    except (OSError, UnicodeError):
        return None, "Alte Mountliste oder fstab nicht eindeutig lesbar"


def factorio_presence():
    """Only detect known host/unit indicators; unknown script paths remain out of scope."""
    if "factorio" in os.uname().nodename.lower():
        return True
    rc1, files = run_read("systemctl", "list-unit-files", "--type=service", "--no-legend", "--no-pager")
    rc2, units = run_read("systemctl", "list-units", "--type=service", "--all", "--no-legend", "--no-pager", "--plain")
    if any("factorio" in line.split()[0].lower()
           for line in (files + "\n" + units).splitlines() if line.split()):
        return True
    if rc1 != 0 or rc2 != 0:
        return None
    return False


def replacement_state(kind, context, root=Path("/"), factorio=None):
    jobs, launcher, service, manifest = context

    def job_state(job):
        if jobs is None or job not in jobs:
            return None, "Scheduler-Konfiguration nicht eindeutig"
        enabled, script = jobs[job]
        if not enabled:
            return False, "Ersatzjob oder Gruppe deaktiviert bzw. nicht planbar"
        if not (root / script.lstrip("/")).is_file():
            return False, "Ersatzskript fehlt"
        if launcher is not True:
            return launcher, "Launcher/Cron nicht als aktiv bestaetigt"
        return True, "Ersatzjob effektiv aktiviert; Launcher/Cron vorhanden"

    if kind == "manual":
        return None, "Externe MQTT-Verbraucher muessen manuell geprueft werden"
    if kind == "mount-config":
        ready, reason = job_state("mount-check")
        if ready is not True:
            return ready, reason
        return mount_config_state(root)
    if kind == "mqtt-helper":
        # Known consumers must be removed first; the reference scan also
        # catches literal references from other scripts and units.
        consumers = ("/opt/DebUpdate.h", "/opt/mountcheck.sh",
                     "/mnt/steamcmd/zomboidserver.h",
                     "/mnt/steamcmd/zomboid_autoupdate.sh",
                     "/mnt/steamcmd/zomboidserver.h.old")
        remaining = [path for path in consumers
                     if os.path.lexists(root / path.lstrip("/"))]
        if remaining:
            return False, "Bekannte Altverbraucher noch vorhanden: " + ", ".join(remaining)
        if factorio is True:
            return False, "Factorio erkannt; Migration noch offen"
        if factorio is None:
            return None, "Factorio-Status nicht eindeutig"
        for job in ("debian-update", "mount-check"):
            ready, reason = job_state(job)
            if ready is not True:
                return ready, f"{job}: {reason}"
        return True, "Bekannte Altverbraucher entfernt; Ersatzjobs aktiv; kein Factorio-Hinweis"
    if kind.startswith("job:"):
        return job_state(kind[4:])
    if service is not True:
        return service, "Neuer Zomboid-Starter/Socket nicht als aktiv bestaetigt"
    if kind == "zomboid-job":
        return job_state("project-zomboid-update")
    if kind == "zomboid-state" and manifest is not True:
        return manifest, "Neuer Manifeststatus fehlt oder ist ungueltig"
    return True, "Neue Zomboid-Serviceverwaltung aktiv"


def locate_references(rules, root=Path("/"), limit=MAX_FILES):
    """Bounded lexical search; no shell expansion, execution or content output."""
    refs = {target: [] for target, _, _ in rules}
    patterns = {target: re.compile(
        rf"(?<![{NAME_CHARS}]){re.escape(Path(target).name)}(?![{NAME_CHARS}])")
        for target in refs}
    problems = []
    seen = set()
    scanned = 0

    def logical(path):
        return "/" + str(path.relative_to(root))

    def record(target, path, number, kind):
        if logical(path) != target:
            refs[target].append((logical(path), number, kind))

    def inspect(path, kind):
        nonlocal scanned
        try:
            st = path.lstat()
            if stat.S_ISLNK(st.st_mode):
                link = os.readlink(path)
                for target, pattern in patterns.items():
                    if pattern.search(link):
                        record(target, path, 0, "LINK")
                return
            if not stat.S_ISREG(st.st_mode):
                return
            if kind in {"script", "project"} and not (
                    path.suffix.lower() in SCRIPT_SUFFIXES
                    or st.st_mode & 0o111 or logical(path) in refs):
                return
            if path.name.startswith(".") or path.name.endswith(("~", ".swp")):
                return
            key = (st.st_dev, st.st_ino)
            if key in seen:
                return
            seen.add(key)
            if st.st_size > MAX_BYTES:
                problems.append((logical(path), "Datei groesser als Suchlimit"))
                return
            scanned += 1
            if scanned > limit:
                return
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as f:
                if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                    problems.append((logical(path), "Dateityp geaendert"))
                    return
                raw = f.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                problems.append((logical(path), "Datei groesser als Suchlimit"))
                return
            if b"\x00" in raw:
                return
            for number, line in enumerate(raw.decode("utf-8", errors="replace").splitlines(), 1):
                stripped = line.lstrip()
                commented = stripped.startswith(("#", ";")) if kind == "unit" else stripped.startswith("#")
                if kind in {"cron", "cron.d"}:
                    valid_name = kind == "cron" or bool(re.fullmatch(r"[A-Za-z0-9_-]+", path.name))
                    status = "CRON_DISABLED" if commented or not valid_name else "CRON_ACTIVE"
                elif kind == "periodic":
                    valid_name = bool(re.fullmatch(r"[A-Za-z0-9_-]+", path.name))
                    status = "COMMENT" if commented else (
                        "PERIODIC" if valid_name and st.st_mode & 0o111 else "REFERENCE")
                else:
                    status = "COMMENT" if commented else ("UNIT_REFERENCE" if kind == "unit" else "REFERENCE")
                for target, pattern in patterns.items():
                    if pattern.search(line):
                        record(target, path, number, status)
            # Old cron.d/periodic files named exactly like a candidate may be
            # invocations without a literal reference; no filename guessing.
        except FileNotFoundError:
            return
        except OSError:
            problems.append((logical(path), "Nicht lesbar"))

    def onerror(exc):
        problems.append((str(exc.filename or "?"), "Verzeichnis nicht lesbar"))

    inspect(root / "etc/crontab", "cron")
    inspect(root / "etc/anacrontab", "cron")
    inspect(root / "etc/rc.local", "script")
    for folder, kind in SCAN_DIRS:
        start = root / folder.lstrip("/")
        if not start.exists():
            continue
        # The Debian /lib -> /usr/lib alias is covered by the canonical path.
        if start.is_symlink():
            if folder != "/lib/systemd/system":
                problems.append((folder, "Verzeichnis-Symlink nicht verfolgt"))
            continue
        for current, dirs, names in os.walk(start, followlinks=False, onerror=onerror):
            current = Path(current)
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
            for name in sorted(names):
                inspect(current / name, kind)
                if scanned > limit:
                    problems.append((folder, "Suchlimit erreicht"))
                    return refs, problems, scanned - 1
    return refs, problems, scanned


def classify(exists, replacement, refs, incomplete):
    active = [r for r in refs if r[2] not in {"COMMENT", "CRON_DISABLED"}]
    if active:
        if replacement is True and any(r[2] == "CRON_ACTIVE" for r in active):
            return "DUPLICATE"
        return "IN_USE"
    if not exists:
        return "NOT_FOUND"
    if replacement is False:
        return "KEEP"
    if replacement is None or incomplete:
        return "UNKNOWN"
    return "OBSOLETE"


def main():
    parser = argparse.ArgumentParser(description="Lesende Inventur bekannter Server-Tools-Altlasten")
    parser.add_argument("--all", action="store_true", help="Auch nicht vorhandene Regeln anzeigen")
    args = parser.parse_args()
    if os.geteuid() != 0:
        print("legacy-check: root erforderlich (Cron- und Scheduler-Dateien)", file=sys.stderr)
        return 2
    try:
        rules = rules_from(HERE / "rules.conf")
    except (OSError, ValueError) as exc:
        print(f"legacy-check: Regelkatalog nicht lesbar/ungueltig: {type(exc).__name__}", file=sys.stderr)
        return 2
    context = runtime_context()
    factorio = factorio_presence() if os.path.lexists("/opt/send2mqtt.sh") or args.all else None
    refs, problems, scanned = locate_references(rules)
    counts = Counter()
    found_files = 0
    print("=== Server-Tools Legacy Check (read-only) ===")
    print(f"Gepruefte Text-/Skriptdateien: {scanned}; Regeln: {len(rules)}")
    if context[0] is None:
        print("WARNUNG: Effektive Scheduler-Konfiguration nicht lesbar/ungueltig.")
    for target, kind, replacement in rules:
        exists = os.path.lexists(target)
        found_files += exists
        ready, reason = replacement_state(kind, context, factorio=factorio) if exists else (None, "Altdatei nicht vorhanden")
        # For a dangling active cron entry still evaluate the replacement.
        if not exists and kind.startswith("job:"):
            ready, reason = replacement_state(kind, context, factorio=factorio)
        status = classify(exists, ready, refs[target], bool(problems))
        counts[status] += 1
        if status == "NOT_FOUND" and not refs[target] and not args.all:
            continue
        print(f"\n[{status}] {target} ({'vorhanden' if exists else 'fehlt'})")
        print(f"  Ersatz: {replacement}")
        print(f"  Pruefung: {reason}")
        for path, number, kind in sorted(set(refs[target])):
            print(f"  {kind}: {path}" + (f":{number}" if number else ""))
    if problems:
        print("\n=== Einschraenkungen der Suche ===")
        for path, reason in problems[:20]:
            print(f"  {reason}: {path}")
        if len(problems) > 20:
            print(f"  ... {len(problems)-20} weitere")
    print("\n=== Zusammenfassung ===")
    print(f"Vorhandene Altdateien: {found_files}; Referenzen: {sum(map(len, refs.values()))}")
    for status in ("OBSOLETE", "DUPLICATE", "IN_USE", "KEEP", "UNKNOWN", "NOT_FOUND"):
        print(f"  {status}: {counts[status]}")
    print("Nur bekannte Pfade und statische Referenzen; keine Loeschfreigabe.")
    print("Keine Dateien, Cronjobs oder Dienste geaendert.")
    return 1 if problems or context[0] is None else 0


if __name__ == "__main__":
    sys.exit(main())
