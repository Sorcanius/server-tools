#!/usr/bin/python3
"""Install the launcher/helper pair from the locked, trusted checkout.

The dispatcher is called with the repository's shared lock inherited as fd 8
and with launcher.lock held by its parent (including legacy Cron launchers).
The explicit management command takes the same locks before calling this file.
Never enter the launcher again or acquire launcher.lock recursively here.
"""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'lib'))
import config as cfg
import monitoring_inventory

STATE = Path('/var/lib/server-tools/bootstrap')
LOCKS = Path('/run/server-tools/locks')
LOCAL = Path('/etc/server-tools/config/sync.conf')
LAUNCHER = Path('/usr/local/sbin/server-tools-launcher')
LIBRARY = Path('/usr/local/lib/server-tools/config.py')
REMOTES = {'https://github.com/Sorcanius/server-tools.git',
           'git@github.com:Sorcanius/server-tools.git'}


class UpdateError(Exception):
    """A value-free diagnostic for a rejected update."""


def git(repo, *args):
    return subprocess.check_output(
        ['/usr/bin/git', '-c', 'core.hooksPath=/dev/null', '-c',
         'core.fsmonitor=false', '-C', str(repo), *args], stderr=subprocess.DEVNULL,
        timeout=15)


def verified_sources(repo, state):
    if os.path.lexists(state / 'checkout-incomplete'):
        raise UpdateError('Incomplete checkout')
    cfg.secure_dir(repo)
    cfg.secure_dir(repo / '.git')
    branch = git(repo, 'symbolic-ref', '--quiet', '--short', 'HEAD').decode().strip()
    if branch not in ('main', 'testing', 'development'):
        raise UpdateError('Unexpected checkout branch')
    if git(repo, 'remote', 'get-url', 'origin').decode().strip() not in REMOTES:
        raise UpdateError('Unexpected checkout remote')
    if git(repo, 'rev-parse', 'HEAD') != git(repo, 'rev-parse', 'refs/remotes/origin/' + branch):
        raise UpdateError('Checkout does not match the synchronized branch')
    sources = []
    for name in ('lib/config.py', 'bootstrap/server-tools-launcher.sh'):
        data, _ = cfg.read_secure(repo / name)
        if data.encode('utf-8') != git(repo, 'cat-file', 'blob', 'HEAD:' + name):
            raise UpdateError('Launcher sources differ from the committed checkout')
        sources.append(data)
    return sources


def automatic_enabled(defaults, local):
    central, _ = cfg.read_secure(defaults)
    overrides, _ = cfg.read_secure(local, optional=True, gid=0, mode=0o600)
    value = cfg.effective(central, overrides or '', defaults, local).get('automatic_launcher_update')
    if value not in ('true', 'false'):
        raise UpdateError('Invalid automatic_launcher_update (expected true or false)')
    return value == 'true'


def require_locks(locks):
    cfg.secure_dir(locks)
    # The same open file description is inherited, not a second repository lock.
    # Reject direct invocation without a cooperating launcher/management caller.
    with os.fdopen(os.open(locks / 'repository.lock', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as repository:
        a, b = os.fstat(8), os.fstat(repository.fileno())
        cfg.check_regular(b)
        if (a.st_dev, a.st_ino) != (b.st_dev, b.st_ino):
            raise UpdateError('Repository lock not inherited')
        fcntl.flock(8, fcntl.LOCK_SH | fcntl.LOCK_NB)
    with os.fdopen(os.open(locks / 'launcher.lock', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as launcher:
        cfg.check_regular(os.fstat(launcher.fileno()))
        try:
            fcntl.flock(launcher, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        raise UpdateError('Launcher lock not held by caller')


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def replace(staged, destination):
    os.replace(staged, destination)
    sync_directory(destination.parent)


def validate(library, launcher, defaults, local, automatic):
    subprocess.run(['/usr/bin/bash', '-n', str(launcher)], check=True, timeout=15)
    compile(library.read_bytes(), str(library), 'exec')
    # Exercise the stable CLI used by both old and new launchers. The manual
    # recovery command must also work if the real local config is invalid.
    with tempfile.TemporaryDirectory(prefix='.launcher-test-', dir=library.parent) as tmp:
        synthetic = Path(tmp) / 'sync.conf'
        synthetic.write_text('branch=development\n', encoding='utf-8')
        synthetic.chmod(0o600)
        for test_local in (synthetic, local) if automatic else (synthetic,):
            cmd = ['/usr/bin/python3', '-I', '-B', str(library)]
            branch = subprocess.check_output(cmd + ['launcher-branch', '--local',
                                                    str(test_local)], timeout=15)
            if branch.strip() not in (b'main', b'testing', b'development'):
                raise UpdateError('Invalid launcher branch CLI result')
            if test_local == synthetic and branch.strip() != b'development':
                raise UpdateError('Invalid launcher branch CLI result')
            settings = subprocess.check_output(cmd + ['launcher-settings', '--defaults',
                                                       str(defaults), '--local',
                                                       str(test_local)], timeout=15)
            values = settings.strip().split(b'\t')
            if len(values) != 3 or any(not v.isdigit() or not 1 <= int(v) <= 999999 for v in values):
                raise UpdateError('Invalid launcher settings CLI result')


def update(repo=ROOT, state=STATE, local=LOCAL, library=LIBRARY,
           launcher=LAUNCHER, *, automatic=False):
    defaults = repo / 'config/sync.conf'
    if automatic and not automatic_enabled(defaults, local):
        return 'disabled'
    cfg.secure_dir(state)
    cfg.secure_dir(library.parent.parent)
    cfg.secure_dir(launcher.parent)
    if not os.path.lexists(library.parent):
        library.parent.mkdir(mode=0o700)
    cfg.secure_dir(library.parent)
    if stat.S_IMODE(library.parent.lstat().st_mode) != 0o700 or library.parent.lstat().st_gid != 0:
        raise UpdateError('Unsafe installed library directory')

    targets = (library, launcher)
    modes = (0o600, 0o700)
    candidate = verified_sources(repo, state)
    previous = [cfg.read_secure(path, optional=True) for path in targets]
    if all(data == new and info is not None and
           (info.st_gid, stat.S_IMODE(info.st_mode)) == (0, mode)
           for (data, info), new, mode in zip(previous, candidate, modes)):
        return 'current'

    # Stage both replacements and rollback files before touching either live file.
    # Persist one previous generation, as a single root-only atomic backup.
    backup = state / 'launcher-backup.json'
    cfg.read_secure(backup, optional=True, gid=0, mode=0o600)
    with contextlib.ExitStack() as stack:
        staged = [Path(stack.enter_context(cfg.staged(path, data, 0, mode)))
                  for path, data, mode in zip(targets, candidate, modes)]
        rollback = [Path(stack.enter_context(cfg.staged(path, old, 0, mode)))
                    if old is not None else None
                    for path, (old, _), mode in zip(targets, previous, modes)]
        validate(*staged, defaults, local, automatic)
        for path, (_, before) in zip(targets, previous):
            if not cfg.current_matches(path, before):
                raise UpdateError('Installed component changed during validation')
        if any(data is not None for data, _ in previous):
            data = json.dumps({'config.py': previous[0][0],
                               'server-tools-launcher': previous[1][0]}) + '\n'
            tmp = Path(stack.enter_context(cfg.staged(backup, data, 0, 0o600)))
            replace(tmp, backup)
        changed = []
        try:
            # The configuration CLI stays backward-compatible. Publishing the
            # helper first also lets the still-running old launcher finish.
            for path, tmp, (old, info), new, mode in zip(targets, staged, previous, candidate, modes):
                if old == new and info is not None and (info.st_gid, stat.S_IMODE(info.st_mode)) == (0, mode):
                    continue
                changed.append(path)
                replace(tmp, path)
        except BaseException:
            rollback_failed = False
            for path, tmp, (_, before) in reversed(list(zip(targets, rollback, previous))):
                if path not in changed or cfg.current_matches(path, before):
                    continue
                try:
                    if tmp is None:
                        path.unlink(missing_ok=True)
                        sync_directory(path.parent)
                    else:
                        replace(tmp, path)
                except OSError:
                    rollback_failed = True
            if rollback_failed:
                raise UpdateError('Rollback incomplete; inspect launcher-backup.json') from None
            raise
    return 'updated'


def main():
    if os.geteuid() != 0 or sys.argv[1:] not in (['automatic'], ['manual']):
        return 2
    try:
        require_locks(LOCKS)
        result = update(automatic=sys.argv[1] == 'automatic')
        if result == 'updated':
            print('Launcher and configuration library updated: ' + str(LAUNCHER))
        elif sys.argv[1] == 'manual':
            print('Launcher and configuration library already current')
        if sys.argv[1] == 'manual':
            try:
                monitoring_inventory.save_launcher()
            except (OSError, ValueError, KeyError, cfg.ConfigError):
                print('server-tools: launcher inventory evidence unavailable', file=sys.stderr)
    except UpdateError as exc:
        print('server-tools: launcher update failed: ' + str(exc), file=sys.stderr)
        return 1
    except (OSError, ValueError, SyntaxError, cfg.ConfigError, subprocess.SubprocessError) as exc:
        # Never print config values or interpreter exceptions from candidate code.
        print('server-tools: launcher update failed (' + type(exc).__name__ + ')', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
