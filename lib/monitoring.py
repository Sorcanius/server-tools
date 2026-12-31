"""Shared lightweight monitoring evaluation (no persistent state)."""
import math
import json
import re

LEVELS = ("warning", "error", "critical")


def violations(values, thresholds):
    result = []
    for metric, value in values.items():
        if value is None or metric not in thresholds:
            continue
        if not math.isfinite(value):
            raise ValueError("Non-finite measurement")
        for level in reversed(LEVELS):
            limit = thresholds[metric][level]
            if limit is not None and value >= limit:
                result.append({"metric": metric, "severity": level, "value": value,
                               "threshold": limit})
                break
    return result


def category(problems, status):
    if problems:
        return max((p["severity"] for p in problems), key=LEVELS.index)
    return "info" if status == "ok" else "unknown"


def interval(value):
    if value and value.isascii() and value.isdecimal() and len(value) <= 5:
        seconds = int(value)
        if 1 <= seconds <= 86400:
            return seconds
    return None


def configured_services(value):
    """Validate the shared service configuration without querying systemd."""
    def unique_pairs(pairs):
        result = {}
        for key, item in pairs:
            if key in result and result[key] != item:
                raise ValueError("Conflicting service")
            result[key] = item
        return result

    units = json.loads(value, object_pairs_hook=unique_pairs)
    if not isinstance(units, dict) or len(units) > 64 or any(
        not re.fullmatch(r"[A-Za-z0-9_.@:\\-]+\.service", k) or k.startswith("-") or v not in ("active", "inactive")
        for k, v in units.items()
    ):
        raise ValueError("Invalid services")
    return units


def configured_paths(value):
    """Validate expected absolute paths and their locally selected severity."""
    def unique_pairs(pairs):
        result = {}
        for key, item in pairs:
            if key in result and result[key] != item:
                raise ValueError("Conflicting path")
            result[key] = item
        return result

    paths = json.loads(value, object_pairs_hook=unique_pairs)
    if isinstance(paths, list):
        if not all(isinstance(p, str) for p in paths):
            raise ValueError("Invalid paths")
        paths = dict.fromkeys(paths, "warning")
    if not isinstance(paths, dict) or len(paths) > 32 or any(
        not p.startswith("/") or len(p.encode("utf-8")) > 1024
        or any(ord(c) < 32 or ord(c) == 127 for c in p)
        or severity not in LEVELS for p, severity in paths.items()
    ):
        raise ValueError("Invalid paths")
    return paths

def configured_path_users(value, paths):
    """Validate opt-in local identities for already configured paths."""
    def unique_pairs(pairs):
        result = {}
        for key, item in pairs:
            if key in result and result[key] != item:
                raise ValueError("Conflicting path user")
            result[key] = item
        return result

    users = json.loads(value, object_pairs_hook=unique_pairs)
    if not isinstance(users, dict) or any(
        path not in paths or not isinstance(user, str) or user == "root"
        or not (
            re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,63}", user)
            or (re.fullmatch(r"#[1-9][0-9]{0,9}", user)
                and int(user[1:]) <= 4294967294)
        )
        for path, user in users.items()
    ):
        raise ValueError("Invalid path_users")
    return users


def configured_smart_devices(value):
    """Validate explicitly selected device paths; never discover devices."""
    devices = json.loads(value)
    if not isinstance(devices, list) or any(
        not isinstance(d, str) or not re.fullmatch(r"/dev/[A-Za-z0-9_.+:/-]+", d)
        or ".." in d.split("/") for d in devices
    ):
        raise ValueError("Invalid smart_devices")
    devices = list(dict.fromkeys(devices))
    if len(devices) > 32:
        raise ValueError("Invalid smart_devices")
    return devices
