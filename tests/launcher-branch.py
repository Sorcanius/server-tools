#!/usr/bin/python3
"""Offline tests for the independent release channel configuration."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("server_tools_config", ROOT / "lib/config.py")
config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(config)
TARGET = Path("/synthetic/branch.conf")


class BranchTest(unittest.TestCase):
    def select(self, raw):
        with patch.object(config, "read_secure", return_value=(raw, None)) as read:
            result = config.launcher_branch(TARGET)
            read.assert_called_once_with(TARGET, optional=True, gid=0, mode=0o600)
            return result

    def test_default(self):
        self.assertEqual(self.select(None), "main")
        self.assertEqual(self.select("# branch=testing\n"), "main")

    def test_allowed(self):
        for name in ("main", "testing", "development"):
            with self.subTest(name=name):
                self.assertEqual(self.select("branch=" + name + "\n"), name)

    def test_invalid(self):
        for raw in ("branch=feature/foo", "branch=--help", "branch=", "branch=MAIN",
                    "branch=testing\nbranch=main", "other=testing",
                    "branch=$(id)", "branch=testing;id"):
            with self.subTest(raw=raw), self.assertRaises(config.ConfigError):
                self.select(raw)

    def test_unsafe_file(self):
        with patch.object(config, "read_secure", side_effect=config.ConfigError(
                "CONFIG_READ_FAILED", TARGET)):
            with self.assertRaises(config.ConfigError):
                config.launcher_branch(TARGET)

    def test_combined_configuration(self):
        target = Path("/synthetic/sync.conf")
        for raw, expected in ((None, "testing"),
                              ("# branch=main\n", "testing"),
                              ("interval_seconds=60\nbranch=development\n", "development"),
                              ("branch=main\n", "main"),
                              ("# DEPRECATED: branch=development\n", "development")):
            with self.subTest(raw=raw), patch.object(config, "read_secure",
                    side_effect=lambda path, **kw: (raw if path == target else "branch=testing\n", None)):
                self.assertEqual(config.launcher_sync_branch(target, TARGET), expected)

    def test_combined_invalid(self):
        for raw in ("branch=invalid", "branch=", "branch=main\nbranch=testing"):
            with self.subTest(raw=raw), patch.object(config, "read_secure",
                    return_value=(raw, None)), self.assertRaises(config.ConfigError):
                config.launcher_sync_branch(Path("/synthetic/sync.conf"), TARGET)

    def test_existing_sync_contract(self):
        self.assertEqual(config.launcher_values(config.LAUNCHER_DEFAULTS, "",
                         "<defaults>", "<local>"), (3600, 300, 120))


if __name__ == "__main__":
    unittest.main()
