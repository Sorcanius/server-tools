#!/usr/bin/python3
"""Resident, root-only scheduler. Persist the existing nominal-slot state."""
import fcntl
import json
import os
from pathlib import Path
import pwd
import random
import re
import stat
import subprocess
import sys
import time
import tempfile
import uuid
from contextlib import contextmanager
from functools import lru_cache

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scheduler'))
import configuration as sc

cfg = sc.cfg
RUNTIME = Path('/run/server-tools/locks')
STATE = Path('/var/lib/server-tools/scheduler')
BOOTSTRAP = Path('/var/lib/server-tools/bootstrap')
PUBLIC = Path('/var/lib/server-tools/public')
SYNC = Path('/etc/server-tools/config/sync.conf')
READY = RUNTIME / 'scheduler-ready'
BOOL_TRUE = ('true', '1', 'yes', 'on', 'enabled')
PERIODIC_CHECK = 3600


def plain_stat(path, optional=False, mode=None):
    """Metadata only, with the same file/ancestor policy as read_secure."""
    cfg.secure_dir(path.parent)
    try:
        s = path.lstat()
    except FileNotFoundError:
        if not optional:
            raise
        return None
    cfg.check_regular(s)
    if s.st_size > cfg.MAX_BYTES:
        raise OSError('Oversized scheduler input')
    if mode is not None and (stat.S_IMODE(s.st_mode) & ~mode or
                            (s.st_mode & 0o040 and s.st_gid != 0)):
        raise OSError('Unsafe scheduler input mode')
    return (s.st_dev, s.st_ino, s.st_mode, s.st_uid, s.st_gid, s.st_nlink,
            s.st_size, s.st_mtime_ns, s.st_ctime_ns)


def fingerprint(inputs):
    parents = {parent for path, _, _ in inputs for parent in path.parents}
    result = []
    for path in sorted(parents):
        s = path.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_uid != 0 or s.st_mode & 0o022:
            raise OSError('Unsafe scheduler input directory')
        # Directory timestamps change with unrelated state writes.
        result.append((str(path), s.st_dev, s.st_ino, s.st_mode, s.st_uid, s.st_gid))
    result.extend((str(path), plain_stat(path, optional, mode))
                  for path, optional, mode in inputs)
    return tuple(result)


def safe_tree(root, *, nested=False):
    if not nested:
        cfg.secure_dir(root)
    with os.scandir(root) as entries:
        for entry in entries:
            s = entry.stat(follow_symlinks=False)
            if (s.st_uid != 0 or s.st_mode & 0o022 or
                    not (stat.S_ISDIR(s.st_mode) or stat.S_ISREG(s.st_mode))):
                raise OSError('Unsafe framework entry')
            if stat.S_ISDIR(s.st_mode):
                safe_tree(Path(entry.path), nested=True)


def code_inputs():
    return [(ROOT / p, False, None) for p in
            ('scheduler/daemon.py', 'scheduler/configuration.py',
             'scheduler/config-snapshot.py', 'lib/config.py')]


def config_inputs():
    return [(sc.JOBS, False, None), (sc.SETTINGS, False, None),
            *((sc.LOCAL / name, True, 0o600) for name in
              ('scheduler.conf', 'scheduler-groups.conf', 'jobs.local.conf')),
            (sc.IDENTITY, False, 0o600), (PUBLIC / 'device-id', False, None),
            (SYNC, True, 0o600), (PUBLIC / 'branch', False, None),
            (PUBLIC / 'revision', False, None), (ROOT / '.git/HEAD', False, None),
            (READY, False, 0o600)]


def validate_checkout():
    branch = cfg.launcher_branch(SYNC)
    public = cfg.read_secure(PUBLIC / 'branch')[0].strip()
    revision = cfg.read_secure(PUBLIC / 'revision')[0].strip()
    head = cfg.read_secure(ROOT / '.git/HEAD')[0].strip()
    ready = cfg.read_secure(READY, mode=0o600, gid=0)[0].strip()
    if (branch != public or head != 'ref: refs/heads/' + branch or
            not re.fullmatch(r'[0-9a-f]{40,64}', revision) or
            ready != branch + ' ' + revision):
        raise ValueError('Checkout not ready')
    identity = cfg.read_secure(sc.IDENTITY, mode=0o600, gid=0)[0].strip()
    sc.device_delay_factor(identity)
    if identity != cfg.read_secure(PUBLIC / 'device-id')[0].strip():
        raise ValueError('Device identity mismatch')


class PlanCache:
    def __init__(self):
        self.stamp = None
        self.checked = None
        self.plan = None
        self.definitions = None

    def get(self, now):
        inputs = config_inputs()
        before = fingerprint(inputs)
        if (self.plan is not None and before == self.stamp and
                0 <= now - self.checked < PERIODIC_CHECK):
            return self.plan, self.definitions
        # Always securely read and validate after a metadata change, even if
        # the file content might be the same. Never retain a rejected plan.
        self.plan = None
        validate_checkout()
        data, settings = sc.read_inputs()
        plan = sc.resolve_plan(data, settings)
        definitions = list(sc.job_definitions(data[0]))
        if fingerprint(inputs) != before:
            raise OSError('Scheduler configuration changed during read')
        self.stamp, self.checked = before, now
        self.plan, self.definitions = plan, definitions
        return plan, definitions


@lru_cache(maxsize=256)
def cron_fields(schedule):
    bounds = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))
    specs = schedule.split()
    values = [set(sc.expand_cron_field(field, low, high))
              for field, (low, high) in zip(specs, bounds)]
    if 7 in values[4]:
        values[4].add(0)
    return specs, values


def cron_matches(schedule, epoch):
    specs, values = cron_fields(schedule)
    t = time.localtime(epoch)
    if (t.tm_min not in values[0] or t.tm_hour not in values[1] or
            t.tm_mon not in values[3]):
        return False
    dom = t.tm_mday in values[2]
    dow = (t.tm_wday + 1) % 7 in values[4]
    if specs[2] == '*':
        return dow
    if specs[4] == '*':
        return dom
    return dom or dow


def latest_slot(schedule, upper, lower):
    for slot in range(upper, lower, -60):
        if cron_matches(schedule, slot):
            return slot
    return None


def read_numbers(path, count):
    text, _ = cfg.read_secure(path, optional=True, gid=0, mode=0o644)
    if text is None:
        return None
    parts = text.split()
    if len(parts) != count or any(not re.fullmatch(r'[0-9]{1,12}', x) for x in parts):
        return None
    return tuple(map(int, parts))


def write_state(path, *values):
    # Atomic replacement; existing state layout is compatible with rollback.
    cfg.secure_dir(path.parent)
    cfg.read_secure(path, optional=True, gid=0, mode=0o644)
    # This is runtime scheduling state, not a credential/configuration write.
    # Preserve the old non-fsync durability while preventing partial records.
    fd, tmp = tempfile.mkstemp(prefix='.slot-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='ascii') as handle:
            handle.write(' '.join(map(str, values)) + '\n')
        os.replace(tmp, path)
    finally:
        if os.path.lexists(tmp):
            os.unlink(tmp)


def job_directory(job):
    path = STATE / 'jobs' / job
    cfg.secure_dir(path.parent)
    path.mkdir(mode=0o755, exist_ok=True)
    cfg.secure_dir(path)
    return path


def safe_script(script):
    path = Path(script)
    if not path.is_absolute() or ROOT not in path.parents or path.resolve() != path:
        raise OSError('Unsafe job path')
    cfg.secure_dir(path.parent)
    cfg.check_regular(path.lstat())


def launch(job, script, plan, slot, due):
    values = plan['jobs']
    get = lambda key: values[job + '.' + key]
    safe_script(script)
    pwd.getpwnam(get('user'))
    interval = plan['intervals'][job]
    args = ['/usr/bin/systemd-run', '--quiet', '--collect',
            '--unit=server-tools-job-' + job + '-' + str(slot),
            '/usr/bin/bash', str(ROOT / 'scheduler/run-job.sh'), job, script,
            get('user'), get('timeout'), str(interval) if interval is not None else 'null',
            str(due), plan['launch_tokens'][job], str(slot), str(uuid.uuid4()),
            'true' if get('run_telemetry').lower() in BOOL_TRUE else 'false',
            get('expected_duration_s')]
    # Separate transient unit; it retains the runner's shared repository lock,
    # per-job lock, start-time revalidation and independent timeout.
    return subprocess.run(args, check=False, timeout=15).returncode == 0


def pending_slot(schedule, source, offset, delay, now_min, last, last_slot, pending):
    """Choose one outstanding slot, preserving legacy random-delay semantics."""
    if source == 'auto':
        shift = offset // 60 * 60
        slot = latest_slot(schedule, now_min - shift, max(last - shift, last_slot))
        if slot is not None:
            return slot, slot + offset
        if pending and pending[0] > last_slot and pending[1] == pending[0] + offset and cron_matches(schedule, pending[0]):
            return pending
        return None
    if pending and pending[0] > last_slot:
        return pending
    slot = latest_slot(schedule, now_min, max(last, last_slot))
    if slot is not None:
        return slot, slot + random.randint(0, delay)
    return None


def dispatch(plan, definitions, now):
    minute = now - now % 60
    prev = read_numbers(STATE / 'last-dispatch', 1)
    last = prev[0] if prev else minute - 60
    if last > minute:
        last = minute - 60
    last = max(last, minute - 86400)
    next_wake = minute + 60
    for job, _, _, _, _, _, script, *_ in definitions:
        if job not in plan['launch_tokens'] or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', job):
            continue
        try:
            path = job_directory(job)
            last_slot = (read_numbers(path / 'last-scheduled', 1) or (0,))[0]
            pending = read_numbers(path / 'pending', 2)
            delay = plan['delay_plans'][job]
            schedule = plan['jobs'][job + '.schedule']
            selected = pending_slot(schedule, delay['source'], delay['offset_s'] or 0,
                                    int(plan['jobs'][job + '.random_delay']),
                                    minute, last, last_slot, pending)
            if selected is None:
                continue
            if selected != pending:
                write_state(path / 'pending', *selected)
            slot, due = selected
            if due > now:
                next_wake = min(next_wake, due)
                continue
            if launch(job, script, plan, slot, due):
                write_state(path / 'last-scheduled', slot)
                write_state(path / 'last-launch', now)
                (path / 'pending').unlink(missing_ok=True)
                print(f'server-tools scheduler: launched {job} (slot={slot} due={due})', flush=True)
            else:
                print(f'server-tools scheduler: failed to launch {job}; will retry', file=sys.stderr)
        except (OSError, KeyError, ValueError, cfg.ConfigError, subprocess.SubprocessError):
            print(f'server-tools scheduler: job unavailable: {job}', file=sys.stderr)
    if last != minute:
        write_state(STATE / 'last-dispatch', minute)
    return next_wake


@contextmanager
def shared_lock():
    cfg.secure_dir(RUNTIME)
    fd = os.open(RUNTIME / 'repository.lock', os.O_RDWR | os.O_NOFOLLOW)
    try:
        cfg.check_regular(os.fstat(fd))
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        yield fd
    finally:
        os.close(fd)


def report(action):
    # The caller holds the shared repository lock and verified the tree.
    try:
        subprocess.run(['/usr/bin/bash', '-c',
                        'source /opt/server-tools/lib/framework-events.sh; '
                        'if [[ $1 == failure ]]; then '
                        'framework_failure scheduler-runtime SCHEDULER_FAILED "Scheduler configuration unavailable" 1; '
                        'else framework_recovery scheduler-runtime; fi',
                        '_', action], check=False, timeout=15)
    except (OSError, subprocess.SubprocessError):
        pass


def main():
    if os.geteuid() != 0:
        return 1
    # A single resident process, with imported definitions reused until a
    # checkout change. The installed launcher stops us before replacing code.
    cache = PlanCache()
    code = None
    snapshot_minute = None
    snapshot_child = None
    last_error = None
    while True:
        now = int(time.time())
        wake = now - now % 60 + 60
        try:
            with shared_lock() as repo_fd:
                if os.path.lexists(BOOTSTRAP / 'checkout-incomplete'):
                    raise OSError('Incomplete checkout')
                for tree in (ROOT, Path('/etc/server-tools'), STATE, BOOTSTRAP,
                             RUNTIME, Path('/var/log/server-tools')):
                    safe_tree(tree)
                current_code = fingerprint(code_inputs())
                if code is not None and current_code != code:
                    return 1  # systemd restarts, so imports cannot be stale
                code = current_code
                time.tzset()
                try:
                    plan, definitions = cache.get(now)
                except (OSError, KeyError, ValueError, cfg.ConfigError):
                    if READY.is_file():
                        report('failure')
                    raise
                if (BOOTSTRAP / 'framework-events/scheduler-runtime.active').is_file():
                    report('recovery')
                wake = dispatch(plan, definitions, now)
                # The snapshot helper runs only once per minute and only on
                # actual due buckets (including retries); no work before jobs.
                if snapshot_child is not None and snapshot_child.poll() is not None:
                    if snapshot_child.returncode:
                        print('server-tools scheduler: configuration snapshot unavailable', file=sys.stderr)
                    snapshot_child = None
                if snapshot_child is None and snapshot_minute != now // 60:
                    snapshot_minute = now // 60
                    try:
                        import importlib
                        snapshot = importlib.import_module('config-snapshot')
                        if snapshot.due(plan, now):
                            # Keep our shared lock alive in the snapshot child
                            # until it finishes, without waiting for MQTT here.
                            with tempfile.TemporaryFile(mode='w+b', dir=RUNTIME) as data:
                                data.write(json.dumps(plan).encode())
                                data.seek(0)
                                snapshot_child = subprocess.Popen(
                                    ['/usr/bin/python3', '-I', '-B', str(ROOT / 'scheduler/config-snapshot.py')],
                                    stdin=data, pass_fds=(repo_fd,))
                    except (OSError, KeyError, ValueError, cfg.ConfigError):
                        print('server-tools scheduler: configuration snapshot unavailable', file=sys.stderr)
                if last_error is not None:
                    print('server-tools scheduler: configuration recovered', flush=True)
                last_error = None
        except BlockingIOError:
            wake = min(wake, now + 2)
        except (OSError, ValueError, KeyError, cfg.ConfigError) as error:
            cache.plan = None
            reason = error.code if isinstance(error, cfg.ConfigError) else type(error).__name__
            if last_error != reason:
                print(f'server-tools scheduler: dispatch withheld ({reason})', file=sys.stderr)
            last_error = reason
        time.sleep(max(0.1, min(60, wake - time.time())))


if __name__ == '__main__':
    sys.exit(main())
