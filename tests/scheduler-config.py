#!/usr/bin/python3
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import io
import json
from contextlib import redirect_stdout, redirect_stderr
sys.dont_write_bytecode = True
path = Path(__file__).resolve().parents[1] / 'scheduler/configuration.py'
spec = importlib.util.spec_from_file_location('scheduler_configuration', path)
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)

class SchedulerTests(unittest.TestCase):
    def test_monitoring_profiles(self):
        text = (sc.ROOT / 'config/jobs.conf').read_text()
        g, j = sc.defaults(text)
        defaults = sc.cfg.effective(j)
        self.assertNotIn('proxmox', sc.cfg.effective(g))
        for profile in ('disabled', 'enabled', 'lxc', 'proxmox'):
            groups, jobs, selected = sc.resolve_monitoring_profile(
                sc.cfg.effective(g, 'monitoring=' + profile), defaults, {})
            self.assertEqual(selected, profile)
            self.assertEqual(groups['monitoring'], 'disabled' if profile == 'disabled' else 'enabled')
            self.assertEqual(jobs['monitoring-raid.enabled'], 'false' if profile == 'lxc' else 'true')
            self.assertEqual(jobs['monitoring-smart.enabled'], 'false' if profile == 'lxc' else 'true')
            self.assertEqual(jobs['monitoring-proxmox.enabled'], 'true' if profile == 'proxmox' else 'false')
            self.assertEqual(jobs['monitoring-proxmox-storage.enabled'], 'true' if profile == 'proxmox' else 'false')
            for job in ('cpu', 'memory', 'io', 'filesystem', 'system', 'services', 'inventory'):
                self.assertEqual(jobs['monitoring-' + job + '.enabled'], 'true')
        for profile in ('auto', 'vm', 'garbage'):
            with self.assertRaises(sc.cfg.ConfigError):
                sc.resolve_monitoring_profile({'monitoring':profile}, defaults, {})
        override = {'monitoring-smart.enabled':'true', 'monitoring-system.failed_units':'true',
                    'monitoring-services.enabled':'false'}
        groups, jobs, _ = sc.resolve_monitoring_profile({'monitoring':'lxc'}, defaults, override)
        self.assertEqual(jobs['monitoring-smart.enabled'], 'true')
        self.assertEqual(jobs['monitoring-system.failed_units'], 'true')
        plans = {k[:-9]:{'source':'legacy'} for k in jobs if k.endswith('.schedule')}
        tokens = sc.launch_tokens(text, {**sc.cfg.effective(g), **groups}, jobs, plans)
        jobs['monitoring-system.failed_units'] = 'false'
        changed = sc.launch_tokens(text, {**sc.cfg.effective(g), **groups}, jobs, plans)
        self.assertNotEqual(tokens['monitoring-system'], changed['monitoring-system'])
        groups, jobs, _ = sc.resolve_monitoring_profile({'monitoring':'disabled'}, defaults, override)
        self.assertEqual(sc.launch_tokens(text, {**sc.cfg.effective(g), **groups}, jobs, plans), {})

    def test_read_resolves_and_validates_profiles(self):
        def read(profile, override=''):
            def secure(file, **kwargs):
                file = Path(file)
                if file == sc.JOBS or file == sc.SETTINGS:
                    return file.read_text(), None
                if file.name == 'scheduler-groups.conf':
                    return 'monitoring=' + profile, None
                if file.name == 'jobs.local.conf':
                    return override, None
                return None, None
            output, error = io.StringIO(), io.StringIO()
            with patch.object(sc.cfg, 'read_secure', side_effect=secure), patch.object(sys, 'argv', ['configuration.py', 'read']), redirect_stdout(output), redirect_stderr(error):
                rc = sc.main()
            return rc, output.getvalue(), error.getvalue()
        for profile in ('disabled', 'enabled', 'lxc', 'proxmox'):
            rc, output, error = read(profile)
            self.assertEqual(rc, 0, error)
            data = json.loads(output)
            self.assertEqual(data['monitoring_profile'], profile)
            self.assertEqual('monitoring-proxmox' in data['launch_tokens'], profile == 'proxmox')
            self.assertEqual('monitoring-smart' in data['launch_tokens'], profile in ('enabled', 'proxmox'))
        rc, output, _ = read('lxc', 'monitoring-smart.enabled=true\nmonitoring-system.failed_units=yes')
        self.assertEqual(rc, 0)
        self.assertIn('monitoring-smart', json.loads(output)['launch_tokens'])
        for profile, override in (('auto', ''), ('lxc', 'monitoring-system.failed_units=invalid')):
            rc, _, error = read(profile, override)
            self.assertEqual(rc, 1)
            self.assertIn('CONFIG_INVALID_VALUE', error)

    def test_defaults(self):
        groups, jobs = sc.defaults('test|base|*/5 * * * *|0|60|server-tools|/opt/server-tools/test.sh')
        self.assertEqual(sc.cfg.effective(groups), {'base':'disabled'})
        self.assertEqual(sc.cfg.effective(groups,'base=enabled')['base'],'enabled')
        self.assertEqual(sc.cfg.effective(jobs)['test.timeout'],'60')
        self.assertIn('# test.timeout="60"', sc.cfg.reconcile(jobs,None))
    def test_telemetry_defaults(self):
        central = path.parents[1] / 'config/jobs.conf'
        _, jobs = sc.defaults(central.read_text(encoding='utf-8'))
        values = sc.cfg.effective(jobs)
        self.assertEqual(values['heartbeat.run_telemetry'], 'false')
        self.assertEqual(values['monitoring-cpu.run_telemetry'], 'false')
        self.assertEqual(values['debian-update.run_telemetry'], 'true')
        self.assertEqual(values['pv-forecast.expected_duration_s'], 'null')
        effective = sc.cfg.effective(jobs, 'heartbeat.run_telemetry=true\nheartbeat.expected_duration_s=30')
        self.assertEqual(effective['heartbeat.run_telemetry'], 'true')
        self.assertEqual(effective['heartbeat.expected_duration_s'], '30')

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

    def test_shortest_regular_interval(self):
        for schedule, expected in (
            ('* * * * *', 60), ('*/5 * * * *', 300),
            ('*/7 * * * *', 240), ('0 4 * * *', 86400),
            ('0 4 * * 1,5', 3 * 86400),
            ('0 4 * * 1-5', 86400),
            ('0 4 * * 0,7', 7 * 86400),
            ('0 4 1 * *', 28 * 86400),
            ('0 4 29 2 *', 1461 * 86400),
            ('0 4 31 2 *', None),
            ('0 4 31 2 1', 7 * 86400),
            ('0 4 1 1 *', 365 * 86400),
            ('0 0,6 * * *', 21600),
            ('0 4 * * 8', None),
        ):
            with self.subTest(schedule=schedule):
                self.assertEqual(sc.shortest_regular_interval_seconds(schedule), expected)

    def test_delay_formula(self):
        for interval, expected in ((60,19), (300,98), (1800,553),
                                   (3600,1028), (21600,3600), (86400,5760),
                                   (259200,6646)):
            self.assertEqual(sc.automatic_delay_limit(interval), expected)
        self.assertEqual(sc.automatic_delay_limit(60,0), 0)
        self.assertEqual(sc.automatic_delay_limit(60,7200,1), 59)
        self.assertEqual(sc.automatic_delay_limit(60,7200,sc.Decimal('1.5')), 39)
        self.assertLess(sc.automatic_delay_limit(10**30), 7200)
        for args in ((0,), (60,-1), (60,7200,0), (60,7200,sc.Decimal('NaN')),
                     (60,7200,sc.Decimal('0.9')), (60,7200,1.5)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                sc.automatic_delay_limit(*args)

    def test_device_factor_and_offset(self):
        identity = '12345678-1234-4234-8234-123456789abc'
        expected = int(sc.sha256(identity.encode('ascii')).hexdigest(), 16) % 101
        self.assertEqual(sc.device_delay_factor(identity), expected)
        self.assertTrue(0 <= expected <= 100)
        for identity in ('12345678-1234-1234-8234-123456789abc',
                         '12345678-1234-4234-8234-123456789ABC', 'invalid', None):
            with self.assertRaises(ValueError):
                sc.device_delay_factor(identity)
        self.assertEqual(sc.automatic_offset_seconds(19,80), 15)
        self.assertEqual(sc.automatic_offset_seconds(19,0), 0)
        self.assertEqual(sc.automatic_offset_seconds(19,100), 19)
        with self.assertRaises(ValueError):
            sc.automatic_offset_seconds(19,101)

    def test_shifted_slot(self):
        epoch = 7200
        self.assertEqual(sc.shifted_slot(epoch,756), (6480,7236))
        self.assertEqual(sc.shifted_slot(epoch,19), (7200,7219))
        self.assertEqual(sc.shifted_slot(epoch,0), (7200,7200))
        self.assertEqual(sc.shifted_slot(epoch,120), (7080,7200))
        with self.assertRaises(ValueError):
            sc.shifted_slot(epoch+1,19)
        with self.assertRaises(ValueError):
            sc.shifted_slot(epoch,-1)

    def test_effective_delay_plans(self):
        _, template = sc.defaults('test|base|* * * * *|0|60|server-tools|/opt/server-tools/test.sh')
        jobs = sc.cfg.effective(template)
        settings = {'automatic_delay_enabled':'true', 'asymptotic_time_limit':'7200', 'damping_multiplier':'3'}
        identity = '12345678-1234-4234-8234-123456789abc'
        plan = sc.effective_delay_plans(jobs, {}, settings, identity)['test']
        self.assertEqual(plan, {'source':'auto','max_delay_s':19,
                                'offset_s':sc.automatic_offset_seconds(19,sc.device_delay_factor(identity))})
        for delay in ('0','120'):
            local = {'test.random_delay':delay}
            plan = sc.effective_delay_plans(dict(jobs, **local), local, settings, identity)['test']
            self.assertEqual(plan, {'source':'override','max_delay_s':int(delay),'offset_s':None})
        settings['automatic_delay_enabled'] = 'false'
        self.assertEqual(sc.effective_delay_plans(jobs, {}, settings)['test']['source'], 'legacy')
        settings['damping_multiplier'] = '0.5'
        with self.assertRaises(ValueError):
            sc.effective_delay_plans(jobs, {}, settings)

    def test_launch_tokens(self):
        text = 'test|base|* * * * *|0|60|server-tools|/opt/server-tools/test.sh'
        _, template = sc.defaults(text)
        jobs = sc.cfg.effective(template)
        settings = {'automatic_delay_enabled':'false','asymptotic_time_limit':'7200','damping_multiplier':'3'}
        plans = sc.effective_delay_plans(jobs, {}, settings)
        tokens = sc.launch_tokens(text, {'base':'enabled'}, jobs, plans)
        self.assertIn('test', tokens)
        self.assertEqual(sc.launch_tokens(text, {'base':'disabled'}, jobs, plans), {})
        changed = dict(jobs, **{'test.enabled':'false'})
        self.assertEqual(sc.launch_tokens(text, {'base':'enabled'}, changed, plans), {})
        changed = dict(jobs, **{'test.timeout':'120'})
        self.assertNotEqual(sc.launch_tokens(text, {'base':'enabled'}, changed, plans), tokens)

    def test_credentials(self):
        for value in ("MQTT_PASSWORD='a$b c'","MQTT_PASSWORD=ordinary","MQTT_PASSWORD=\"abc\""):
            sc.cfg.validate_credential_syntax(value,'synthetic')
        for value in ('MQTT_PASSWORD=$HOME','MQTT_PASSWORD=a b','MQTT_PASSWORD=$(id)'):
            with self.assertRaises(sc.cfg.ConfigError):
                sc.cfg.validate_credential_syntax(value,'synthetic')

if __name__ == '__main__':
    unittest.main()
