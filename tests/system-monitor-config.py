#!/usr/bin/python3
"""Offline configuration tests; no production files modified."""
import sys
sys.dont_write_bytecode = True
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('monitor_config', ROOT / 'lib/system-monitor-config.py')
cfg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cfg)
DEFAULTS = (ROOT / 'config/system-monitor-thresholds.conf').read_text()


class ConfigTest(unittest.TestCase):
    def test_create_and_recreate(self):
        local = cfg.reconcile(DEFAULTS, None)
        self.assertEqual(cfg.parse(local), {})
        self.assertEqual(cfg.effective(DEFAULTS, local), cfg.effective(DEFAULTS, ''))
        self.assertEqual(cfg.reconcile(DEFAULTS, local), local)
        self.assertEqual(cfg.reconcile(DEFAULTS, None), local)

    def test_active_preserved(self):
        old = cfg.reconcile(DEFAULTS, None).replace('# ram_used_percent.warning=80', 'ram_used_percent.warning=85 # local')
        changed = DEFAULTS.replace('ram_used_percent.warning=80', 'ram_used_percent.warning=82')
        result = cfg.reconcile(changed, old)
        self.assertIn('ram_used_percent.warning=85 # local', result)
        self.assertEqual(cfg.effective(changed, result)['ram_used_percent']['warning'], 85)

    def test_refresh_comment_and_add_keys(self):
        old = cfg.reconcile(DEFAULTS, None)
        changed = DEFAULTS.replace('ram_used_percent.warning=80', 'ram_used_percent.warning=82') + '\nextra_percent.warning=50\nextra_percent.error=80\nextra_percent.critical=null\n'
        result = cfg.reconcile(changed, old)
        self.assertIn('# ram_used_percent.warning=82', result)
        self.assertIn('# extra_percent.warning=50', result)
        self.assertEqual(cfg.effective(changed, result)['extra_percent']['warning'], 50)
        self.assertEqual(cfg.reconcile(changed, result), result)

    def test_disable_and_fallback(self):
        self.assertIsNone(cfg.effective(DEFAULTS, 'ram_used_percent.critical=null')['ram_used_percent']['critical'])
        self.assertEqual(cfg.effective(DEFAULTS, '# ram_used_percent.warning=85')['ram_used_percent']['warning'], 80)

    def test_read_effective(self):
        with patch.object(cfg, 'read_secure', side_effect=[(DEFAULTS, None),
                           ('ram_used_percent.warning=85\nram_used_percent.critical=null', None)]), \
                patch.object(cfg.os.path, 'lexists', return_value=True):
            self.assertEqual(cfg.read_effective()['ram_used_percent'],
                             {'warning': 85, 'error': 90, 'critical': None})
        with patch.object(cfg, 'read_secure', return_value=(DEFAULTS, None)), \
                patch.object(cfg.os.path, 'lexists', return_value=False):
            self.assertEqual(cfg.read_effective(), cfg.effective(DEFAULTS, ''))

    def test_invalid(self):
        for value in ('ram_used_percent.warning=101', 'ram_used_percent.warning=95', 'unknown.warning=1', 'ram_used_percent.warning=80\nram_used_percent.warning=81', 'ram_used_percent.warning=$(id)'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                cfg.effective(DEFAULTS, value)

if __name__ == '__main__':
    unittest.main()
