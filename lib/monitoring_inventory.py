#!/usr/bin/python3
"""Privileged launcher evidence and protected SMART inventory handoff."""
import datetime as dt
import grp
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config as cfg

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = Path("/var/lib/server-tools/public")
LAUNCHER_STATE = "launcher-observation.json"
SMART_STATE = "smart-inventory.json"


def stamp():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def boot_id():
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def write_state(name, value, public=PUBLIC):
    """Only trusted root writers; readers need only the server-tools group."""
    if os.geteuid() != 0:
        raise PermissionError("root required")
    cfg.secure_dir(public)
    target = public / name
    gid = grp.getgrnam("server-tools").gr_gid
    data = json.dumps(value, separators=(",", ":"), allow_nan=False) + "\n"
    if len(data.encode()) > 128000:
        raise ValueError("inventory snapshot too large")
    # Existing unsafe objects are not followed or changed.
    _, previous = cfg.read_secure(target, optional=True, gid=gid, mode=0o640)
    with cfg.staged(target, data, gid, 0o640) as temporary:
        if not cfg.current_matches(target, previous):
            raise OSError("inventory changed during write")
        os.replace(temporary, target)
        cfg.fsync_dir(public)


def read_state(name, public=PUBLIC):
    try:
        raw, _ = cfg.read_secure(public / name, optional=True,
                                 gid=grp.getgrnam("server-tools").gr_gid, mode=0o640)
        value = json.loads(raw) if raw is not None else None
        return value if isinstance(value, dict) else None
    except (OSError, ValueError, KeyError, cfg.ConfigError):
        return None


def component(installed, expected, mode, shell=False):
    """Compare content identities; do not expose source or make new Git calls."""
    try:
        desired, _ = cfg.read_secure(expected)
        expected_hash = hashlib.sha256(desired.encode()).hexdigest()
    except cfg.ConfigError:
        return {"status": "unknown", "installed_sha256": None, "expected_sha256": None}
    result = {"status": "unknown", "installed_sha256": None, "expected_sha256": expected_hash}
    try:
        info = installed.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_gid != 0
                or stat.S_IMODE(info.st_mode) != mode or info.st_nlink != 1):
            result["status"] = "invalid"
            return result
        data, _ = cfg.read_secure(installed)
        result["installed_sha256"] = hashlib.sha256(data.encode()).hexdigest()
        if data == desired:
            result["status"] = "current"
        elif not data.strip():
            result["status"] = "invalid"
        else:
            # Syntax validation is read-only and never executes installed code.
            if shell:
                valid = subprocess.run(["/usr/bin/bash", "-n"], input=data, text=True,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       timeout=2).returncode == 0
            else:
                try:
                    compile(data, "config.py", "exec")
                    valid = True
                except SyntaxError:
                    valid = False
            result["status"] = "outdated" if valid else "invalid"
    except FileNotFoundError:
        result["status"] = "missing"
    except (OSError, cfg.ConfigError, subprocess.SubprocessError):
        pass
    return result


def launcher_observation(repo=ROOT, launcher=Path("/usr/local/sbin/server-tools-launcher"),
                         helper=Path("/usr/local/lib/server-tools/config.py"), public=PUBLIC):
    components = {
        "launcher": component(launcher, repo / "bootstrap/server-tools-launcher.sh", 0o700, True),
        "helper": component(helper, repo / "lib/config.py", 0o600),
    }
    states = {c["status"] for c in components.values()}
    status = next((s for s in ("missing", "invalid", "unknown", "outdated") if s in states), "current")
    return {"status": status, "components": components, "observed_at": stamp(),
            "observed_epoch_s": int(time.time()), "boot_id": boot_id(),
            "revision": (public / "revision").read_text().strip(),
            "branch": (public / "branch").read_text().strip()}


def current_launcher(public=PUBLIC, now=None):
    value = read_state(LAUNCHER_STATE, public)
    now = int(time.time()) if now is None else now
    try:
        if (value is not None and value["boot_id"] == boot_id() and
                value["revision"] == (public / "revision").read_text().strip() and
                value["branch"] == (public / "branch").read_text().strip() and
                0 <= now - value["observed_epoch_s"] <= 7200):
            return value
    except (OSError, KeyError, TypeError):
        pass
    return {"status": "unknown", "last_observation": value}


def save_launcher():
    write_state(LAUNCHER_STATE, launcher_observation())


if __name__ == "__main__":
    try:
        if sys.argv[1:] != ["launcher"]:
            raise ValueError("invalid action")
        save_launcher()
    except (OSError, ValueError, KeyError, cfg.ConfigError):
        sys.exit("server-tools: launcher inventory evidence unavailable")
