#!/usr/bin/python3
"""Offline tests for the release channel in sync.conf."""
import sys
sys.dont_write_bytecode = True
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("server_tools_config", ROOT / "lib/config.py")
config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(config)
TARGET = Path("/synthetic/sync.conf")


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
                    "branch=testing\nbranch=main",
                    "branch=$(id)", "branch=testing;id"):
            with self.subTest(raw=raw), self.assertRaises(config.ConfigError):
                self.select(raw)

    def test_unsafe_file(self):
        with patch.object(config, "read_secure", side_effect=config.ConfigError(
                "CONFIG_READ_FAILED", TARGET)):
            with self.assertRaises(config.ConfigError):
                config.launcher_branch(TARGET)

    def test_combined_configuration(self):
        self.assertEqual(self.select("interval_seconds=60\nbranch=development\n"), "development")
        self.assertEqual(self.select("interval_seconds=60\n"), "main")
        self.assertEqual(self.select("# DEPRECATED: branch=testing\n"), "main")

    def test_existing_sync_contract(self):
        self.assertEqual(config.launcher_values(config.LAUNCHER_DEFAULTS, "",
                         "<defaults>", "<local>"), (3600, 300, 120))


if __name__ == "__main__":
    unittest.main()
