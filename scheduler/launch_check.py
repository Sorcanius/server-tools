#!/usr/bin/python3
"""Root-only, metadata-keyed start verification without importing the resolver.

The proof is supplied by the trusted root scheduler, not an authentication
secret or a certificate for untrusted callers. Never evaluate its contents.
"""
from hashlib import sha256
import os
import stat
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_BYTES = 1024 * 1024
MAX_AGE = 3600
VERSION = 'v2'
PROFILES = frozenset(('disabled', 'enabled', 'lxc', 'proxmox'))
HEX = frozenset('0123456789abcdef')
BOOL_VALUES = frozenset(('true', 'false', '1', '0', 'yes', 'no',
                         'on', 'off', 'enabled', 'disabled', 'null'))


def code_inputs(root=ROOT):
    return [(os.path.join(root, name), False, None) for name in
            ('scheduler/daemon.py', 'scheduler/configuration.py',
             'scheduler/config-snapshot.py', 'scheduler/launch_check.py',
             'scheduler/run-job.sh', 'lib/config.py', 'lib/monitoring.py')]


def config_inputs(root=ROOT, etc='/etc/server-tools',
                  public='/var/lib/server-tools/public',
                  runtime='/run/server-tools/locks', fstab='/etc/fstab'):
    inputs = [(os.path.join(root, 'config/jobs.conf'), False, None),
            (os.path.join(root, 'config/scheduler.conf'), False, None),
            (os.path.join(root, 'config/monitoring.conf'), False, None),
            (fstab, True, None),
            *((os.path.join(etc, 'scheduler', name), True, 0o600) for name in
              ('scheduler.conf', 'scheduler-groups.conf', 'jobs.local.conf')),
            (os.path.join(etc, 'device-id'), False, 0o600),
            (os.path.join(public, 'device-id'), False, None),
            (os.path.join(etc, 'config/sync.conf'), True, 0o600),
            (os.path.join(public, 'branch'), False, None),
            (os.path.join(public, 'revision'), False, None),
            (os.path.join(root, '.git/HEAD'), False, None),
            (os.path.join(runtime, 'scheduler-ready'), False, 0o600)]
    # The optional monitoring directory may not have been provisioned if
    # its setup failed. Do not block unrelated jobs merely for its absence.
    # Including it as soon as it exists invalidates both plan and launch proof.
    if os.path.lexists(os.path.join(etc, 'jobs')):
        inputs.append((os.path.join(etc, 'jobs/monitoring.conf'), True, None))
    return inputs


def fingerprint(inputs):
    """Same file/ancestor policy as config.read_secure, no content reads.

    Verify each unique parent once; include ownership, mode and inode of
    directories, but not their times (unrelated atomic writes are common).
    Optional absence is a distinct value and must not hide a missing parent.
    """
    inputs = [(os.fspath(path), optional, mode) for path, optional, mode in inputs]
    parents = set()
    for path, _, _ in inputs:
        if not os.path.isabs(path) or os.path.normpath(path) != path:
            raise OSError('Expected absolute trusted path')
        parent = os.path.dirname(path)
        while parent not in parents:
            parents.add(parent)
            if parent == '/':
                break
            parent = os.path.dirname(parent)
    result = []
    for path in sorted(parents):
        s = os.lstat(path)
        if not stat.S_ISDIR(s.st_mode) or s.st_uid != 0 or s.st_mode & 0o022:
            raise OSError('Unsafe scheduler input directory')
        result.append((path, s.st_dev, s.st_ino, s.st_mode, s.st_uid, s.st_gid))
    for path, optional, mode in inputs:
        try:
            s = os.lstat(path)
        except FileNotFoundError:
            if not optional:
                raise
            result.append((path, None))
            continue
        if (not stat.S_ISREG(s.st_mode) or s.st_uid != 0 or
                s.st_mode & 0o7022 or s.st_nlink != 1 or s.st_size > MAX_BYTES):
            raise OSError('Unsafe scheduler input file')
        if mode is not None and (stat.S_IMODE(s.st_mode) & ~mode or
                                (s.st_mode & 0o040 and s.st_gid != 0)):
            raise OSError('Unsafe scheduler input mode')
        result.append((path, s.st_dev, s.st_ino, s.st_mode, s.st_uid, s.st_gid,
                       s.st_nlink, s.st_size, s.st_mtime_ns, s.st_ctime_ns))
    return tuple(result)


def stamps():
    return fingerprint(code_inputs()), fingerprint(config_inputs())


def is_digest(value):
    return len(value) == 64 and all(char in HEX for char in value)


def digest(job, token, failed_units, profile, checked, code, config):
    # All fields are fixed paths, metadata integers, validated job settings,
    # and a nominal timestamp. A tuple encoding is unambiguous in both
    # processes on the same host, and no secret/config content is exposed.
    return sha256(repr((VERSION, job, token, failed_units, profile, checked,
                        code, config)).encode('utf-8')).hexdigest()


def make_proof(job, token, failed_units, profile, checked, code, config):
    if (not is_digest(token) or failed_units.lower() not in BOOL_VALUES
            or profile not in PROFILES):
        raise ValueError('Invalid launch proof input')
    value = digest(job, token, failed_units, profile, checked, code, config)
    return f'{VERSION}:{checked}:{failed_units}:{profile}:{value}'


def matching_value(job, token, proof, now, code, config):
    """Return exact failed-units value and profile; None means revalidate."""
    if len(proof) > 160 or not is_digest(token):
        return None
    fields = proof.split(':')
    if len(fields) != 5:
        return None
    version, when, failed_units, profile, value = fields
    if (version != VERSION or not when.isascii() or not when.isdecimal()
            or len(when) > 12 or not is_digest(value)
            or failed_units.lower() not in BOOL_VALUES or profile not in PROFILES):
        return None
    checked = int(when)
    if not 0 <= now - checked < MAX_AGE:
        return None
    if value != digest(job, token, failed_units, profile, checked, code, config):
        return None
    return failed_units, profile


def full_check(job, original_stamps):
    # Import the expensive parser only when the proof cannot be reused.
    sys.path.insert(0, os.path.dirname(__file__))
    import configuration as sc
    try:
        # A stale launch cannot cross an unavailable/wrong checkout.
        sc.validate_checkout()
        # The existing content-keyed cache validates exact input bytes and
        # resolver contents; otherwise it performs a full plan resolution.
        plan = sc.read_plan(cached=True)
        if stamps() != original_stamps:
            raise OSError('Scheduler configuration changed during read')
        return (plan['launch_tokens'].get(job, ''),
                plan['jobs'].get('monitoring-system.failed_units', 'null'),
                plan['monitoring_profile'])
    except sc.cfg.ConfigError as exc:
        # No raw input or credentials in the fallback error.
        raise ValueError(exc.code) from None


def verify(job, token, proof):
    code, config = stamps()
    value = matching_value(job, token, proof, int(time.time()), code, config)
    if value is not None and stamps() == (code, config):
        return token, *value
    # Missing/changed/expired proofs cannot authorize anything. Re-read all
    # inputs using the existing secure parser and check for concurrent edits.
    return full_check(job, stamps())


def main():
    if os.geteuid() != 0 or len(sys.argv) != 4:
        return 2
    try:
        job, token, proof = sys.argv[1:]
        if not is_digest(token):
            return 2
        current, failed_units, profile = verify(job, token, proof)
        if profile not in PROFILES:
            return 2
        print(f'{current}|{failed_units}|{profile}')
        return 0
    except (OSError, ValueError, KeyError, TypeError):
        print('server-tools job-runner: scheduler start validation unavailable', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
