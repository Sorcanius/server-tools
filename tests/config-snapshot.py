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


class SnapshotTests(unittest.TestCase):
    def config(self, override='', group='base=enabled\nmonitoring=enabled'):
        text = (ROOT / 'config/jobs.conf').read_text(encoding='utf-8')
        groups, jobs = snap.sc.defaults(text)
        group_values = snap.cfg.effective(groups, group)
        job_values = snap.cfg.effective(jobs, override)
        group_values, job_values, profile = snap.sc.resolve_monitoring_profile(
            group_values, job_values, snap.cfg.parse(override, '<test>', allowed=job_values))
        settings = {'automatic_delay_enabled':'true', 'asymptotic_time_limit':'7200',
                    'damping_multiplier':'3', 'snapshot_interval_s':'3600'}
        local = snap.cfg.parse(override, '<test>', allowed=job_values)
        plans = snap.sc.effective_delay_plans(job_values, local, settings, IDENTITY)
        return text, dict(groups=group_values, jobs=job_values, monitoring_profile=profile,
                          intervals={k[:-9]:snap.sc.nominal_interval_seconds(v)
                                     for k,v in job_values.items() if k.endswith('.schedule')},
                          delay_plans=plans, snapshot_settings=settings,
                          launch_tokens=snap.sc.launch_tokens(text, group_values, job_values, plans))

    def test_profiles(self):
        for profile in ('disabled', 'enabled', 'lxc', 'proxmox'):
            text, config = self.config(group='monitoring=' + profile)
            data = snap.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY)
            jobs = {j['job_id']:j for j in data['jobs']}
            self.assertEqual(data['monitoring_profile'], profile)
            self.assertEqual(jobs['monitoring-system']['failed_units_enabled'], profile in ('enabled', 'proxmox'))
            self.assertEqual(jobs['monitoring-smart']['enabled'], profile in ('enabled', 'proxmox'))
            self.assertEqual(jobs['monitoring-proxmox']['enabled'], profile == 'proxmox')
            self.assertEqual(jobs['monitoring-cpu']['enabled'], profile != 'disabled')
            self.assertEqual(jobs['monitoring-paths']['enabled'], profile != 'disabled')

    def test_complete_and_effective(self):
        text, config = self.config('heartbeat.schedule=*/5 * * * *\nmonitoring-cpu.enabled=false\n')
        data = snap.snapshot_details(text, config, '{"test.service":"active"}',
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
        self.assertEqual(data['snapshot_hash'], snap.snapshot_details(
            text, config, '{"test.service":"active"}', 'Europe/Berlin', REVISION, IDENTITY)['snapshot_hash'])

    def test_empty_and_disabled_services(self):
        text, config = self.config()
        self.assertEqual(snap.snapshot_details(text, config, '{}','UTC', REVISION, IDENTITY)['services'], [])
        text, config = self.config('monitoring-services.enabled=false')
        self.assertEqual(snap.snapshot_details(text, config, '{"test.service":"active"}','UTC',REVISION,IDENTITY)['services'], [])

    def test_invalid_active_services(self):
        text, config = self.config()
        for value in ('[]', '{"bad":"active"}', '{"test.service":"unknown"}',
                      '{"test.service":"active","test.service":"inactive"}'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                snap.snapshot_details(text, config, value, 'UTC', REVISION, IDENTITY)

    def test_paths(self):
        text, config = self.config(group='monitoring=lxc')
        data = snap.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY,
                                     '{"/example":"critical"}')
        jobs = {j['job_id']: j for j in data['jobs']}
        self.assertTrue(jobs['monitoring-paths']['enabled'])
        self.assertEqual(jobs['monitoring-paths']['interval_s'], 300)
        self.assertEqual(data['paths'], [{'path':'/example','severity':'critical'}])
        changed = snap.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY, '["/example"]')
        self.assertNotEqual(data['snapshot_hash'], changed['snapshot_hash'])
        with self.assertRaises(ValueError):
            snap.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY, '{"invalid":"error"}')
        text, config = self.config('monitoring-paths.enabled=false')
        self.assertEqual(snap.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY,
                                              '{"invalid":"error"}')['paths'], [])

    def test_due_and_periodic(self):
        text, config = self.config()
        data = snap.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY)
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
                snap.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY)

    def test_smart_enablement_snapshot_due_on_change(self):
        text, config = self.config()
        config['jobs']['monitoring-smart.enabled'] = 'false'
        config['launch_tokens'].pop('monitoring-smart')
        data = snap.snapshot_details(text, config, '{}', 'UTC', REVISION, IDENTITY)
        row = next(j for j in data['jobs'] if j['job_id'] == 'monitoring-smart')
        self.assertFalse(row['enabled'])
        self.assertFalse(row['job_enabled'])
        interval, offset = data['snapshot_interval_s'], data['snapshot_offset_s']
        now = 100 * interval + offset
        old = dict(device_id=IDENTITY, interval=interval, offset=offset, bucket=100, smart_enabled=True)
        self.assertTrue(snap.needs_publish(old, interval, offset, IDENTITY, now, snap.smart_active(config)))
        old['smart_enabled'] = False
        self.assertFalse(snap.needs_publish(old, interval, offset, IDENTITY, now, snap.smart_active(config)))
        self.assertTrue(snap.needs_publish(old, interval, offset, IDENTITY, now, True))

    def test_not_due_skips_construction(self):
        _, config = self.config()
        interval, offset = snap.snapshot_timing(config['snapshot_settings'], IDENTITY)
        now = 100 * interval + offset
        previous = dict(device_id=IDENTITY, interval=interval, offset=offset, bucket=100, smart_enabled=True)
        with patch.object(snap.os, 'geteuid', return_value=0), \
                patch.object(snap.json, 'load', return_value=config), \
                patch.object(snap.time, 'time', return_value=now), \
                patch.object(snap.cfg, 'read_secure', return_value=(IDENTITY, None)) as read, \
                patch.object(snap, 'read_state', return_value=previous), \
                patch.object(snap, 'snapshot_details') as build, \
                patch.object(snap, 'publish') as publish, \
                patch.object(snap, 'write_state') as save:
            self.assertEqual(snap.main(), 0)
            read.assert_called_once()  # identity only; no jobs, services, revision or paths
            build.assert_not_called()
            publish.assert_not_called()
            save.assert_not_called()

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
                    patch.object(snap, 'publish', return_value=rc) as publish, \
                    patch.object(snap, 'write_state') as save:
                self.assertEqual(snap.main(), expected)
                publish.assert_called_once()
                self.assertEqual(save.call_count, int(rc == 0))

if __name__ == '__main__':
    unittest.main()
