#!/usr/bin/python3
"""Reconcile simple shell environment files against central templates."""
import fcntl
import grp
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

TEMPLATES = Path('/opt/server-tools/config')
CREDENTIALS = Path('/etc/server-tools/credentials')
ASSIGN = re.compile(r'^[ \t]*(?:export[ \t]+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$')
# Single-line shell assignment values only. Never evaluate or source input.
ATOM = r'''(?:[^ \t\r\n\\'"`$;&|<>()]|\\[^\r\n]|'[^'\r\n]*'|"(?:[^"\\`$\r\n]|\\[^\r\n]|\$(?!\())*"|\$(?!\())'''
VALUE = re.compile(ATOM + r'*(?:[ \t]+(?:#.*)?)?\Z')


def secure_dir(path):
    for p in (path, *path.parents):
        s = p.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_uid != 0 or s.st_mode & 0o022:
            raise RuntimeError(f'Unsafe directory: {p}')


def regular(path):
    s = path.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_uid != 0 or s.st_mode & 0o022 or s.st_nlink != 1:
        raise RuntimeError(f'Unsafe file: {path}')
    return s


def read_file(path):
    s = regular(path)
    if s.st_size > 1024 * 1024:
        raise ValueError('file exceeds 1 MiB')
    with path.open('rb') as f:
        data = f.read(1024 * 1024 + 1)
    if len(data) > 1024 * 1024:
        raise ValueError('file exceeds 1 MiB')
    return data, s


def lines_of(data):
    text = data.decode('utf-8')
    if '\r' in text or '\x00' in text:
        raise ValueError('unsupported line endings or NUL')
    return text.split('\n')


def assignment(line):
    m = ASSIGN.fullmatch(line)
    if not m or not VALUE.fullmatch(m[2]):
        raise ValueError('not a simple single-line assignment')
    return m[1]


def template_keys(data):
    required, allowed = {}, set()
    for line in lines_of(data):
        stripped = line.lstrip()
        if not stripped:
            continue
        if stripped.startswith('#'):
            candidate = stripped[1:].lstrip()
            if ASSIGN.fullmatch(candidate):
                allowed.add(assignment(candidate))
            continue
        key = assignment(line)
        if key in required:
            raise ValueError('duplicate active template key')
        required[key] = line
        allowed.add(key)
    if not allowed:
        raise ValueError('template has no environment keys')
    return required, allowed


def reconcile(old, template):
    required, allowed = template_keys(template)
    if old is None:
        return template
    lines = lines_of(old)
    present = set()
    for i, line in enumerate(lines):
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        key = assignment(line)
        if key in allowed:
            present.add(key)
        else:
            lines[i] = '# DEPRECATED: ' + line
    missing = [line for key, line in required.items() if key not in present]
    result = '\n'.join(lines)
    if missing:
        if result and not result.endswith('\n'):
            result += '\n'
        result += '\n# Added from central template\n' + '\n'.join(missing) + '\n'
    return result.encode('utf-8')


def atomic_write(path, data, gid, mode):
    fd, name = tempfile.mkstemp(prefix='.env-sync-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fchown(f.fileno(), 0, gid)
            os.fchmod(f.fileno(), mode)
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if os.path.lexists(name):
            os.unlink(name)


def sync_one(template, target, backups, gid):
    try:
        template_data, _ = read_file(template)
        old, before = read_file(target) if os.path.lexists(target) else (None, None)
        new = reconcile(old, template_data)
    except (ValueError, UnicodeError) as e:
        # Never log line contents (credentials). Leave complex files untouched.
        print(f'env-sync: {target.name}: unsupported format; left unchanged', file=sys.stderr)
        return
    if old == new:
        if before.st_gid != gid or stat.S_IMODE(before.st_mode) != 0o640:
            os.chown(target, 0, gid)
            os.chmod(target, 0o640)
        return
    if before is not None:
        current = regular(target)
        if (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns, current.st_ctime_ns) != (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns):
            raise RuntimeError(f'File changed during reconciliation: {target}')
        backup = backups / (target.name + '.bak')
        if os.path.lexists(backup):
            regular(backup)
        atomic_write(backup, old, 0, 0o600)
    elif os.path.lexists(target):
        raise RuntimeError(f'File appeared during reconciliation: {target}')
    atomic_write(target, new, gid, 0o640)
    print(f'env-sync: {target.name}: ' + ('created' if old is None else 'updated'))


def main():
    if os.geteuid() != 0:
        raise RuntimeError('Root required')
    os.umask(0o077)
    gid = grp.getgrnam('server-tools').gr_gid
    secure_dir(TEMPLATES)
    secure_dir(CREDENTIALS.parent)
    CREDENTIALS.mkdir(mode=0o750, exist_ok=True)
    secure_dir(CREDENTIALS)
    os.chown(CREDENTIALS, 0, gid)
    os.chmod(CREDENTIALS, 0o750)
    backups = CREDENTIALS / '.backups'
    backups.mkdir(mode=0o700, exist_ok=True)
    secure_dir(backups)
    os.chown(backups, 0, 0)
    os.chmod(backups, 0o700)
    lock = CREDENTIALS / '.env-sync.lock'
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'rb') as f:
        s = os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode) or s.st_uid != 0 or s.st_mode & 0o077 or s.st_nlink != 1:
            raise RuntimeError('Unsafe environment sync lock')
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        selected = sys.argv[1:]
        if any(not re.fullmatch(r'[A-Za-z0-9_.-]+\.env', name) for name in selected):
            raise RuntimeError('Expected environment filename(s) only')
        templates = sorted(TEMPLATES.glob('*.env.example'))
        for template in templates:
            name = template.name[:-len('.example')]
            if not selected or name in selected:
                sync_one(template, CREDENTIALS / name, backups, gid)


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, KeyError) as e:
        print(f'env-sync: {e}', file=sys.stderr)
        sys.exit(1)
