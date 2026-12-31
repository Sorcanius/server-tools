#!/usr/bin/python3
"""Enforce final least-privilege modes without touching compliant entries."""
import grp
import os
from pathlib import Path
import pwd
import stat
import sys

ROOT_EXEC = (
    'bootstrap/apply-permissions.sh',
    'bootstrap/dispatch.sh',
    'bootstrap/manage-server-tools.sh',
    'bootstrap/server-tools-launcher.sh',
    'bootstrap/setup-mqtt-env.sh',
    'bootstrap/setup-logrotate.sh',
    'bootstrap/sync-env.py',
    'scheduler/run-job.sh',
    'bootstrap/install-runtime.sh',
    'jobs/debian-update/run.sh',
    'jobs/mount-check/run.sh',
    'projects/project-zomboid/update/check-update.sh',
    'projects/project-zomboid/tools/fix-permissions.sh',
    'projects/project-zomboid/tools/install-systemd.sh',
    'projects/project-zomboid/tools/shutdown.sh',
    'tools/pi-usb-disk-check/pi-usb-disk-check.sh',
    'jobs/monitoring-smart/run.sh',
    'tools/monitoring-smart/send.sh',
    'jobs/monitoring-proxmox/run.sh',
    'jobs/monitoring-proxmox-storage/run.sh',
    'tools/system-failed/system-failed-reset.sh',
    'tools/system-failed/monitoring-reset.sh',
    'tools/legacy-check/legacy-check.sh',
    'tools/legacy-check/legacy-check.py',
)
# Public, read-only metadata helper; application accounts must be able to
# execute it, but only root may change it (including between Git syncs).
PUBLIC_EXEC = (
    'lib/monitoring-path-probe.py',
)
ROOT_READ = (
    'bootstrap/apply-permissions.py',
    'bootstrap/maintenance.py',
    'bootstrap/launcher-update.py',
    'jobs/monitoring-proxmox/collect.py',
    'config/base-packages.conf',
    'config/jobs.conf',
    'config/scheduler.conf',
    'scheduler/configuration.py',
    'scheduler/daemon.py',
    'scheduler/launch_check.py',
    'scheduler/config-snapshot.py',
    'config/sync.conf',
    'config/logrotate.conf',
    'lib/framework-events.sh',
    'tools/legacy-check/rules.conf',
    'tools/system-failed/reset-targets.py',
    'projects/project-zomboid/systemd/zomboid.service',
    'projects/project-zomboid/systemd/zomboid.socket',
)
SHARED = (
    ('lib/mqtt.sh', 0o640),
    ('lib/output.sh', 0o640),
    ('lib/monitoring.py', 0o640),
    ('lib/monitoring_inventory.py', 0o640),
    ('lib/monitoring_io_events.py', 0o640),
    ('lib/monitoring-collect.py', 0o640),
    ('lib/monitoring-run.sh', 0o640),
    ('config/monitoring.conf', 0o640),
    ('jobs/monitoring-cpu/collect.py', 0o640),
    ('lib/device-id.sh', 0o640),
    ('lib/config.py', 0o640),
    ('config/mqtt.env.example', 0o640),
    ('jobs/pv-forecast/forecast.py', 0o640),
    ('jobs/pv-forecast/config.conf', 0o640),
    ('lib/system-monitor-config.py', 0o640),
    ('config/system-monitor-thresholds.conf', 0o640),
    ('services/pihole-dns2mqtt/pihole-dns2mqtt.sh', 0o750),
)
STEAM = (
    ('projects/project-zomboid/config.conf', 0o640),
    ('projects/project-zomboid/lib/common.sh', 0o640),
    ('projects/project-zomboid/service/start-server.sh', 0o750),
    ('projects/project-zomboid/service/steam-update.txt', 0o640),
)
NO_STEAM = (
    ('projects/project-zomboid/config.conf', 0o600),
    ('projects/project-zomboid/lib/common.sh', 0o600),
    ('projects/project-zomboid/service/start-server.sh', 0o700),
    ('projects/project-zomboid/service/steam-update.txt', 0o600),
)
LOCAL_ROOT = (
    ('/usr/local/sbin/server-tools-launcher', 0o700),
    ('/etc/cron.d/server-tools', 0o600),
    ('/etc/server-tools/config/github.conf', 0o600),
    ('/etc/server-tools/config/sync.conf', 0o600),
    ('/etc/server-tools/scheduler/scheduler-groups.conf', 0o600),
    ('/etc/server-tools/scheduler/jobs.local.conf', 0o600),
    ('/etc/server-tools/scheduler/scheduler.conf', 0o600),
    ('/etc/server-tools/credentials/github.key', 0o600),
    ('/etc/server-tools/credentials/github_known_hosts', 0o600),
    ('/var/log/server-tools/launcher.log', 0o600),
)
LOCAL_DIRS = (
    '/etc/server-tools/config',
    '/etc/server-tools/scheduler',
    '/var/lib/server-tools/bootstrap',
    '/var/lib/server-tools/scheduler',
    '/var/log/server-tools/jobs',
    '/run/server-tools/locks',
)


def enforce(path, gid, mode, *, directory=False, create=False):
    """Check the final mode; repair only drift and verify any repaired entry."""
    try:
        current = path.lstat()
    except FileNotFoundError:
        if not create:
            return
        path.mkdir(mode=mode)
        current = path.lstat()
    is_expected_type = stat.S_ISDIR if directory else stat.S_ISREG
    if not is_expected_type(current.st_mode) or (not directory and current.st_nlink != 1):
        raise OSError(f'Unsafe permissions entry: {path}')
    if (current.st_uid, current.st_gid, stat.S_IMODE(current.st_mode)) == (0, gid, mode):
        return
    if (current.st_uid, current.st_gid) != (0, gid):
        os.chown(path, 0, gid, follow_symlinks=False)
    # chown can clear special mode bits; compare after an owner change.
    if stat.S_IMODE(path.lstat().st_mode) != mode:
        os.chmod(path, mode)
    current = path.lstat()
    if (not is_expected_type(current.st_mode) or
            (current.st_uid, current.st_gid, stat.S_IMODE(current.st_mode)) != (0, gid, mode)):
        raise OSError(f'Unexpected permissions after repair: {path}')


def repository_policy(repo, account_gid, steam_gid):
    """Resolve exceptions before applying the shell baseline."""
    policy = {}
    def fail(error):
        raise error
    for directory, dirs, files in os.walk(repo, onerror=fail, followlinks=False):
        if Path(directory) == repo and '.git' in dirs:
            dirs.remove('.git')
        for filename in files:
            if filename.endswith('.sh'):
                policy[Path(directory) / filename] = (account_gid, 0o750)
    policy.update({repo / filename: (0, 0o755) for filename in ROOT_EXEC + PUBLIC_EXEC})
    policy.update({repo / filename: (0, 0o600) for filename in ROOT_READ})
    policy.update({repo / filename: (account_gid, mode) for filename, mode in SHARED})
    policy.update({repo / filename: (steam_gid, mode) for filename, mode in STEAM}
                  if steam_gid is not None else
                  {repo / filename: (0, mode) for filename, mode in NO_STEAM})
    return policy


def main():
    if os.geteuid() != 0:
        print('server-tools permissions: root required', file=sys.stderr)
        return 1
    try:
        pwd.getpwnam('server-tools')
        account_gid = grp.getgrnam('server-tools').gr_gid
        try:
            pwd.getpwnam('steam')
            steam_gid = grp.getgrnam('steam').gr_gid
        except KeyError:
            steam_gid = None
        repo = Path('/opt/server-tools')
        enforce(repo / '.git', 0, 0o700, directory=True)
        for path, (gid, mode) in repository_policy(repo, account_gid, steam_gid).items():
            enforce(path, gid, mode)
        for path, mode in LOCAL_ROOT:
            enforce(Path(path), 0, mode)
        enforce(Path('/etc/server-tools/credentials/mqtt.env'), account_gid, 0o640)
        for path in LOCAL_DIRS:
            enforce(Path(path), 0, 0o700, directory=True)
        enforce(Path('/run/server-tools/monitoring-cpu'), account_gid, 0o770,
                directory=True, create=True)
        enforce(Path('/run/server-tools/monitoring-io'), account_gid, 0o770,
                directory=True, create=True)
        enforce(Path('/var/lib/server-tools/monitoring-io'), account_gid, 0o770,
                directory=True, create=True)
    except (OSError, KeyError) as error:
        print(f'server-tools permissions: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
