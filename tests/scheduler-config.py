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
    def test_nominal_interval(self):
        for schedule, expected in (
            ('*/5 * * * *', 300), ('*/10 * * * *', 600),
            ('* * * * *', 60), ('0,15,30,45 * * * *', 900),
            ('17 * * * *', 3600), ('0 */2 * * *', 7200),
            ('0 4 * * *', 86400), ('*/7 * * * *', None),
            ('0 4 * * 1-5', None), ('0 0,6 * * *', None),
            ('60 * * * *', None),
        ):
            with self.subTest(schedule=schedule):
                self.assertEqual(sc.nominal_interval_seconds(schedule), expected)
    def test_nominal_interval_from_effective_config(self):
        central = path.parents[1] / 'config/jobs.conf'
        _, jobs = sc.defaults(central.read_text(encoding='utf-8'))
        for local, expected in (('', 60),
                                ('# heartbeat.schedule=*/5 * * * *', 60),
                                ('heartbeat.schedule=*/5 * * * *', 300),
                                ('heartbeat.schedule=*/10 * * * *', 600),
                                ('heartbeat.schedule=*/7 * * * *', None)):
            effective = sc.cfg.effective(jobs, local)
            self.assertEqual(sc.nominal_interval_seconds(effective['heartbeat.schedule']), expected)
    def test_credentials(self):
        for value in ("MQTT_PASSWORD='a$b c'","MQTT_PASSWORD=ordinary","MQTT_PASSWORD=\"abc\""):
            sc.cfg.validate_credential_syntax(value,'synthetic')
        for value in ('MQTT_PASSWORD=$HOME','MQTT_PASSWORD=a b','MQTT_PASSWORD=$(id)'):
            with self.assertRaises(sc.cfg.ConfigError):
                sc.cfg.validate_credential_syntax(value,'synthetic')

if __name__ == '__main__':
    unittest.main()
