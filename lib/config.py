#!/usr/bin/python3
"""Shared configuration lifecycle. Configuration is data, never shell code."""
import argparse
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

MAX_BYTES = 1024 * 1024
KEY = r'[A-Za-z_][A-Za-z0-9_.-]*'
ASSIGN = re.compile(r'^[ \t]*(' + KEY + r')[ \t]*=(.*)$')
COMMENT = re.compile(r'^[ \t]*#[ \t]*(' + KEY + r')[ \t]*=.*$')
HEADER = (
    '# Commented values reflect the defaults at the time of insertion.\n'
    '# Current defaults are always read from the repository.\n'
    '# Active assignments override repository defaults.\n\n'
)
ERRORS = {
    'CONFIG_INVALID_VALUE': 'Invalid configuration value',
    'CONFIG_MISSING_VALUE': 'Required configuration value missing',
    'CONFIG_DUPLICATE_KEY': 'Duplicate active configuration key',
    'CONFIG_INVALID_SYNTAX': 'Invalid configuration syntax',
    'CONFIG_READ_FAILED': 'Configuration cannot be read safely',
    'CONFIG_CONFLICT': 'Conflicting configuration settings',
    'CONFIG_SYNC_FAILED': 'Configuration synchronization failed',
}


class ConfigError(Exception):
    """Safe diagnostics. Never include raw input or exception text."""
    def __init__(self, code, path, line=None, key=None, expected=None):
        super().__init__(ERRORS[code])
        self.code, self.path, self.line, self.key = code, str(path), line, key
        self.expected = expected

    def details(self, action):
        result = dict(category='error', message=str(self), exit_code=1,
                      error_code=self.code, config_file=self.path, action=action)
        if self.line is not None:
            result['config_line'] = self.line
        if self.key is not None and re.fullmatch(KEY, self.key):
            result['config_parameter'] = self.key
        if self.expected is not None:
            result['expected'] = self.expected
        return result


def decode_value(raw, path, line, key):
    """Return a literal string; conversion/required checks belong to callers.

    Unquoted values are trimmed, with whitespace-prefixed # comments.
    Single quotes delimit literal strings; double quotes use JSON escapes.
    No interpolation, shell expansion, or command execution.
    """
    raw = raw.strip()
    if not raw or raw.startswith('#'):
        return ''
    if raw.startswith('"'):
        try:
            value, end = json.JSONDecoder().raw_decode(raw)
            if not isinstance(value, str) or not re.fullmatch(r'(?:[ \t]*|[ \t]+#.*)', raw[end:]):
                raise ValueError()
            if any(c in value for c in ('\x00', '\n', '\r')) or any(0xD800 <= ord(c) <= 0xDFFF for c in value):
                raise ValueError()
            return value
        except ValueError:
            raise ConfigError('CONFIG_INVALID_SYNTAX', path, line, key) from None
    if raw.startswith("'"):
        match = re.fullmatch(r"'([^']*)'(?:[ \t]*|[ \t]+#.*)", raw)
        if not match:
            raise ConfigError('CONFIG_INVALID_SYNTAX', path, line, key)
        return match.group(1)
    return re.split(r'[ \t]+#', raw, maxsplit=1)[0].rstrip()


def assignments(text, path):
    if '\x00' in text or '\r' in text:
        raise ConfigError('CONFIG_INVALID_SYNTAX', path, expected='UTF-8 with LF line endings')
    for number, line in enumerate(text.split('\n'), 1):
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        match = ASSIGN.fullmatch(line)
        if not match:
            raise ConfigError('CONFIG_INVALID_SYNTAX', path, number)
        yield number, match.group(1), match.group(2)


def parse(text, path, allowed=None):
    values = {}
    for number, key, raw in assignments(text, path):
        if allowed is not None and key not in allowed:
            continue
        if key in values:
            raise ConfigError('CONFIG_DUPLICATE_KEY', path, number, key)
        values[key] = decode_value(raw, path, number, key)
    return values


def effective(defaults, local='', defaults_path='<defaults>', local_path='<local>'):
    values = parse(defaults, defaults_path)
    values.update(parse(local, local_path, allowed=values))
    return values


def reconcile(defaults, old, defaults_path='<defaults>', local_path='<local>'):
    """Preserve existing bytes unless additions/deprecations are needed."""
    parse(defaults, defaults_path)
    template = {key: '# ' + defaults.split('\n')[number - 1]
                for number, key, raw in assignments(defaults, defaults_path)}
    if old is None:
        return HEADER + ''.join(
            ('# ' if ASSIGN.fullmatch(line.rstrip('\n')) else '') + line
            for line in defaults.splitlines(keepends=True)
        ) + ('' if defaults.endswith('\n') else '\n')
    # Reject unrecognizable syntax; preserve even invalid values of known keys.
    active = {number: key for number, key, raw in assignments(old, local_path)}
    lines = old.split('\n')
    seen = set()
    for i, line in enumerate(lines, 1):
        if i in active:
            key = active[i]
            if key not in template:
                lines[i - 1] = '# DEPRECATED: ' + line
            else:
                seen.add(key)
        else:
            match = COMMENT.fullmatch(line)
            if match:
                seen.add(match.group(1))
    result = '\n'.join(lines)
    missing = [line for key, line in template.items() if key not in seen]
    if missing:
        if result and not result.endswith('\n'):
            result += '\n'
        result += '\n# Added from central defaults\n' + '\n'.join(missing) + '\n'
    return result


def secure_dir(path):
    if not path.is_absolute() or '..' in path.parts:
        raise OSError('Expected absolute trusted path')
    for parent in (path, *path.parents):
        s = parent.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_uid != 0 or s.st_mode & 0o022:
            raise OSError('Unsafe directory')


def fingerprint(s):
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def check_regular(s):
    if not stat.S_ISREG(s.st_mode) or s.st_uid != 0 or s.st_mode & 0o7022 or s.st_nlink != 1:
        raise OSError('Unsafe file')


def read_secure(path, optional=False, gid=None, mode=None):
    try:
        secure_dir(path.parent)
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            if optional:
                return None, None
            raise
        with os.fdopen(fd, 'rb') as f:
            before = os.fstat(f.fileno())
            check_regular(before)
            if mode is not None and (stat.S_IMODE(before.st_mode) & ~mode
                                      or (before.st_mode & 0o040 and before.st_gid != gid)):
                raise OSError('Unsafe local permissions')
            if before.st_size > MAX_BYTES:
                raise OSError('File too large')
            data = f.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES or fingerprint(os.fstat(f.fileno())) != fingerprint(before):
                raise OSError('File changed during read')
        return data.decode('utf-8'), before
    except UnicodeError:
        raise ConfigError('CONFIG_INVALID_SYNTAX', path, expected='UTF-8') from None
    except OSError:
        raise ConfigError('CONFIG_READ_FAILED', path) from None


def current_matches(path, before):
    try:
        current = path.lstat()
    except FileNotFoundError:
        return before is None
    return before is not None and fingerprint(current) == fingerprint(before)


@contextlib.contextmanager
def staged(path, data, gid, mode):
    fd, name = tempfile.mkstemp(prefix='.config-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data.encode('utf-8'))
            f.flush()
            os.fchown(f.fileno(), 0, gid)
            os.fchmod(f.fileno(), mode)
            os.fsync(f.fileno())
        yield name
    finally:
        if os.path.lexists(name):
            os.unlink(name)


def fsync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextlib.contextmanager
def sync_lock(target):
    lock = target.with_name('.' + target.name + '.sync.lock')
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, 'rb') as f:
        s = os.fstat(f.fileno())
        check_regular(s)
        if s.st_mode & 0o077:
            raise OSError('Unsafe synchronization lock')
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        yield


def sync(defaults, target, gid, mode=0o640, *, central_text=None):
    """Root-only reconciliation; caller provisions trusted parent directories.

    Existing files with excessive permissions are rejected, not silently fixed.
    Returns created, updated, or unchanged. Backups are root-only.
    """
    defaults, target = Path(defaults), Path(target)
    try:
        if os.geteuid() != 0 or mode not in (0o600, 0o640) or gid < 0:
            raise OSError('Invalid synchronization privileges or permissions')
        secure_dir(target.parent)
        if defaults == target:
            raise OSError('Defaults and target must differ')
        with sync_lock(target):
            central = central_text if central_text is not None else read_secure(defaults)[0]
            old, before = read_secure(target, optional=True, gid=gid, mode=mode)
            new = reconcile(central, old, defaults, target)
            if new == old:
                return 'unchanged'
            if len(new.encode('utf-8')) > MAX_BYTES:
                raise OSError('Result too large')
            with staged(target, new, gid, mode) as name:
                if not current_matches(target, before):
                    raise ConfigError('CONFIG_CONFLICT', target)
                if before is not None:
                    backups = target.parent / '.backups'
                    backups.mkdir(mode=0o700, exist_ok=True)
                    secure_dir(backups)
                    if stat.S_IMODE(backups.lstat().st_mode) != 0o700:
                        raise OSError('Unsafe backup directory')
                    backup = backups / (target.name + '.bak')
                    _, previous = read_secure(backup, optional=True, gid=0, mode=0o600)
                    with staged(backup, old, 0, 0o600) as saved:
                        if not current_matches(backup, previous) or not current_matches(target, before):
                            raise ConfigError('CONFIG_CONFLICT', target)
                        os.replace(saved, backup)
                        fsync_dir(backups)
                    if not current_matches(target, before):
                        raise ConfigError('CONFIG_CONFLICT', target)
                    os.replace(name, target)
                else:
                    # Atomic creation without clobbering a concurrently created file.
                    try:
                        os.link(name, target)
                    except FileExistsError:
                        raise ConfigError('CONFIG_CONFLICT', target) from None
                    os.unlink(name)
                fsync_dir(target.parent)
            return 'created' if before is None else 'updated'
    except ConfigError:
        raise
    except OSError:
        raise ConfigError('CONFIG_SYNC_FAILED', target) from None


# Bootstrap recovery defaults, deliberately independent of the checkout.
LAUNCHER_DEFAULTS = 'interval_seconds=3600\nretry_seconds=300\nnetwork_timeout_seconds=120\nbranch=main\n'
LAUNCHER_KEYS = ('interval_seconds', 'retry_seconds', 'network_timeout_seconds')


def launcher_values(defaults, local, defaults_path, local_path):
    central = parse(defaults, defaults_path)
    overrides = parse(local, local_path, allowed=central)
    merged = dict(central, **overrides)
    for key in LAUNCHER_KEYS:
        if key not in central:
            raise ConfigError('CONFIG_MISSING_VALUE', defaults_path, key=key)
        for values, source, content in ((central, defaults_path, defaults),
                                        (overrides, local_path, local)):
            if key not in values:
                continue
            if not re.fullmatch(r'[1-9][0-9]{0,5}', values[key]):
                line = next(n for n, k, _ in assignments(content, source) if k == key)
                raise ConfigError('CONFIG_INVALID_VALUE', source, line, key,
                                  'Integer between 1 and 999999 seconds')
    return tuple(int(merged[key]) for key in LAUNCHER_KEYS)


def launcher_settings(defaults, target):
    """Use current central defaults, or explicit recovery defaults if unreadable."""
    diagnostic = None
    try:
        central, _ = read_secure(defaults)
    except ConfigError as exc:
        if exc.code != 'CONFIG_READ_FAILED':
            raise
        central = LAUNCHER_DEFAULTS
        diagnostic = exc.details('using_recovery_defaults')
    local, _ = read_secure(target, optional=True, gid=0, mode=0o600)
    return launcher_values(central, local or '', defaults, target), diagnostic


def launcher_branch(target):
    """Select the local release channel from sync.conf, defaulting to main."""
    raw, _ = read_secure(target, optional=True, gid=0, mode=0o600)
    values = parse(raw or '', target, allowed={'branch'})
    branch = values.get('branch', 'main')
    if branch not in ('main', 'testing', 'development'):
        raise ConfigError('CONFIG_INVALID_VALUE', target, key='branch',
                          expected='main, testing or development')
    return branch


def validate_credential_syntax(text, path):
    # Legacy ENV syntax may have shell expansion or escaping. Reject ambiguous
    # input on both the read and reconciliation paths. Never evaluate it.
    for number, key, raw in assignments(text, path):
        value = raw.strip()
        if value.startswith("'"):
            if not re.fullmatch(r"'[^']*'(?:[ \t]*|[ \t]+#.*)", value):
                raise ConfigError('CONFIG_INVALID_SYNTAX', path, number, key)
        elif any(ch in value for ch in ('
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['read', 'read-credentials', 'sync', 'launcher-settings', 'launcher-branch'])
    parser.add_argument('--defaults', type=Path)
    parser.add_argument('--local', required=True, type=Path)
    parser.add_argument('--gid', type=int)
    parser.add_argument('--mode', choices=['600', '640'], default='640')
    args = parser.parse_args()
    if args.action != 'launcher-branch' and args.defaults is None:
        parser.error('--defaults required for this action')
    try:
        if args.action == 'launcher-branch':
            print(launcher_branch(args.local))
        elif args.action == 'sync':
            if args.gid is None:
                parser.error('--gid required for sync')
            print(sync(args.defaults, args.local, args.gid, int(args.mode, 8)))
        elif args.action == 'launcher-settings':
            values, diagnostic = launcher_settings(args.defaults, args.local)
            if diagnostic:
                print(json.dumps(diagnostic), file=sys.stderr)
            print('\t'.join(map(str, values)))
        else:
            central, _ = read_secure(args.defaults)
            local, _ = read_secure(args.local, optional=True, gid=args.gid,
                                   mode=int(args.mode, 8) if args.gid is not None else None)
            if args.action == 'read-credentials':
                validate_credential_syntax(local or '', args.local)
            print(json.dumps(effective(central, local or '', args.defaults, args.local),
                             ensure_ascii=True))
    except ConfigError as exc:
        print(json.dumps(exc.details('sync_aborted' if args.action == 'sync' else 'read_aborted')),
              file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
, chr(96), chr(92))):
            raise ConfigError('CONFIG_INVALID_SYNTAX', path, number, key,
                              'Literal value; single quotes for shell metacharacters')
        elif not value.startswith('"'):
            plain = re.split(r'[ \t]+#', value, maxsplit=1)[0].strip()
            if plain.startswith('#'):
                continue
            if re.search(r"""[\s'";&|<>()]""", plain):
                raise ConfigError('CONFIG_INVALID_SYNTAX', path, number, key,
                                  'Quote literal credential values')
    parse(text, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['read', 'sync', 'launcher-settings', 'launcher-branch'])
    parser.add_argument('--defaults', type=Path)
    parser.add_argument('--local', required=True, type=Path)
    parser.add_argument('--gid', type=int)
    parser.add_argument('--mode', choices=['600', '640'], default='640')
    args = parser.parse_args()
    if args.action != 'launcher-branch' and args.defaults is None:
        parser.error('--defaults required for this action')
    try:
        if args.action == 'launcher-branch':
            print(launcher_branch(args.local))
        elif args.action == 'sync':
            if args.gid is None:
                parser.error('--gid required for sync')
            print(sync(args.defaults, args.local, args.gid, int(args.mode, 8)))
        elif args.action == 'launcher-settings':
            values, diagnostic = launcher_settings(args.defaults, args.local)
            if diagnostic:
                print(json.dumps(diagnostic), file=sys.stderr)
            print('\t'.join(map(str, values)))
        else:
            central, _ = read_secure(args.defaults)
            local, _ = read_secure(args.local, optional=True, gid=args.gid,
                                   mode=int(args.mode, 8) if args.gid is not None else None)
            print(json.dumps(effective(central, local or '', args.defaults, args.local),
                             ensure_ascii=True))
    except ConfigError as exc:
        print(json.dumps(exc.details('sync_aborted' if args.action == 'sync' else 'read_aborted')),
              file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
