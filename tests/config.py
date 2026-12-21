#!/usr/bin/python3
"""Standalone tests; no production files are touched."""
import sys
sys.dont_write_bytecode = True
import importlib.util
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('server_tools_config', ROOT / 'lib/config.py')
cfg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cfg)


class LogicTests(unittest.TestCase):
    def test_create(self):
        defaults = '# Example\ninterval=300\nsecret=""\n'
        local = cfg.reconcile(defaults, None)
        self.assertIn('# interval=300\n', local)
        self.assertIn('# secret=""\n', local)
        self.assertEqual(cfg.parse(local, 'local'), {})
        self.assertEqual(cfg.effective(defaults, local), {'interval': '300', 'secret': ''})
        self.assertEqual(cfg.reconcile(defaults, local), local)

    def test_comment_snapshot_and_override(self):
        local = '# interval=300\nthreshold=85 # local\n'
        defaults = 'interval=200\nthreshold=80\nextra=1\n'
        new = cfg.reconcile(defaults, local)
        self.assertTrue(new.startswith(local))
        self.assertIn('# extra=1\n', new)
        self.assertEqual(cfg.effective(defaults, new), {'interval': '200', 'threshold': '85', 'extra': '1'})
        self.assertEqual(cfg.reconcile(defaults, new), new)

    def test_removed_and_reintroduced(self):
        old = 'retired=7\n# old=9\n'
        new = cfg.reconcile('current=1\n', old)
        self.assertIn('# DEPRECATED: retired=7\n# old=9\n', new)
        again = cfg.reconcile('current=1\nretired=2\n', new)
        self.assertIn('# retired=2\n', again)
        self.assertEqual(cfg.effective('current=1\nretired=2\n', again)['retired'], '2')

    def test_preserve_exact_bytes_and_invalid_value(self):
        for old in ('x=bad', 'x=bad\n\n', '# x=42', 'x="unfinished'):
            self.assertEqual(cfg.reconcile('x=1\n', old), old)
        with self.assertRaises(cfg.ConfigError):
            cfg.effective('x=1\n', 'x="unfinished')

    def test_duplicate(self):
        with self.assertRaises(cfg.ConfigError) as error:
            cfg.effective('x=1\n', 'x=2\nx=3\n')
        self.assertEqual(error.exception.code, 'CONFIG_DUPLICATE_KEY')
        self.assertEqual(error.exception.line, 2)
        self.assertEqual(cfg.reconcile('x=1\n', 'x=2\nx=3\n'), 'x=2\nx=3\n')

    def test_literal_values(self):
        local = "x='literal # value'\ny=\"a\\\"b\"\nz=$(id)\nempty=\n"
        self.assertEqual(cfg.effective('x=a\ny=b\nz=c\nempty=d\n', local),
                         {'x': 'literal # value', 'y': 'a"b', 'z': '$(id)', 'empty': ''})

    def test_redaction(self):
        with self.assertRaises(cfg.ConfigError) as error:
            cfg.effective('password=placeholder\n', 'password="private-secret')
        self.assertNotIn('private-secret', str(error.exception.details('read_aborted')))

    def test_bad_syntax(self):
        for text in ('not an assignment', 'x=1\r\n', 'x=\x00'):
            with self.assertRaises(cfg.ConfigError):
                cfg.reconcile('x=1\n', text)


    def test_launcher_defaults_and_overrides(self):
        self.assertEqual(cfg.launcher_values(cfg.LAUNCHER_DEFAULTS, '# interval_seconds=10\n',
                                            'defaults', 'local'), (3600, 300, 120))
        self.assertEqual(cfg.launcher_values(cfg.LAUNCHER_DEFAULTS, 'interval_seconds="20" # local\n',
                                            'defaults', 'local'), (20, 300, 120))

    def test_launcher_invalid_no_fallback(self):
        for bad in ('interval_seconds=0', 'interval_seconds=1000000',
                    'interval_seconds=abc', 'interval_seconds=',
                    'interval_seconds=1\ninterval_seconds=2'):
            with self.subTest(bad=bad), self.assertRaises(cfg.ConfigError):
                cfg.launcher_values(cfg.LAUNCHER_DEFAULTS, bad, 'defaults', 'local')

    def test_launcher_missing_central_parameter(self):
        with self.assertRaises(cfg.ConfigError) as error:
            cfg.launcher_values('interval_seconds=300\n', '', 'defaults', 'local')
        self.assertEqual(error.exception.code, 'CONFIG_MISSING_VALUE')


@unittest.skipUnless(os.geteuid() == 0, 'Root required for secure filesystem tests')
class FilesystemTests(unittest.TestCase):
    def setUp(self):
        # /root is a trusted parent; never weaken production path checks for tests.
        self.tmp = tempfile.TemporaryDirectory(dir='/root')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.defaults = self.root / 'defaults.conf'
        self.local = self.root / 'local.conf'
        self.backup = self.root / '.backups/local.conf.bak'
        self.defaults.write_text('x=1\n')

    def test_create_update_backup_and_noop(self):
        self.assertEqual(cfg.sync(self.defaults, self.local, 0, 0o600), 'created')
        self.assertFalse(self.backup.exists())
        self.assertEqual(stat.S_IMODE(self.local.stat().st_mode), 0o600)
        original = self.local.read_bytes()
        inode = self.local.stat().st_ino
        self.assertEqual(cfg.sync(self.defaults, self.local, 0, 0o600), 'unchanged')
        self.assertEqual(self.local.stat().st_ino, inode)
        self.defaults.write_text('x=2\ny=3\n')
        self.assertEqual(cfg.sync(self.defaults, self.local, 0, 0o600), 'updated')
        self.assertEqual(self.backup.read_bytes(), original)
        self.assertEqual(stat.S_IMODE(self.backup.stat().st_mode), 0o600)
        backup_inode = self.backup.stat().st_ino
        self.assertEqual(cfg.sync(self.defaults, self.local, 0, 0o600), 'unchanged')
        self.assertEqual(self.backup.stat().st_ino, backup_inode)
        self.local.unlink()
        self.assertEqual(cfg.sync(self.defaults, self.local, 0, 0o600), 'created')
        self.assertIn('# x=2\n', self.local.read_text())
        self.assertEqual(self.backup.stat().st_ino, backup_inode)

    def test_reject_symlink_and_insecure_permissions(self):
        self.local.symlink_to(self.defaults)
        with self.assertRaises(cfg.ConfigError):
            cfg.sync(self.defaults, self.local, 0, 0o600)
        self.local.unlink()
        self.local.write_text('x=2\n')
        self.local.chmod(0o644)
        with self.assertRaises(cfg.ConfigError):
            cfg.sync(self.defaults, self.local, 0, 0o600)
        self.assertEqual(self.local.read_text(), 'x=2\n')

    def test_launcher_recovery_without_checkout(self):
        self.defaults.unlink()
        self.local.write_text('retry_seconds=60\n')
        self.local.chmod(0o600)
        values, diagnostic = cfg.launcher_settings(self.defaults, self.local)
        self.assertEqual(values, (3600, 60, 120))
        self.assertEqual(diagnostic['action'], 'using_recovery_defaults')
        self.local.write_text('retry_seconds=0\n')
        with self.assertRaises(cfg.ConfigError):
            cfg.launcher_settings(self.defaults, self.local)

    def test_launcher_current_defaults_and_local_validation(self):
        self.defaults.write_text(cfg.LAUNCHER_DEFAULTS.replace('3600', '1800'))
        self.local.write_text('# interval_seconds=3600\nnetwork_timeout_seconds=90\n')
        self.local.chmod(0o600)
        self.assertEqual(cfg.launcher_settings(self.defaults, self.local), ((1800, 300, 90), None))
        self.defaults.write_text(cfg.LAUNCHER_DEFAULTS.replace('3600', 'invalid'))
        with self.assertRaises(cfg.ConfigError):
            cfg.launcher_settings(self.defaults, self.local)

    def test_concurrent_edit_detection(self):
        cfg.sync(self.defaults, self.local, 0, 0o600)
        self.defaults.write_text('x=1\ny=3\n')
        real = cfg.current_matches
        changed = False
        def edit(path, before):
            nonlocal changed
            if path == self.local and not changed:
                changed = True
                self.local.write_text('x=42\n')
            return real(path, before)
        with patch.object(cfg, 'current_matches', side_effect=edit):
            with self.assertRaises(cfg.ConfigError) as error:
                cfg.sync(self.defaults, self.local, 0, 0o600)
        self.assertEqual(error.exception.code, 'CONFIG_CONFLICT')
        self.assertEqual(self.local.read_text(), 'x=42\n')
        self.assertFalse(self.backup.exists())



@unittest.skipUnless(os.geteuid() == 0, 'Root required for secure plan-cache filesystem tests')
class PlanCacheFilesystemTests(unittest.TestCase):
    def test_secure_cache_and_invalidation(self):
        spec = importlib.util.spec_from_file_location('scheduler_plan', ROOT / 'scheduler/configuration.py')
        scheduler = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(scheduler)
        with tempfile.TemporaryDirectory(dir='/root') as name:
            repo = Path(name)
            local = repo / 'local'
            local.mkdir(mode=0o700)
            for relative in ('config/jobs.conf', 'config/scheduler.conf',
                             'config/monitoring.conf', 'scheduler/configuration.py',
                             'lib/config.py', 'lib/monitoring.py'):
                target = repo / relative
                target.parent.mkdir(exist_ok=True)
                target.write_bytes((ROOT / relative).read_bytes())
            groups = local / 'scheduler-groups.conf'
            groups.write_text('base=enabled\nmonitoring=lxc\n')
            groups.chmod(0o600)
            identity = local / 'device-id'
            identity.write_text('12345678-1234-4234-8234-123456789abc\n')
            identity.chmod(0o600)
            cache = local / 'plan.json'
            with patch.multiple(scheduler, ROOT=repo, JOBS=repo / 'config/jobs.conf',
                                SETTINGS=repo / 'config/scheduler.conf', LOCAL=local,
                                MONITORING=repo / 'config/monitoring.conf',
                                LOCAL_MONITORING=local / 'monitoring.conf',
                                PLAN_CACHE=cache, IDENTITY=local / 'device-id'):
                original = scheduler.read_plan(cached=True)
                self.assertEqual(cache.stat().st_uid, 0)
                self.assertEqual(cache.stat().st_gid, 0)
                self.assertEqual(stat.S_IMODE(cache.stat().st_mode), 0o600)
                inode = cache.stat().st_ino
                self.assertEqual(scheduler.read_plan(cached=True), original)
                self.assertEqual(cache.stat().st_ino, inode)
                identity.chmod(0o644)
                with self.assertRaises(scheduler.cfg.ConfigError):
                    scheduler.read_plan(cached=True)
                identity.chmod(0o600)
                identity.unlink()
                with self.assertRaises(scheduler.cfg.ConfigError):
                    scheduler.read_plan(cached=True)
                identity.write_text('12345678-1234-4234-8234-123456789abc\n')
                identity.chmod(0o600)
                self.assertEqual(scheduler.read_plan(cached=True), original)
                groups.chmod(0o644)
                with self.assertRaises(scheduler.cfg.ConfigError):
                    scheduler.read_plan(cached=True)
                groups.chmod(0o600)
                groups.write_text('base=disabled\nmonitoring=lxc\n')
                self.assertNotIn('heartbeat', scheduler.read_plan(cached=True)['launch_tokens'])
                cache.unlink()
                other = local / 'unrelated'
                other.write_text('leave unchanged')
                cache.symlink_to(other)
                self.assertEqual(scheduler.read_plan(cached=True), scheduler.read_plan())
                self.assertTrue(cache.is_symlink())
                self.assertEqual(other.read_text(), 'leave unchanged')

if __name__ == '__main__':
    unittest.main(verbosity=2)
