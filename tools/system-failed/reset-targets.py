#!/usr/bin/python3
"""Read only the declared monitor targets; never probe or change their state."""
import grp
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lib"))
import config as cfg
from monitoring import configured_paths, configured_services, configured_smart_devices


def configured_targets(kind, settings):
    if kind == "service":
        values = configured_services(settings["services"])
    elif kind == "path":
        values = configured_paths(settings["paths"])
    elif kind == "smart":
        values = dict.fromkeys(configured_smart_devices(settings["smart_devices"]), "")
    else:
        raise ValueError("Invalid target kind")
    return [{"target": target, "option": option} for target, option in sorted(values.items())]


def raid_targets(sys_block):
    return [{"target": p.parent.name, "option": ""}
            for p in sorted(sys_block.glob("md*/md"))]


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("service", "path", "smart", "raid"):
        return 2
    kind = sys.argv[1]
    try:
        if kind == "raid":
            rows = raid_targets(Path("/sys/block"))
        else:
            defaults = ROOT / "config/monitoring.conf"
            local = Path("/etc/server-tools/jobs/monitoring.conf")
            default_text, _ = cfg.read_secure(defaults)
            local_text, _ = cfg.read_secure(local, optional=True,
                                           gid=grp.getgrnam("server-tools").gr_gid, mode=0o640)
            settings = cfg.effective(default_text, local_text or "", defaults, local)
            rows = configured_targets(kind, settings)
        print(json.dumps(rows, ensure_ascii=True))
    except (cfg.ConfigError, OSError, ValueError, KeyError, TypeError, RecursionError):
        print("Ziele konnten nicht sicher ermittelt werden.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
