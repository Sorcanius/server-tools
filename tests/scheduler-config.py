#!/usr/bin/python3
import importlib.util
from pathlib import Path
import sys
import unittest
sys.dont_write_bytecode = True
path = Path(__file__).resolve().parents[1] / 'scheduler/configuration.py'
spec = importlib.util.spec_from_file_location('scheduler_configuration', path)
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)

class SchedulerTests(unittest.TestCase):
    def test_defaults(self):
        groups, jobs = sc.defaults('test|base|*/5 * * * *|0|60|server-tools|/opt/server-tools/test.sh')
        self.assertEqual(sc.cfg.effective(groups), {'base':'disabled'})
        self.assertEqual(sc.cfg.effective(groups,'base=enabled')['base'],'enabled')
        self.assertEqual(sc.cfg.effective(jobs)['test.timeout'],'60')
        self.assertIn('# test.timeout="60"', sc.cfg.reconcile(jobs,None))
    def test_schedule(self):
        for value in ('*/5 * * * *','08 0-23 * * 0,7'):
            self.assertTrue(sc.valid_schedule(value))
        for value in ('60 * * * *','*/0 * * * *','1-0 * * * *','* * * *','* * * * 8'):
            self.assertFalse(sc.valid_schedule(value))
    def test_credentials(self):
        for value in ("MQTT_PASSWORD='a$b c'","MQTT_PASSWORD=ordinary","MQTT_PASSWORD=\"abc\""):
            sc.cfg.validate_credential_syntax(value,'synthetic')
        for value in ('MQTT_PASSWORD=$HOME','MQTT_PASSWORD=a b','MQTT_PASSWORD=$(id)'):
            with self.assertRaises(sc.cfg.ConfigError):
                sc.cfg.validate_credential_syntax(value,'synthetic')

if __name__ == '__main__':
    unittest.main()
