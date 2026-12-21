#!/usr/bin/python3
"""Exercise the actual unit installation, rollback, and deadline gate off-device."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = (ROOT / 'bootstrap/server-tools-launcher.sh').read_text()
INSTALL = (ROOT / 'bootstrap/install-runtime.sh').read_text()
NAMES = ('server-tools-scheduler.service', 'server-tools-maintenance.service',
         'server-tools-maintenance.timer')
LEGACY = '* * * * * root /usr/local/sbin/server-tools-launcher >> /var/log/server-tools/launcher.log 2>&1'


@unittest.skipUnless(os.geteuid() == 0, 'root-owned isolated fixture requires root')
class RuntimeTests(unittest.TestCase):
    def setUp(self):
        # A non-world-writable parent is required by the real safe_path.
        self.temp = tempfile.TemporaryDirectory(dir=Path.home(), prefix='server-tools-test-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        for directory in ('etc/systemd/system', 'etc/cron.d', 'run/systemd/system',
                          'run/server-tools/locks', 'var/lib/server-tools/public',
                          'var/lib/server-tools/bootstrap', 'usr/local/sbin',
                          'usr/local/lib/server-tools', 'etc/server-tools/config',
                          'opt/server-tools/bootstrap/systemd', 'opt/server-tools/config',
                          'opt/server-tools/.git'):
            (self.base / directory).mkdir(parents=True, exist_ok=True)
        for name in NAMES:
            shutil.copyfile(ROOT / 'bootstrap/systemd' / name,
                            self.base / 'opt/server-tools/bootstrap/systemd' / name)
        self.write('usr/local/sbin/server-tools-launcher', 'readonly scheduler_runtime_version=1\n')
        self.write('var/lib/server-tools/public/branch', 'development\n')
        self.write('var/lib/server-tools/public/revision', 'a'*40+'\n')
        self.write('etc/cron.d/server-tools', self.map_paths(LEGACY)+'\n')

    def write(self, name, data):
        p = self.base / name
        p.write_text(data)
        p.chmod(0o600)
        return p

    def map_paths(self, source):
        # Only known absolute fixture paths; systemctl is mocked below.
        for prefix in ('/opt/server-tools', '/etc/systemd/system', '/etc/cron.d',
                       '/run/systemd/system', '/run/server-tools',
                       '/var/lib/server-tools', '/usr/local/sbin/server-tools-launcher',
                       '/usr/local/lib/server-tools', '/etc/server-tools'):
            source = source.replace(prefix, str(self.base)+prefix)
        return source

    def run_shell(self, source, check=True, *args):
        env = dict(os.environ, TEST_ROOT=str(self.base))
        prefix = '''
        systemctl() {
            printf '%s\\n' "$*" >> "$TEST_ROOT/calls"
            if [[ "$*" == "start server-tools-maintenance.timer" ]]; then
                [[ ! -e "$TEST_ROOT/fail-timer" ]]
            elif [[ "$*" == "is-active --quiet server-tools-maintenance.timer" ]]; then
                [[ ! -e "$TEST_ROOT/fail-timer-active" ]]
            elif [[ "$*" == "start --no-block server-tools-scheduler.service" ]]; then
                [[ ! -e "$TEST_ROOT/etc/cron.d/server-tools" &&
                   -f "$TEST_ROOT/run/server-tools/locks/scheduler-ready" ]]
            elif [[ "$*" == "enable --now cron" ]]; then
                [[ ! -e "$TEST_ROOT/etc/systemd/system/server-tools-scheduler.service" &&
                   -f "$TEST_ROOT/etc/cron.d/server-tools" ]]
            fi
        }
        export -f systemctl
        '''
        return subprocess.run(['bash', '-eu', '-o', 'pipefail', '-c', prefix+source, 'test', *args],
                              env=env, text=True, capture_output=True, check=check)

    def test_install_then_rollback(self):
        self.run_shell(self.map_paths(INSTALL))
        self.assertFalse((self.base / 'etc/cron.d/server-tools').exists())
        for name in NAMES:
            self.assertTrue((self.base / 'etc/systemd/system' / name).is_file())
        self.assertEqual((self.base / 'run/server-tools/locks/scheduler-ready').read_text(),
                         'development '+'a'*40+'\n')
        # A second installation is idempotent and need not reload unchanged units.
        self.run_shell(self.map_paths(INSTALL))
        calls = (self.base / 'calls').read_text()
        self.assertEqual(calls.count('daemon-reload'), 1)
        safe_path = LAUNCHER[LAUNCHER.index('safe_path(){'):LAUNCHER.index('safe_tree(){')]
        rollback = LAUNCHER[LAUNCHER.index('restore_legacy_trigger(){'):
                            LAUNCHER.index('if [[ ! -f "$target/scheduler/daemon.py"')]
        self.run_shell(self.map_paths('runtime=/run/server-tools\ndie(){ exit 1; }\n'
                                     +safe_path+rollback+'restore_legacy_trigger\n'))
        self.assertEqual((self.base / 'etc/cron.d/server-tools').read_text(),
                         self.map_paths(LEGACY)+'\n')
        self.assertFalse((self.base / 'run/server-tools/locks/scheduler-ready').exists())
        for name in NAMES:
            self.assertFalse((self.base / 'etc/systemd/system' / name).exists())

    def test_unmanaged_cron_and_unit_refused(self):
        self.write('etc/cron.d/server-tools', '* * * * * root /bin/true\n')
        self.assertNotEqual(self.run_shell(self.map_paths(INSTALL), False).returncode, 0)
        self.assertEqual((self.base / 'etc/cron.d/server-tools').read_text(), '* * * * * root /bin/true\n')
        self.write('etc/cron.d/server-tools', self.map_paths(LEGACY)+'\n')
        self.write('etc/systemd/system/server-tools-scheduler.service', '[Service]\nExecStart=/bin/true\n')
        self.assertNotEqual(self.run_shell(self.map_paths(INSTALL), False).returncode, 0)
        self.assertTrue((self.base / 'etc/cron.d/server-tools').exists())
        self.assertFalse((self.base / 'calls').exists())

    def test_timer_failure_retains_cron(self):
        for failure in ('fail-timer', 'fail-timer-active'):
            marker = self.write(failure, '')
            self.assertNotEqual(self.run_shell(self.map_paths(INSTALL), False).returncode, 0)
            self.assertTrue((self.base / 'etc/cron.d/server-tools').exists())
            self.assertFalse((self.base / 'run/server-tools/locks/scheduler-ready').exists())
            marker.unlink()
        self.run_shell(self.map_paths(INSTALL))
        self.assertFalse((self.base / 'etc/cron.d/server-tools').exists())

    def test_periodic_lock_contention_is_not_failure(self):
        lock = LAUNCHER[LAUNCHER.index('if ! flock -n 9; then'):
                        LAUNCHER.index('if [[ ${1:-} != --check-config') ]
        script = 'flock(){ return 1; }\ndie(){ exit 1; }\n' + lock + 'exit 42\n'
        for argument, expected in (('', 0), ('--maintenance', 0), ('--sync-now', 1),
                                   ('--repair-sync', 1), ('--check-config', 1)):
            self.assertEqual(self.run_shell(script, False, argument).returncode, expected)

    def test_deadline_gate(self):
        (self.base / 'etc/cron.d/server-tools').unlink()
        gate = self.base / 'run/server-tools/locks/maintenance-next'
        now = int(time.time())
        safe_path = LAUNCHER[LAUNCHER.index('safe_path(){'):LAUNCHER.index('safe_tree(){')]
        check = LAUNCHER[LAUNCHER.index('if [[ ${1:-} == --maintenance'):
                         LAUNCHER.index('safe_path /opt\n')]
        script = self.map_paths('runtime=/run/server-tools\nstate=/var/lib/server-tools/bootstrap\n'
                                'gate="$runtime/locks/maintenance-next"\ndie(){ exit 1; }\n'
                                +safe_path+'maintenance_signature(){ printf "%s\\n" current; }\n'
                                +check+'exit 42\n')
        for data, expected in ((f'{now-1}\n{now+300}\ncurrent\n', 0),
                               (f'{now-1}\n{now+300}\nchanged\n', 42),
                               (f'{now-300}\n{now-1}\ncurrent\n', 42)):
            self.write('run/server-tools/locks/maintenance-next', data)
            self.assertEqual(self.run_shell(script, False, '--maintenance').returncode, expected)
        self.write('run/server-tools/locks/maintenance-next', f'{now-1}\n{now+300}\ncurrent\n')
        self.write('var/lib/server-tools/bootstrap/checkout-incomplete', '')
        self.assertEqual(self.run_shell(script, False, '--maintenance').returncode, 42)


if __name__ == '__main__':
    unittest.main()
