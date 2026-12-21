#!/usr/bin/python3
"""Offline launcher update tests with a synthetic repository and installed pair."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('updater', ROOT / 'bootstrap/launcher-update.py')
updater = importlib.util.module_from_spec(spec)
spec.loader.exec_module(updater)


@unittest.skipUnless(os.geteuid() == 0, 'root-owned isolated fixture requires root')
class UpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.home(), prefix='server-tools-update-')
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.repo = self.base / 'repo'
        for directory in ('repo/bootstrap', 'repo/config', 'repo/lib', 'state',
                          'installed/sbin', 'installed/lib', 'locks'):
            (self.base / directory).mkdir(parents=True, mode=0o700)
        for name in ('bootstrap/server-tools-launcher.sh', 'lib/config.py', 'config/sync.conf'):
            shutil.copyfile(ROOT / name, self.repo / name)
        self.git('init', '-q', '-b', 'development')
        self.git('remote', 'add', 'origin', 'https://github.com/Sorcanius/server-tools.git')
        self.commit_sources()
        self.state = self.base / 'state'
        self.local = self.base / 'sync.conf'
        self.local.write_text('branch=development\n')
        self.local.chmod(0o600)
        self.library = self.base / 'installed/lib/config.py'
        self.launcher = self.base / 'installed/sbin/server-tools-launcher'
        self.library.write_text('# previous configuration helper\n')
        self.library.chmod(0o600)
        self.launcher.write_text('#!/bin/bash\n# previous launcher\n')
        self.launcher.chmod(0o700)
        self.old = (self.library.read_text(), self.launcher.read_text())

    def git(self, *args):
        return subprocess.check_output(
            ['git', '-C', str(self.repo), '-c', 'user.name=Tests',
             '-c', 'user.email=tests@example.invalid', *args], stderr=subprocess.DEVNULL)

    def commit_sources(self):
        self.git('add', '.')
        self.git('commit', '-qm', 'synthetic release')
        self.git('update-ref', 'refs/remotes/origin/development', 'HEAD')

    def update(self, automatic=True):
        return updater.update(self.repo, self.state, self.local,
                              self.library, self.launcher, automatic=automatic)

    def installed(self):
        return self.library.read_text(), self.launcher.read_text()

    def test_update_then_noop(self):
        self.assertEqual(self.update(), 'updated')
        self.assertEqual(self.installed(), ((self.repo / 'lib/config.py').read_text(),
                                            (self.repo / 'bootstrap/server-tools-launcher.sh').read_text()))
        backup = self.state / 'launcher-backup.json'
        self.assertEqual(json.loads(backup.read_text()),
                         {'config.py': self.old[0], 'server-tools-launcher': self.old[1]})
        paths = (self.library, self.launcher, backup)
        self.assertEqual([p.stat().st_mode & 0o777 for p in paths], [0o600, 0o700, 0o600])
        before = [p.stat().st_ino for p in paths]
        self.assertEqual(self.update(), 'current')
        self.assertEqual([p.stat().st_ino for p in paths], before)

    def test_opt_out_and_manual(self):
        self.local.write_text('branch=development\nautomatic_launcher_update=false\n')
        self.assertEqual(self.update(), 'disabled')
        self.assertEqual(self.installed(), self.old)
        self.assertEqual(self.update(automatic=False), 'updated')

    def test_invalid_policy(self):
        self.local.write_text('automatic_launcher_update=maybe\n')
        with self.assertRaises(updater.UpdateError):
            self.update()
        self.assertEqual(self.installed(), self.old)

    def test_manual_recovery_invalid_sync_config(self):
        self.local.write_text('branch=invalid\n')
        with self.assertRaises(subprocess.SubprocessError):
            self.update()
        self.assertEqual(self.installed(), self.old)
        self.assertEqual(self.update(automatic=False), 'updated')

    def test_uncommitted_and_incomplete_rejected(self):
        src = self.repo / 'bootstrap/server-tools-launcher.sh'
        src.write_text(src.read_text()+'\n# uncommitted\n')
        with self.assertRaises(updater.UpdateError):
            self.update()
        self.commit_sources()
        (self.state / 'checkout-incomplete').touch()
        with self.assertRaises(updater.UpdateError):
            self.update()
        self.assertEqual(self.installed(), self.old)

    def test_invalid_candidate(self):
        (self.repo / 'bootstrap/server-tools-launcher.sh').write_text('if then\n')
        self.commit_sources()
        with self.assertRaises(subprocess.SubprocessError):
            self.update()
        self.assertEqual(self.installed(), self.old)
        self.assertFalse((self.state / 'launcher-backup.json').exists())

    def test_unsafe_destination(self):
        self.launcher.unlink()
        self.launcher.symlink_to(self.repo / 'bootstrap/server-tools-launcher.sh')
        with self.assertRaises(updater.cfg.ConfigError):
            self.update()
        self.assertTrue(self.launcher.is_symlink())
        self.assertEqual(self.library.read_text(), self.old[0])

    def test_rollback_after_second_replace_failure(self):
        original = updater.replace
        def fail_second(staged, destination):
            if destination == self.launcher:
                raise OSError('synthetic write failure')
            original(staged, destination)
        with patch.object(updater, 'replace', side_effect=fail_second), self.assertRaises(OSError):
            self.update()
        self.assertEqual(self.installed(), self.old)

    def test_initial_install(self):
        self.library.unlink()
        self.launcher.unlink()
        self.assertEqual(self.update(automatic=False), 'updated')
        self.assertFalse((self.state / 'launcher-backup.json').exists())

    def test_legacy_dispatch_inherits_shared_repo_lock_not_launcher_fd(self):
        script = """
        umask 077
        exec 9>"$1/launcher.lock"
        flock -x 9
        exec 8<>"$1/repository.lock"
        flock -s 8
        python3 -B -c "$2" "$1" 9>&-
        """
        code = ("import importlib.util, pathlib, sys;"
                "s=importlib.util.spec_from_file_location('u', " +
                repr(str(ROOT / 'bootstrap/launcher-update.py')) + ");"
                "u=importlib.util.module_from_spec(s);s.loader.exec_module(u);"
                "u.require_locks(pathlib.Path(sys.argv[1]))")
        subprocess.run(['bash', '-ec', script, 'test', str(self.base / 'locks'), code],
                       check=True, timeout=5)
        with self.assertRaises(OSError):
            updater.require_locks(self.base / 'locks')


if __name__ == '__main__':
    unittest.main()
