#!/usr/bin/python3
"""Skip unchanged successful bootstrap maintenance, not runtime safety checks."""
import grp
from hashlib import sha256
import json
from pathlib import Path
import re
import stat
import sys
import time

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'lib'))
import config as cfg

STATE = Path('/run/server-tools/locks/bootstrap-maintenance.json')
MAX_AGE = 3600


def metadata(path):
    try:
        s = path.lstat()
    except FileNotFoundError:
        return None
    basic = (s.st_dev, s.st_ino, s.st_mode, s.st_uid, s.st_gid, s.st_nlink)
    if stat.S_ISDIR(s.st_mode):
        # Creating temporary files/locks changes directory times even when
        # its policy and its managed contents are unchanged.
        return basic
    return basic + (s.st_size, s.st_mtime_ns, s.st_ctime_ns)


def managed_paths(repo, etc, system):
    config = repo / 'config'
    templates = sorted(config.glob('*.env.example'))
    targets = [
        etc / 'config/sync.conf',
        etc / 'scheduler/scheduler.conf',
        etc / 'scheduler/scheduler-groups.conf',
        etc / 'scheduler/jobs.local.conf',
        etc / 'jobs/system-monitor.conf',
        etc / 'jobs/monitoring.conf',
        etc / 'jobs/pv-forecast/config.conf',
        *(etc / 'credentials' / p.name.removesuffix('.example') for p in templates),
    ]
    paths = {
        *targets, *config.iterdir(), config, repo / 'jobs/pv-forecast/config.conf',
        system / 'etc/logrotate.d/server-tools', system / 'var/lib/dpkg/status',
        system / 'var/lib/server-tools/public/revision',
        system / 'var/lib/server-tools/public/branch',
    }
    for target in targets:
        paths.add(target.with_name('.' + target.name + '.sync.lock'))
        paths.add(target.parent / '.backups' / (target.name + '.bak'))
        paths.add(target.parent / '.backups')
    for path in tuple(paths):
        paths.update(path.parents)
    return sorted(paths)


def fingerprint(repo=ROOT, etc=Path('/etc/server-tools'), system=Path('/')):
    paths = managed_paths(repo, etc, system)
    # No configuration content or secret values are included.
    record = [(str(path), metadata(path)) for path in paths]
    record.append(('account_gid', grp.getgrnam('server-tools').gr_gid))
    return sha256(json.dumps(record, separators=(',', ':')).encode()).hexdigest()


def current(previous, digest, now):
    last = previous.get('checked_at')
    return (previous.get('fingerprint') == digest and type(last) is int
            and 0 <= now - last < MAX_AGE)


def read_state():
    text, _ = cfg.read_secure(STATE, optional=True, gid=0, mode=0o600)
    try:
        record = json.loads(text or '{}')
    except ValueError:
        return {}
    return record if isinstance(record, dict) else {}


def main():
    try:
        if len(sys.argv) not in (2, 3):
            return 1
        digest = fingerprint()
        if sys.argv[1:] == ['check']:
            print('current' if current(read_state(), digest, int(time.time())) else digest)
        elif (len(sys.argv) == 3 and sys.argv[1] == 'record' and
              re.fullmatch(r'[0-9a-f]{64}', sys.argv[2])):
            # A concurrent local edit (or reconciliation itself) must trigger
            # another pass, not be marked as a previously checked configuration.
            if sys.argv[2] == digest:
                cfg.secure_dir(STATE.parent)
                read_state()  # reject insecure state before replacing it
                record = json.dumps(dict(fingerprint=digest, checked_at=int(time.time()))) + '\n'
                with cfg.staged(STATE, record, 0, 0o600) as temporary:
                    Path(temporary).replace(STATE)
        else:
            return 1
    except (OSError, KeyError, cfg.ConfigError, ValueError):
        print('server-tools: maintenance state unavailable; full reconciliation required', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
