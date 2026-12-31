#!/usr/bin/python3
import importlib.util
import sys
import unittest
from unittest.mock import patch
from pathlib import Path
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('snapshot', ROOT / 'scheduler/config-snapshot.py')
snap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(snap)

IDENTITY = '12345678-1234-4234-8234-123456789abc'
REVISION = 'a' * 40
threshold_spec = importlib.util.spec_from_file_location('threshold_config', ROOT / 'lib/system-monitor-config.py')
threshold_config = importlib.util.module_from_spec(threshold_spec)
threshold_spec.loader.exec_module(threshold_config)
THRESHOLD_DEFAULTS = (ROOT / 'config/system-monitor-thresholds.conf').read_text()


class SnapshotTests(unittest.TestCase):
    def snapshot_details(self, *args, thresholds=None, **kwargs):
        if thresholds is None:
            thresholds = threshold_config.effective(THRESHOLD_DEFAULTS, '')
        return snap.snapshot_details(*args, thresholds=thresholds, **kwargs)

    def test_effective_thresholds_and_hash(self):
        text, config = self.config('monitoring-cpu.enabled=false')
        baseline = self.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY)
        overridden = threshold_config.effective(
            THRESHOLD_DEFAULTS, 'cpu_usage_percent.warning=85\nram_used_percent.critical=null')
        data = self.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY,
                                     thresholds=overridden)
        jobs = {row['job_id']: row for row in data['jobs']}
        self.assertFalse(jobs['monitoring-cpu']['enabled'])
        self.assertEqual(jobs['monitoring-cpu']['effective_thresholds']['cpu_usage_percent']['warning'], 85)
        self.assertIsNone(jobs['monitoring-memory']['effective_thresholds']['ram_used_percent']['critical'])
        self.assertEqual(jobs['monitoring-filesystem']['effective_thresholds']['inode_used_percent']['error'], 90)
        self.assertNotIn('effective_thresholds', jobs['heartbeat'])
        self.assertEqual({metric: levels
                          for row in jobs.values()
                          for metric, levels in row.get('effective_thresholds', {}).items()}, overridden)
        self.assertNotEqual(data['snapshot_hash'], baseline['snapshot_hash'])
        with self.assertRaises(ValueError):
            self.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY,
                                  thresholds=dict(overridden, unknown={}))

    def config(self, override='', group='base=enabled\nmonitoring=enabled'):
        text = (ROOT / 'config/jobs.conf').read_text(encoding='utf-8')
        settings = {'automatic_delay_enabled':'true', 'asymptotic_time_limit':'7200',
                    'damping_multiplier':'3', 'snapshot_interval_s':'3600'}
        requirements = (dict.fromkeys(snap.sc.CONDITIONAL_JOBS, 'required'),
                        {'monitoring-services': {'test.service': 'active'},
                         'monitoring-paths': {'/example': 'critical'}})
        return text, snap.sc.resolve_plan((text, None, None, group, override, IDENTITY,
                                           requirements), settings)

    def test_profiles(self):
        for profile in ('disabled', 'enabled', 'lxc', 'proxmox'):
            text, config = self.config(group='monitoring=' + profile)
            data = self.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY)
            jobs = {j['job_id']:j for j in data['jobs']}
            self.assertEqual(data['monitoring_profile'], profile)
            self.assertEqual(jobs['monitoring-system']['failed_units_enabled'], profile in ('enabled', 'proxmox'))
            self.assertEqual(jobs['monitoring-smart']['enabled'], profile in ('enabled', 'proxmox'))
            self.assertEqual(jobs['monitoring-proxmox']['enabled'], profile == 'proxmox')
            self.assertEqual(jobs['monitoring-cpu']['enabled'], profile != 'disabled')
            self.assertEqual(jobs['monitoring-paths']['enabled'], profile != 'disabled')

    def test_complete_and_effective(self):
        text, config = self.config('heartbeat.schedule=*/5 * * * *\nmonitoring-cpu.enabled=false\n')
        data = self.snapshot_details(text, config, '{"test.service":"active"}',
                                     'Europe/Berlin', REVISION, IDENTITY)
        jobs = {j['job_id']:j for j in data['jobs']}
        self.assertEqual(len(jobs), len(config['delay_plans']))
        self.assertTrue(jobs['heartbeat']['enabled'])
        self.assertEqual(jobs['heartbeat']['interval_s'], 300)
        self.assertEqual(jobs['heartbeat']['max_delay_s'], 98)
        self.assertFalse(jobs['monitoring-cpu']['enabled'])
        self.assertFalse(jobs['project-zomboid-update']['enabled'])
        self.assertEqual(jobs['project-zomboid-update']['service_name'], 'project-zomboid')
        self.assertEqual(data['services'], [{'name':'test.service','expected':'active'}])
        self.assertEqual(data['snapshot_status'], 'complete')
        self.assertEqual(data['snapshot_interval_s'], 3600)
        self.assertNotIn('user', jobs['heartbeat'])
        self.assertEqual(data['snapshot_hash'], self.snapshot_details(
            text, config, '{"test.service":"active"}', 'Europe/Berlin', REVISION, IDENTITY)['snapshot_hash'])

    def test_empty_and_disabled_services(self):
        text, config = self.config()
        self.assertEqual(self.snapshot_details(text, config, '{}','UTC', REVISION, IDENTITY)['services'], [])
        text, config = self.config('monitoring-services.enabled=false')
        self.assertEqual(self.snapshot_details(text, config, '{"test.service":"active"}','UTC',REVISION,IDENTITY)['services'], [])

    def test_invalid_active_services(self):
        text, config = self.config()
        for value in ('[]', '{"bad":"active"}', '{"test.service":"unknown"}',
                      '{"test.service":"active","test.service":"inactive"}'):
            with self.subTest(value=value):
                data = self.snapshot_details(text, config, value, 'UTC', REVISION, IDENTITY)
                row = next(j for j in data['jobs'] if j['job_id'] == 'monitoring-services')
                self.assertTrue(row['enabled'])
                self.assertEqual(row['error_code'], 'CONFIG_INVALID_VALUE')
                self.assertIsNone(data['services'])
                self.assertEqual(data['snapshot_status'], 'complete')

    def test_paths(self):
        text, config = self.config(group='monitoring=lxc')
        data = self.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY,
                                     '{"/example":"critical"}')
        jobs = {j['job_id']: j for j in data['jobs']}
        self.assertTrue(jobs['monitoring-paths']['enabled'])
        self.assertEqual(jobs['monitoring-paths']['interval_s'], 300)
        self.assertEqual(data['paths'], [{'path':'/example','severity':'critical'}])
        delegated = self.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY,
                                          '{"/example":"critical"}',
                                          path_user_settings='{"/example":"appuser"}')
        self.assertEqual(delegated, data)
        duplicated = self.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY,
                                           '{"/example":"critical","/example":"critical"}',
                                           path_user_settings='{"/example":"appuser","/example":"appuser"}')
        self.assertEqual(duplicated, data)
        invalid = self.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY,
                                        '{"/example":"critical"}',
                                        path_user_settings='{"/other":"appuser"}')
        self.assertIsNone(invalid['paths'])
        changed = self.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY, '["/example"]')
        self.assertNotEqual(data['snapshot_hash'], changed['snapshot_hash'])
        invalid = self.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY, '{"invalid":"error"}')
        self.assertIsNone(invalid['paths'])
        self.assertEqual(next(j for j in invalid['jobs'] if j['job_id'] == 'monitoring-paths')
                         ['configuration_status'], 'invalid')
        text, config = self.config('monitoring-paths.enabled=false')
        self.assertEqual(self.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY,
                                              '{"invalid":"error"}')['paths'], [])

    def test_due_and_periodic(self):
        text, config = self.config()
        data = self.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY)
        interval, offset = data['snapshot_interval_s'], data['snapshot_offset_s']
        self.assertEqual(offset, snap.sc.automatic_offset_seconds(1028, snap.sc.device_delay_factor(IDENTITY)))
        now = 100 * interval + offset
        previous = dict(device_id=IDENTITY, snapshot_hash=data['snapshot_hash'],
                        interval=interval, offset=offset, bucket=100)
        self.assertTrue(snap.needs_publish({}, interval, offset, IDENTITY, now))
        self.assertFalse(snap.needs_publish(previous, interval, offset, IDENTITY, now + interval - 1))
        self.assertTrue(snap.needs_publish(previous, interval, offset, IDENTITY, now + interval))
        self.assertTrue(snap.needs_publish(previous, interval, offset, IDENTITY, now - interval))
        self.assertTrue(snap.needs_publish(previous, interval, offset + 1, IDENTITY, now + 1))
        self.assertTrue(snap.needs_publish(previous, interval * 2, offset, IDENTITY, now))
        self.assertTrue(snap.needs_publish(previous, interval, offset, 'different', now))
        legacy = dict(device_id=IDENTITY, snapshot_hash=data['snapshot_hash'], bucket=100)
        self.assertTrue(snap.needs_publish(legacy, interval, offset, IDENTITY, now))
        for value in ('0','59','604801','invalid'):
            config['snapshot_settings']['snapshot_interval_s'] = value
            with self.assertRaises(ValueError):
                self.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY)

    def test_conditional_enablement_snapshot_due_on_change(self):
        text, config = self.config()
        interval, offset = snap.snapshot_timing(config['snapshot_settings'], IDENTITY)
        now = 100 * interval + offset
        old = dict(device_id=IDENTITY, interval=interval, offset=offset, bucket=100,
                   conditional_jobs=snap.conditional_plan_state(config))
        for job in snap.sc.CONDITIONAL_JOBS:
            config['jobs'][job + '.enabled'] = 'false'
            config['launch_tokens'].pop(job)
            config['activation_reasons'][job] = 'no_targets'
            data = self.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY)
            row = next(j for j in data['jobs'] if j['job_id'] == job)
            self.assertFalse(row['enabled'])
            self.assertFalse(row['job_enabled'])
            self.assertEqual(row['activation_reason'], 'no_targets')
            state = snap.conditional_plan_state(config)
            self.assertTrue(snap.needs_publish(old, interval, offset, IDENTITY, now, state))
            old['conditional_jobs'] = state
            self.assertFalse(snap.needs_publish(old, interval, offset, IDENTITY, now, state))
        # Old snapshot state without conditional status triggers one refresh.
        old.pop('conditional_jobs')
        self.assertTrue(snap.needs_publish(old, interval, offset, IDENTITY, now, state))


    def test_not_due_skips_construction(self):
        _, config = self.config()
        interval, offset = snap.snapshot_timing(config['snapshot_settings'], IDENTITY)
        now = 100 * interval + offset
        previous = dict(device_id=IDENTITY, interval=interval, offset=offset, bucket=100,
                        conditional_jobs=snap.conditional_plan_state(config))
        with patch.object(snap.os, 'geteuid', return_value=0), \
                patch.object(snap.json, 'load', return_value=config), \
                patch.object(snap.time, 'time', return_value=now), \
                patch.object(snap.cfg, 'read_secure', return_value=(IDENTITY, None)) as read, \
                patch.object(snap, 'read_state', return_value=previous), \
                patch.object(snap, 'snapshot_details') as build, \
                patch.object(snap, 'read_effective_thresholds') as thresholds, \
                patch.object(snap, 'publish') as publish, \
                patch.object(snap, 'write_state') as save:
            self.assertEqual(snap.main(), 0)
            read.assert_called_once()  # identity only; no jobs, services, revision or paths
            build.assert_not_called()
            thresholds.assert_not_called()
            publish.assert_not_called()
            save.assert_not_called()

    def test_snapshot_reuses_captured_declarations(self):
        jobs, config = self.config()
        def read(path, **kwargs):
            if path == snap.sc.JOBS:
                return jobs, None
            if path.name == 'device-id':
                return IDENTITY, None
            if path.name == 'revision':
                return REVISION, None
            self.fail(f'unexpected read: {path}')
        with patch.object(snap.os, 'geteuid', return_value=0), \
                patch.object(snap.json, 'load', return_value=config), \
                patch.object(snap.cfg, 'read_secure', side_effect=read), \
                patch.object(snap, 'cron_timezone', return_value='UTC'), \
                patch.object(snap, 'read_state', return_value={}), \
                patch.object(snap, 'read_effective_thresholds',
                             return_value=threshold_config.effective(THRESHOLD_DEFAULTS, '')), \
                patch.object(snap, 'publish', return_value=0) as publish, \
                patch.object(snap, 'write_state') as save:
            self.assertEqual(snap.main(), 0)
            details = publish.call_args.args[0]
            self.assertEqual(details['services'], [{'name': 'test.service', 'expected': 'active'}])
            self.assertEqual(details['paths'], [{'path': '/example', 'severity': 'critical'}])
            # Regression: a bad path configuration must not suppress the mount-check
            # deactivation or the other job declarations.
            config['monitoring_targets'].pop('monitoring-paths')
            config['activation_reasons']['monitoring-paths'] = 'configuration_unknown'
            config['jobs']['mount-check.enabled'] = 'false'
            config['launch_tokens'].pop('mount-check')
            config['activation_reasons']['mount-check'] = 'no_targets'
            publish.reset_mock()
            save.reset_mock()
            self.assertEqual(snap.main(), 0)
            publish.assert_called_once()
            save.assert_called_once()
            details = publish.call_args.args[0]
            rows = {r['job_id']: r for r in details['jobs']}
            self.assertEqual(details['snapshot_status'], 'complete')
            self.assertEqual(len(rows), len(config['delay_plans']))
            self.assertIsNone(details['paths'])
            self.assertTrue(rows['monitoring-paths']['enabled'])
            self.assertEqual(rows['monitoring-paths']['configuration_status'], 'invalid')
            self.assertEqual(rows['monitoring-paths']['error_code'], 'CONFIG_INVALID_VALUE')
            self.assertFalse(rows['mount-check']['enabled'])
            self.assertEqual(rows['mount-check']['activation_reason'], 'no_targets')
            self.assertEqual(details['services'], [{'name': 'test.service', 'expected': 'active'}])

    def test_due_ack_and_retry(self):
        jobs, config = self.config()
        config['launch_tokens'] = {}
        def read(path, **kwargs):
            if path == snap.sc.JOBS:
                return jobs, None
            if path.name == 'device-id':
                return IDENTITY, None
            if path.name == 'revision':
                return REVISION, None
            self.fail(f'unexpected read: {path}')
        for rc, expected in ((0, 0), (1, 1), (2, 0)):
            with self.subTest(rc=rc), \
                    patch.object(snap.os, 'geteuid', return_value=0), \
                    patch.object(snap.json, 'load', return_value=config), \
                    patch.object(snap.cfg, 'read_secure', side_effect=read), \
                    patch.object(snap, 'cron_timezone', return_value='UTC'), \
                    patch.object(snap, 'read_state', return_value={}), \
                    patch.object(snap, 'read_effective_thresholds', return_value=threshold_config.effective(THRESHOLD_DEFAULTS, '')) as thresholds, \
                    patch.object(snap, 'publish', return_value=rc) as publish, \
                    patch.object(snap, 'write_state') as save:
                self.assertEqual(snap.main(), expected)
                publish.assert_called_once()
                thresholds.assert_called_once()
                self.assertEqual(save.call_count, int(rc == 0))

        for error in (ValueError('invalid override'), RuntimeError('unsafe file')):
            with self.subTest(error=type(error).__name__), \
                    patch.object(snap.os, 'geteuid', return_value=0), \
                    patch.object(snap.json, 'load', return_value=config), \
                    patch.object(snap.cfg, 'read_secure', side_effect=read), \
                    patch.object(snap, 'cron_timezone', return_value='UTC'), \
                    patch.object(snap, 'read_state', return_value={}), \
                    patch.object(snap, 'read_effective_thresholds', side_effect=error), \
                    patch.object(snap, 'publish', return_value=0) as publish, \
                    patch.object(snap, 'write_state') as save:
                self.assertEqual(snap.main(), 0)
                publish.assert_called_once()
                save.assert_called_once()
                details = publish.call_args.args[0]
                rows = {j['job_id']: j for j in details['jobs']}
                for job in snap.THRESHOLD_METRICS:
                    self.assertIsNone(rows[job]['effective_thresholds'])
                    self.assertEqual(rows[job]['configuration_status'], 'invalid')
                self.assertEqual(details['snapshot_status'], 'complete')

if __name__ == '__main__':
    unittest.main()
