#!/usr/bin/python3
"""Offline tests: final permission policy and maintenance invalidation."""
import importlib.util
import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


perm = load('permissions', 'bootstrap/apply-permissions.py')
maintenance = load('maintenance', 'bootstrap/maintenance.py')


class PermissionTests(unittest.TestCase):
    def test_final_policy(self):
        with tempfile.TemporaryDirectory() as name:
            repo = Path(name)
            (repo / 'other.sh').touch()
            (repo / '.git').mkdir()
            (repo / '.git/excluded.sh').touch()
            for steam in (None, 42):
                policy = perm.repository_policy(repo, 621, steam)
                self.assertEqual(policy[repo / 'other.sh'], (621, 0o750))
                self.assertEqual(policy[repo / 'bootstrap/dispatch.sh'], (0, 0o755))
                self.assertEqual(policy[repo / 'lib/framework-events.sh'], (0, 0o600))
                self.assertEqual(policy[repo / 'lib/mqtt.sh'], (621, 0o640))
                self.assertEqual(policy[repo / 'bootstrap/maintenance.py'], (0, 0o600))
                self.assertEqual(policy[repo / 'projects/project-zomboid/service/start-server.sh'],
                                 (0, 0o700) if steam is None else (42, 0o750))
                self.assertNotIn(repo / '.git/excluded.sh', policy)

    def test_compliant_entry_has_no_writes(self):
        path = Path('/synthetic')
        good = SimpleNamespace(st_mode=stat.S_IFREG | 0o640, st_uid=0, st_gid=621, st_nlink=1)
        with patch.object(Path, 'lstat', return_value=good), \
                patch.object(perm.os, 'chmod') as chmod, patch.object(perm.os, 'chown') as chown:
            perm.enforce(path, 621, 0o640)
            chmod.assert_not_called()
            chown.assert_not_called()

    def test_mode_drift_and_symlink(self):
        path = Path('/synthetic')
        bad = SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_uid=0, st_gid=621, st_nlink=1)
        good = SimpleNamespace(st_mode=stat.S_IFREG | 0o640, st_uid=0, st_gid=621, st_nlink=1)
        with patch.object(Path, 'lstat', side_effect=[bad, bad, good]), \
                patch.object(perm.os, 'chmod') as chmod, patch.object(perm.os, 'chown') as chown:
            perm.enforce(path, 621, 0o640)
            chmod.assert_called_once_with(path, 0o640)
            chown.assert_not_called()
        bad.st_mode = stat.S_IFLNK | 0o777
        with patch.object(Path, 'lstat', return_value=bad), self.assertRaises(OSError):
            perm.enforce(path, 621, 0o640)


class MaintenanceTests(unittest.TestCase):
    def test_periodic(self):
        previous = dict(fingerprint='abc', checked_at=100)
        self.assertTrue(maintenance.current(previous, 'abc', 3699))
        self.assertFalse(maintenance.current(previous, 'abc', 3700))
        self.assertFalse(maintenance.current(previous, 'abc', 99))
        self.assertFalse(maintenance.current(previous, 'def', 101))
        self.assertFalse(maintenance.current({}, 'abc', 101))

    def test_metadata_invalidation(self):
        with tempfile.TemporaryDirectory() as name, \
                patch.object(maintenance.grp, 'getgrnam', return_value=SimpleNamespace(gr_gid=621)):
            system = Path(name)
            repo = system / 'repo'
            etc = system / 'etc/server-tools'
            (repo / 'config').mkdir(parents=True)
            (etc / 'config').mkdir(parents=True)
            template = repo / 'config/sync.conf'
            template.write_text('default=1')
            local = etc / 'config/sync.conf'
            def fingerprint():
                return maintenance.fingerprint(repo, etc, system)
            before = fingerprint()
            self.assertEqual(before, fingerprint())
            local.write_text('default=2')
            created = fingerprint()
            self.assertNotEqual(before, created)
            self.assertEqual(created, fingerprint())
            local.chmod(0o600)
            repaired = fingerprint()
            self.assertNotEqual(created, repaired)
            local.unlink()
            self.assertEqual(before, fingerprint())
            template.write_text('default=3')
            self.assertNotEqual(before, fingerprint())

    def test_changed_during_pass_not_recorded(self):
        with patch.object(maintenance, 'fingerprint', return_value='b' * 64), \
                patch.object(sys, 'argv', ['maintenance.py', 'record', 'a' * 64]), \
                patch.object(maintenance.cfg, 'staged') as staged:
            self.assertEqual(maintenance.main(), 0)
            staged.assert_not_called()


if __name__ == '__main__':
    unittest.main()
