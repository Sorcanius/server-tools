#!/usr/bin/python3
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import io
import json
import tempfile
from contextlib import contextmanager, redirect_stdout, redirect_stderr
from types import SimpleNamespace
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
        tokens = sc.launch_tokens(text, {**sc.cfg.effective(g), **groups}, jobs, plans, 'lxc')
        jobs['monitoring-system.failed_units'] = 'false'
        changed = sc.launch_tokens(text, {**sc.cfg.effective(g), **groups}, jobs, plans, 'lxc')
        self.assertNotEqual(tokens['monitoring-system'], changed['monitoring-system'])
        groups, jobs, _ = sc.resolve_monitoring_profile({'monitoring':'disabled'}, defaults, override)
        self.assertEqual(sc.launch_tokens(text, {**sc.cfg.effective(g), **groups}, jobs, plans, 'disabled'), {})

    def test_read_resolves_and_validates_profiles(self):
        def read(profile, override='', smart='["/dev/sda"]', delay_override=None):
            def secure(file, **kwargs):
                file = Path(file)
                if file in (sc.JOBS, sc.SETTINGS, sc.MONITORING):
                    return file.read_text(), None
                if file == sc.IDENTITY:
                    return '12345678-1234-4234-8234-123456789abc', None
                if file == sc.LOCAL / 'scheduler.conf':
                    return delay_override, None
                if file.name == 'scheduler-groups.conf':
                    return 'monitoring=' + profile, None
                if file.name == 'jobs.local.conf':
                    return override, None
                if file == sc.LOCAL_MONITORING:
                    return "smart_devices='" + smart + "'", None
                return None, None
            output, error = io.StringIO(), io.StringIO()
            with patch.object(sc.grp, 'getgrnam', return_value=SimpleNamespace(gr_gid=621)), patch.object(sc.cfg, 'read_secure', side_effect=secure), patch.object(sys, 'argv', ['configuration.py', 'read']), redirect_stdout(output), redirect_stderr(error):
                rc = sc.main()
            return rc, output.getvalue(), error.getvalue()
        for profile in ('disabled', 'enabled', 'lxc', 'proxmox'):
            rc, output, error = read(profile)
            self.assertEqual(rc, 0, error)
            data = json.loads(output)
            self.assertEqual(data['monitoring_profile'], profile)
            self.assertEqual(data['delay_plans']['monitoring-cpu']['source'], 'auto')
            self.assertEqual('monitoring-proxmox' in data['launch_tokens'], profile == 'proxmox')
            self.assertEqual('monitoring-smart' in data['launch_tokens'], profile in ('enabled', 'proxmox'))
        rc, output, error = read('lxc', delay_override='automatic_delay_enabled=false')
        self.assertEqual(rc, 0, error)
        self.assertEqual(json.loads(output)['delay_plans']['monitoring-cpu']['source'], 'legacy')
        rc, output, _ = read('lxc', 'monitoring-smart.enabled=true\nmonitoring-system.failed_units=yes')
        self.assertEqual(rc, 0)
        self.assertIn('monitoring-smart', json.loads(output)['launch_tokens'])
        for profile in ('enabled', 'proxmox', 'lxc'):
            rc, output, error = read(profile, 'monitoring-smart.enabled=true', '[]')
            self.assertEqual(rc, 0, error)
            plan = json.loads(output)
            self.assertNotIn('monitoring-smart', plan['launch_tokens'])
            self.assertEqual(plan['jobs']['monitoring-smart.enabled'], 'false')
            self.assertIn('monitoring-cpu', plan['launch_tokens'])
        rc, output, error = read('enabled', '', 'invalid')
        self.assertEqual(rc, 0, error)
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
        tokens = sc.launch_tokens(text, {'base':'enabled'}, jobs, plans, 'disabled')
        self.assertIn('test', tokens)
        self.assertEqual(sc.launch_tokens(text, {'base':'disabled'}, jobs, plans, 'disabled'), {})
        changed = dict(jobs, **{'test.enabled':'false'})
        self.assertEqual(sc.launch_tokens(text, {'base':'enabled'}, changed, plans, 'disabled'), {})
        changed = dict(jobs, **{'test.timeout':'120'})
        self.assertNotEqual(sc.launch_tokens(text, {'base':'enabled'}, changed, plans, 'disabled'), tokens)

    def test_credentials(self):
        for value in ("MQTT_PASSWORD='a$b c'","MQTT_PASSWORD=ordinary","MQTT_PASSWORD=\"abc\""):
            sc.cfg.validate_credential_syntax(value,'synthetic')
        for value in ('MQTT_PASSWORD=$HOME','MQTT_PASSWORD=a b','MQTT_PASSWORD=$(id)'):
            with self.assertRaises(sc.cfg.ConfigError):
                sc.cfg.validate_credential_syntax(value,'synthetic')


class PlanCacheTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cache = Path(temp.name) / 'plan.json'
        self.files = {
            sc.JOBS: sc.JOBS.read_text(),
            sc.SETTINGS: sc.SETTINGS.read_text(),
            sc.LOCAL / 'scheduler.conf': 'automatic_delay_enabled=true',
            sc.LOCAL / 'scheduler-groups.conf': 'base=enabled\nmonitoring=lxc',
            sc.LOCAL / 'jobs.local.conf': '',
            sc.IDENTITY: '12345678-1234-4234-8234-123456789abc',
            sc.ROOT / 'scheduler/configuration.py': 'resolver code',
            sc.ROOT / 'lib/config.py': 'library code',
            sc.ROOT / 'lib/monitoring.py': 'monitoring code',
            sc.MONITORING: sc.MONITORING.read_text(),
            sc.FSTAB: '/dev/sda1 / ext4 defaults 0 1\n',
            sc.LOCAL_MONITORING: "smart_devices='" + json.dumps(["/dev/sda"]) + "'",

        }
        self.unsafe = set()
        self.reads = []

        def secure(file, **kwargs):
            self.reads.append((file, kwargs))
            if file in self.unsafe:
                raise sc.cfg.ConfigError('CONFIG_READ_FAILED', file)
            if file == self.cache:
                return (file.read_text() if file.exists() else None), None
            return self.files.get(file), None

        @contextmanager
        def stage(file, data, gid, mode):
            self.assertEqual((gid, mode), (0, 0o600))
            tmp = file.with_name('.staged')
            tmp.write_text(data)
            yield tmp
            tmp.unlink(missing_ok=True)

        for patcher in (patch.object(sc, 'PLAN_CACHE', self.cache),
                        patch.object(sc.grp, 'getgrnam', return_value=SimpleNamespace(gr_gid=621)),
                        patch.object(sc.os, 'geteuid', return_value=0),
                        patch.object(sc.cfg, 'read_secure', side_effect=secure),
                        patch.object(sc.cfg, 'secure_dir'),
                        patch.object(sc.cfg, 'staged', side_effect=stage)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_identical_cached_plan_and_secure_reads(self):
        expected = sc.read_plan()
        self.assertFalse(self.cache.exists())
        self.assertEqual(sc.read_plan(cached=True), expected)
        self.assertTrue(self.cache.exists())
        self.reads.clear()
        before = self.cache.read_bytes()
        with patch.object(sc, 'resolve_plan', side_effect=AssertionError('cache miss')), \
                patch.object(sc, 'publish_plan_cache') as publish:
            self.assertEqual(sc.read_plan(cached=True), expected)
            publish.assert_not_called()
        self.assertEqual(self.cache.read_bytes(), before)
        for file in self.files:
            self.assertIn(file, [p for p, _ in self.reads])
        for file, kwargs in self.reads:
            if file in (sc.IDENTITY, sc.LOCAL / 'scheduler.conf',
                         sc.LOCAL / 'scheduler-groups.conf', sc.LOCAL / 'jobs.local.conf',
                         self.cache):
                self.assertEqual((kwargs['gid'], kwargs['mode']), (0, 0o600))

    def test_changed_inputs_and_code_force_resolution(self):
        baseline = sc.read_plan(cached=True)
        for file, change in (
                (sc.LOCAL / 'jobs.local.conf', 'heartbeat.timeout=30'),
                (sc.LOCAL / 'scheduler-groups.conf', 'base=disabled\nmonitoring=enabled'),
                (sc.LOCAL / 'scheduler.conf', 'automatic_delay_enabled=false'),
                (sc.SETTINGS, self.files[sc.SETTINGS] + '\n# new default'),
                (sc.JOBS, self.files[sc.JOBS] + '\n# new job definition'),
                (sc.ROOT / 'scheduler/configuration.py', 'new resolver'),
                (sc.ROOT / 'lib/config.py', 'new library'),
                (sc.IDENTITY, '87654321-4321-4321-8321-cba987654321')):
            with self.subTest(file=file):
                old = self.files[file]
                self.files[file] = change
                with patch.object(sc, 'resolve_plan', wraps=sc.resolve_plan) as resolve:
                    actual = sc.read_plan(cached=True)
                    resolve.assert_called_once()
                self.assertEqual(actual, sc.read_plan())
                self.files[file] = old
                self.assertEqual(sc.read_plan(cached=True), baseline)

    def test_invalid_or_unsafe_inputs_do_not_use_cache(self):
        expected = sc.read_plan(cached=True)
        before = self.cache.read_bytes()
        file = sc.LOCAL / 'jobs.local.conf'
        self.files[file] = 'heartbeat.timeout=oops'
        with self.assertRaises(sc.cfg.ConfigError):
            sc.read_plan(cached=True)
        self.assertEqual(self.cache.read_bytes(), before)
        self.files[file] = ''
        self.unsafe.add(file)
        with self.assertRaises(sc.cfg.ConfigError):
            sc.read_plan(cached=True)
        self.unsafe.clear()
        self.assertEqual(sc.read_plan(cached=True), expected)

    def test_smart_configuration_changes_invalidate_plan(self):
        self.files[sc.LOCAL / 'scheduler-groups.conf'] = 'monitoring=enabled'
        initial = sc.read_plan(cached=True)
        self.assertIn('monitoring-smart', initial['launch_tokens'])
        self.files[sc.LOCAL_MONITORING] = "smart_devices='[]'"
        disabled = sc.read_plan(cached=True)
        self.assertNotIn('monitoring-smart', disabled['launch_tokens'])
        self.assertIn('monitoring-cpu', disabled['launch_tokens'])
        self.assertFalse(sc.read_job_inventory()['monitoring-smart']['enabled'])
        self.files[sc.LOCAL_MONITORING] = "smart_devices='invalid'"
        self.assertIn('monitoring-smart', sc.read_plan(cached=True)['launch_tokens'])
        self.files[sc.LOCAL_MONITORING] = "smart_devices='[]'"
        self.unsafe.add(sc.LOCAL_MONITORING)
        self.assertIn('monitoring-smart', sc.read_plan(cached=True)['launch_tokens'])

    def test_conditional_jobs_and_precedence(self):
        self.files[sc.LOCAL / 'scheduler-groups.conf'] = 'base=enabled\nmonitoring=enabled'
        self.files[sc.LOCAL_MONITORING] = ''
        self.files[sc.FSTAB] = ('/dev/sda1 / ext4 defaults 0 1\n'
                                '/dev/sda2 none swap sw 0 0\n'
                                '/dev/cdrom /media/cdrom udf,iso9660 user,noauto 0 0\n')
        self.files[sc.LOCAL / 'jobs.local.conf'] = '\n'.join(
            job + '.enabled=true' for job in sc.CONDITIONAL_JOBS)
        plan = sc.read_plan(cached=True)
        for job in sc.CONDITIONAL_JOBS:
            self.assertNotIn(job, plan['launch_tokens'])
            self.assertEqual(plan['activation_reasons'][job], 'no_targets')
            self.assertFalse(sc.read_job_inventory()[job]['enabled'])
        self.assertIn('monitoring-filesystem', plan['launch_tokens'])

        self.files[sc.LOCAL_MONITORING] = (
            'smart_devices=\'["/dev/nonexistent"]\'\n'
            'paths=\'["/does/not/exist"]\'\n'
            'services=\'{"missing.service":"active"}\'')
        self.files[sc.FSTAB] += '/dev/not-present /mnt/missing ext4 defaults 0 0\n'
        plan = sc.read_plan(cached=True)
        for job in sc.CONDITIONAL_JOBS:
            self.assertIn(job, plan['launch_tokens'])
            self.assertEqual(plan['activation_reasons'][job], 'enabled')
        self.assertEqual(plan['monitoring_targets']['monitoring-paths'], {'/does/not/exist': 'warning'})
        self.assertEqual(plan['monitoring_targets']['monitoring-services'], {'missing.service': 'active'})

        self.files[sc.LOCAL / 'jobs.local.conf'] = 'monitoring-paths.enabled=false'
        self.files[sc.LOCAL / 'scheduler-groups.conf'] = 'base=disabled\nmonitoring=lxc'
        plan = sc.read_plan(cached=True)
        self.assertEqual(plan['activation_reasons']['monitoring-smart'], 'job_disabled')
        self.assertEqual(plan['activation_reasons']['monitoring-paths'], 'job_disabled')
        self.assertEqual(plan['activation_reasons']['mount-check'], 'group_disabled')
        self.assertIn('monitoring-services', plan['launch_tokens'])

    def test_identical_target_duplicates_keep_jobs_enabled(self):
        self.files[sc.LOCAL / 'scheduler-groups.conf'] = 'base=enabled\nmonitoring=enabled'
        self.files[sc.LOCAL_MONITORING] = (
            'paths=\'{"/marker":"warning","/marker":"warning"}\'\n'
            'path_users=\'{"/marker":"appuser","/marker":"appuser"}\'\n'
            'services=\'{"test.service":"active","test.service":"active"}\'\n'
            'smart_devices=\'["/dev/sda","/dev/sda"]\'')
        plan = sc.read_plan(cached=True)
        for job in ('monitoring-paths', 'monitoring-services', 'monitoring-smart'):
            self.assertIn(job, plan['launch_tokens'])
            self.assertEqual(plan['activation_reasons'][job], 'enabled')
        self.assertEqual(plan['monitoring_targets']['monitoring-paths'], {'/marker':'warning'})
        self.assertEqual(plan['monitoring_targets']['monitoring-services'], {'test.service':'active'})

    def test_invalid_configuration_is_not_empty(self):
        self.files[sc.LOCAL / 'scheduler-groups.conf'] = 'base=enabled\nmonitoring=enabled'
        for local in ("paths='invalid'", "paths='[]'\npath_users='{\"/not-configured\":\"app\"}'",
                      "services='invalid'", "smart_devices='invalid'"):
            with self.subTest(local=local):
                self.files[sc.LOCAL_MONITORING] = local
                self.files[sc.FSTAB] = 'broken'
                plan = sc.read_plan(cached=True)
                job = ('monitoring-paths' if local.startswith('paths') else
                       'monitoring-services' if local.startswith('services') else 'monitoring-smart')
                for target in (job, 'mount-check'):
                    self.assertIn(target, plan['launch_tokens'])
                    self.assertEqual(plan['activation_reasons'][target], 'configuration_unknown')
        self.unsafe.add(sc.FSTAB)
        self.unsafe.add(sc.LOCAL_MONITORING)
        plan = sc.read_plan(cached=True)
        for job in sc.CONDITIONAL_JOBS:
            self.assertIn(job, plan['launch_tokens'])
            self.assertEqual(plan['activation_reasons'][job], 'configuration_unknown')

    def test_fstab_selection(self):
        for text, expected in (
                ('', 'no_targets'),
                ('# comment\n', 'no_targets'),
                ('/dev/sda1 / ext4 defaults 0 1\n', 'no_targets'),
                ('/dev/sda1 / ext4 defaults 0 1\n/dev/sda2 none swap sw 0 0\n', 'no_targets'),
                ('/dev/cdrom /media/cdrom udf,iso9660 user,noauto 0 0\n', 'no_targets'),
                ('/dev/sda2 /mnt/space\\040dir ext4 nofail 0 0\n', 'required'),
                ('server:/path /mnt/test nfs defaults 0 0\n', 'required'),
                ('/dev/sda1 / ext4 defaults 0 1\nbroken\n', 'configuration_unknown'),
                ('/dev/sda1 / ext4 defaults 0 bad\n', 'configuration_unknown'),
                (None, 'configuration_unknown')):
            with self.subTest(text=text):
                self.assertEqual(sc.mount_requirement(text), expected)
        with patch.object(sc.subprocess, 'run', side_effect=OSError('unavailable')):
            self.assertEqual(sc.mount_requirement('/dev/sda1 / ext4 defaults 0 1\n'),
                             'configuration_unknown')

    def test_corrupt_missing_and_unsafe_cache(self):
        expected = sc.read_plan(cached=True)
        for corrupt in ('{', '[]', '{}', '{"key":null,"plan":"x","digest":"x"}'):
            self.cache.write_text(corrupt)
            self.assertEqual(sc.read_plan(cached=True), expected)
            self.assertNotEqual(self.cache.read_text(), corrupt)
        record = json.loads(self.cache.read_text())
        record['plan'] = '{}'
        self.cache.write_text(json.dumps(record))
        self.assertEqual(sc.read_plan(cached=True), expected)
        self.cache.unlink()
        self.assertEqual(sc.read_plan(cached=True), expected)
        before = self.cache.read_bytes()
        self.unsafe.add(self.cache)
        with patch.object(sc, 'resolve_plan', wraps=sc.resolve_plan) as resolve, \
                patch.object(sc, 'publish_plan_cache') as publish:
            self.assertEqual(sc.read_plan(cached=True), expected)
            resolve.assert_called_once()
            publish.assert_not_called()
        self.assertEqual(self.cache.read_bytes(), before)

    def test_read_job_inventory_contract_and_cache(self):
        with patch.object(sc, 'read_plan_cache', side_effect=AssertionError('cache read')), \
                patch.object(sc, 'publish_plan_cache', side_effect=AssertionError('cache write')):
            output = io.StringIO()
            with patch.object(sys, 'argv', ['configuration.py', 'read-job-inventory']), redirect_stdout(output):
                self.assertEqual(sc.main(), 0)
            inventory = json.loads(output.getvalue())
        self.assertFalse(self.cache.exists())
        self.assertEqual(inventory['debian-update'],
                         {'enabled': True, 'script': '/opt/server-tools/jobs/debian-update/run.sh',
                          'activation_reason': 'enabled'})
        self.assertFalse(inventory['monitoring-smart']['enabled'])
        self.assertFalse(inventory['monitoring-proxmox']['enabled'])
        self.assertTrue(inventory['monitoring-cpu']['enabled'])
        self.assertEqual({job for job, entry in inventory.items() if entry['enabled']},
                         set(sc.read_plan()['launch_tokens']))
        baseline = sc.read_plan(cached=True)
        before = self.cache.read_bytes()
        self.files[sc.LOCAL / 'jobs.local.conf'] = 'debian-update.enabled=false\nmonitoring-smart.enabled=true'
        inventory = sc.read_job_inventory()
        self.assertFalse(inventory['debian-update']['enabled'])
        self.assertTrue(inventory['monitoring-smart']['enabled'])
        self.assertEqual(self.cache.read_bytes(), before)
        self.files[sc.LOCAL / 'scheduler-groups.conf'] = 'base=disabled\nmonitoring=disabled'
        self.assertFalse(sc.read_job_inventory()['monitoring-smart']['enabled'])
        self.assertEqual(self.cache.read_bytes(), before)

    def test_read_job_inventory_formats(self):
        self.files[sc.LOCAL / 'scheduler-groups.conf'] = 'base=enabled'
        self.files[sc.LOCAL / 'jobs.local.conf'] = ''
        base = 'debian-update|base|0 4 * * *|0|0|root|/opt/server-tools/new.sh'
        for definition in (base, base + '|debian-update|true|null'):
            self.files[sc.JOBS] = definition + '\n'
            self.assertEqual(sc.read_job_inventory(),
                             {'debian-update': {'enabled': True, 'script': '/opt/server-tools/new.sh',
                                                'activation_reason': 'enabled'}})
        self.files[sc.LOCAL / 'jobs.local.conf'] = 'debian-update.schedule=0 4 31 2 *'
        self.assertFalse(sc.read_job_inventory()['debian-update']['enabled'])
        self.files[sc.JOBS] = base + '|invalid'
        output, error = io.StringIO(), io.StringIO()
        with patch.object(sys, 'argv', ['configuration.py', 'read-job-inventory']), \
                redirect_stdout(output), redirect_stderr(error):
            self.assertEqual(sc.main(), 1)
        self.assertEqual(output.getvalue(), '')
        self.assertIn('CONFIG_INVALID_SYNTAX', error.getvalue())
        self.assertFalse(self.cache.exists())

    def test_check_job_projection_and_disabled_job(self):
        plan = sc.read_plan(cached=True)
        for job in ('heartbeat', 'monitoring-smart', 'unknown'):
            output = io.StringIO()
            with patch.object(sys, 'argv', ['configuration.py', 'check-job', job]), redirect_stdout(output):
                self.assertEqual(sc.main(), 0)
            self.assertEqual(output.getvalue().strip(),
                             plan['launch_tokens'].get(job, '') + '|false|' + plan['monitoring_profile'])


if __name__ == '__main__':
    unittest.main()
