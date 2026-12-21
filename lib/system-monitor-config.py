#!/usr/bin/python3
"""Read central defaults and reconcile optional local monitoring overrides.

Configuration is data, never sourced as shell code.
"""
import argparse
import grp
import json
import math
import os
from pathlib import Path
import re
import stat
import tempfile

DEFAULTS = Path('/opt/server-tools/config/system-monitor-thresholds.conf')
LOCAL = Path('/etc/server-tools/jobs/system-monitor.conf')
KEY = r'[a-z][a-z0-9_]*\.(?:warning|error|critical)'
ASSIGN = re.compile(r'^\s*(' + KEY + r')\s*=\s*([^#]*?)(?:\s*#.*)?$')
COMMENT = re.compile(r'^\s*#\s*(' + KEY + r')\s*=.*$')
HEADER = '# Local system-monitor overrides. Remove # and edit to override.\n# Comment out again to inherit the current central default.\n# null disables a severity. Values are percentages except normalized load.\n'


def parse(text):
    values = {}
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        match = ASSIGN.fullmatch(line)
        if not match:
            raise ValueError(f'Invalid assignment on line {number}')
        key, value = match.groups()
        if key in values:
            raise ValueError(f'Duplicate key: {key}')
        if value == 'null':
            values[key] = None
        else:
            if not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', value):
                raise ValueError(f'Invalid numeric threshold: {key}')
            numeric = float(value)
            if not math.isfinite(numeric) or (key.split('.')[0].endswith('_percent') and numeric > 100):
                raise ValueError(f'Threshold out of range: {key}')
            values[key] = numeric
    return values


def effective(defaults, local):
    values = parse(defaults)
    overrides = parse(local)
    unknown = overrides.keys() - values.keys()
    if unknown:
        raise ValueError('Unknown local threshold(s): ' + ', '.join(sorted(unknown)))
    values.update(overrides)
    result = {}
    for key, value in values.items():
        metric, severity = key.rsplit('.', 1)
        result.setdefault(metric, {})[severity] = value
    for metric, thresholds in result.items():
        if set(thresholds) != {'warning', 'error', 'critical'}:
            raise ValueError(f'Incomplete severity configuration: {metric}')
        enabled = [thresholds[s] for s in ('warning', 'error', 'critical') if thresholds[s] is not None]
        if enabled != sorted(enabled) or len(enabled) != len(set(enabled)):
            raise ValueError(f'Thresholds must increase with severity: {metric}')
    return result


def reconcile(defaults, old):
    # Validate central defaults. Local active values are never rewritten,
    # including invalid ones; the collector reports invalid configuration.
    effective(defaults, '')
    template = {}
    for line in defaults.splitlines():
        match = ASSIGN.fullmatch(line)
        if match:
            key, value = match.groups()
            template[key] = f'# {key}={value}'
    if old is None:
        return HEADER + '\n' + '\n'.join(
            '# ' + line if ASSIGN.fullmatch(line) else line
            for line in defaults.splitlines()
        ) + '\n'
    seen = set()
    lines = old.splitlines()
    for i, line in enumerate(lines):
        active = ASSIGN.fullmatch(line)
        commented = COMMENT.fullmatch(line)
        match = active or commented
        if not match:
            continue
        key = match.group(1)
        if key not in template:
            continue
        seen.add(key)
        if commented:
            lines[i] = template[key]
    missing = [line for key, line in template.items() if key not in seen]
    if missing:
        lines.extend(['', '# Added from central defaults', *missing])
    return '\n'.join(lines) + '\n'


def secure_dir(path):
    for p in (path, *path.parents):
        s = p.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_uid != 0 or s.st_mode & 0o022:
            raise RuntimeError(f'Unsafe configuration directory: {p}')


def read_secure(path):
    s = path.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_uid != 0 or s.st_mode & 0o022 or s.st_nlink != 1:
        raise RuntimeError(f'Unsafe configuration file: {path}')
    if s.st_size > 1024 * 1024:
        raise ValueError(f'Configuration too large: {path}')
    return path.read_text(encoding='utf-8'), s


def sync():
    if os.geteuid() != 0:
        raise RuntimeError('Root required for configuration synchronization')
    gid = grp.getgrnam('server-tools').gr_gid
    secure_dir(DEFAULTS.parent)
    secure_dir(LOCAL.parent.parent)
    LOCAL.parent.mkdir(mode=0o750, exist_ok=True)
    secure_dir(LOCAL.parent)
    directory = LOCAL.parent.lstat()
    if directory.st_gid != gid:
        os.chown(LOCAL.parent, 0, gid)
    if stat.S_IMODE(directory.st_mode) != 0o750:
        os.chmod(LOCAL.parent, 0o750)
    defaults, _ = read_secure(DEFAULTS)
    old, before = read_secure(LOCAL) if os.path.lexists(LOCAL) else (None, None)
    new = reconcile(defaults, old)
    if new == old and before.st_gid == gid and stat.S_IMODE(before.st_mode) == 0o640:
        return
    fd, name = tempfile.mkstemp(prefix='.system-monitor-', dir=LOCAL.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(new)
            f.flush()
            os.fchown(f.fileno(), 0, gid)
            os.fchmod(f.fileno(), 0o640)
            os.fsync(f.fileno())
        if before is None:
            if os.path.lexists(LOCAL):
                raise RuntimeError('Local configuration appeared during synchronization')
        else:
            _, current = read_secure(LOCAL)
            if (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns, current.st_ctime_ns) != (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns):
                raise RuntimeError('Local configuration changed during synchronization')
        os.replace(name, LOCAL)
        print('system-monitor-config: ' + ('created' if old is None else 'updated'))
    finally:
        if os.path.lexists(name):
            os.unlink(name)


def read_effective():
    """Use exactly the same validated thresholds for collectors and snapshots."""
    defaults, _ = read_secure(DEFAULTS)
    local, _ = read_secure(LOCAL) if os.path.lexists(LOCAL) else ('', None)
    return effective(defaults, local)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['sync', 'effective'])
    args = parser.parse_args()
    if args.action == 'sync':
        sync()
    else:
        print(json.dumps(read_effective(), separators=(',', ':'), allow_nan=False))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        raise SystemExit(f'system-monitor-config: {exc}')
