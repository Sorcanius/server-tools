#!/usr/bin/python3
"""Exercise the resident scheduler and the shared runner offline."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
RUNNER = (ROOT / 'scheduler/run-job.sh').read_text()
PATH_CHECK = RUNNER[RUNNER.index('safe_job_path()'):RUNNER.index('safe_job_path "$script" || exit 2')]
sys.path.insert(0, str(ROOT / 'scheduler'))
import daemon as scheduler
from unittest.mock import patch
import os
import time
sc = scheduler.sc

def shell(body, *args, data=''):
    return subprocess.run(['bash', '-eu', '-c', body, 'test', *args],
                          input=data, text=True, capture_output=True, check=True).stdout


class DispatchTests(unittest.TestCase):
    def config(self, group_override, job_override):
        definitions = (ROOT / 'config/jobs.conf').read_text()
        groups, jobs = sc.defaults(definitions)
        groups = sc.cfg.effective(groups, group_override)
        jobs = sc.cfg.effective(jobs, job_override)
        local = sc.cfg.parse(job_override, '<test>', allowed=jobs)
        groups, jobs, profile = sc.resolve_monitoring_profile(groups, jobs, local)
        settings = {'automatic_delay_enabled': 'true', 'asymptotic_time_limit': '7200',
                    'damping_multiplier': '3'}
        plans = sc.effective_delay_plans(jobs, local, settings, '12345678-1234-4234-8234-123456789abc')
        return dict(groups=groups, jobs=jobs, delay_plans=plans, monitoring_profile=profile,
                    launch_tokens=sc.launch_tokens(definitions, groups, jobs, plans, profile),
                    intervals={k[:-9]: sc.nominal_interval_seconds(v)
                               for k, v in jobs.items() if k.endswith('.schedule')})

    def test_enabled_and_profile(self):
        plan = self.config('base=enabled\nmonitoring=lxc',
                           'heartbeat.schedule=*/5 * * * *\nheartbeat.random_delay=0\nmonitoring-cpu.enabled=false')
        self.assertIn('heartbeat', plan['launch_tokens'])
        self.assertNotIn('monitoring-cpu', plan['launch_tokens'])
        self.assertNotIn('monitoring-smart', plan['launch_tokens'])
        self.assertEqual(plan['delay_plans']['heartbeat']['source'], 'override')
        self.assertEqual(plan['intervals']['heartbeat'], 300)

    def test_io_profile_changes_only_relevant_launch_tokens(self):
        plans = [self.config('base=enabled\nmonitoring=' + profile, '')
                 for profile in ('enabled', 'lxc', 'proxmox')]
        self.assertEqual(len({p['launch_tokens']['monitoring-io'] for p in plans}), 3)
        self.assertEqual(len({p['launch_tokens']['heartbeat'] for p in plans}), 1)
        self.assertEqual(len({p['launch_tokens']['monitoring-cpu'] for p in plans}), 1)

    def test_empty_configuration(self):
        self.assertEqual(self.config('', '')['launch_tokens'], {})

    def test_cron_semantics(self):
        old = os.environ.get('TZ')
        try:
            os.environ['TZ'] = 'Europe/Berlin'
            time.tzset()
            instant = 1774747800  # 03:30 Sunday, DST jump
            self.assertTrue(scheduler.cron_matches('30 3 * * 7', instant))
            self.assertTrue(scheduler.cron_matches('30 3 * * 0', instant))
            self.assertFalse(scheduler.cron_matches('30 2 * * 7', instant))
            self.assertTrue(scheduler.cron_matches('30 3 1 * 7', instant))
            self.assertFalse(scheduler.cron_matches('30 3 1 * *', instant))
            self.assertTrue(scheduler.cron_matches('0-59/5 3 * * *', instant))
            self.assertFalse(scheduler.cron_matches('31 3 * * *', instant))
            self.assertEqual(scheduler.latest_slot('* * * * *', instant, instant-120), instant)
            self.assertIsNone(scheduler.latest_slot('* * * * *', instant, instant))
        finally:
            if old is None:
                os.environ.pop('TZ', None)
            else:
                os.environ['TZ'] = old
            time.tzset()

    def test_pending_explicit_and_automatic(self):
        slot = 1774747800
        with patch.object(scheduler.random, 'randint', return_value=37):
            self.assertEqual(scheduler.pending_slot('* * * * *', 'override', 0, 60,
                                                    slot, slot-60, 0, None), (slot, slot+37))
        self.assertEqual(scheduler.pending_slot('* * * * *', 'override', 0, 120,
                                                slot+60, slot, 0, (slot, slot+90)),
                         (slot, slot+90))
        self.assertEqual(scheduler.pending_slot('* * * * *', 'auto', 77, 120,
                                                slot+60, slot, 0, None),
                         (slot, slot+77))
        self.assertEqual(scheduler.pending_slot('* * * * *', 'auto', 77, 120,
                                                slot+60, slot+60, 0, (slot, slot+77)),
                         (slot, slot+77))
        self.assertIsNone(scheduler.pending_slot('* * * * *', 'auto', 77, 120,
                                                 slot+60, slot+60, slot, (slot, slot+77)))

    def test_resident_cache_revalidates(self):
        cache = scheduler.PlanCache()
        data = ('# definitions',)
        plan = {'launch_tokens': {}}
        with patch.object(scheduler, 'fingerprint', return_value=('first',)) as fingerprint, \
                patch.object(scheduler, 'validate_checkout') as validate, \
                patch.object(sc, 'read_inputs', return_value=(data, {})) as read, \
                patch.object(sc, 'resolve_plan', return_value=plan):
            self.assertEqual(cache.get(0), (plan, []))
            self.assertEqual(cache.get(60), (plan, []))
            self.assertEqual(read.call_count, 1)
            fingerprint.return_value = ('changed',)
            cache.get(61)
            self.assertEqual(read.call_count, 2)
            cache.get(3661)
            self.assertEqual(read.call_count, 3)
            fingerprint.return_value = ('invalid',)
            validate.side_effect = ValueError('bad')
            with self.assertRaises(ValueError):
                cache.get(3662)
            self.assertIsNone(cache.plan)
            validate.side_effect = None
            fingerprint.side_effect = [('before',), ('after',)]
            with self.assertRaises(OSError):
                cache.get(3663)
            self.assertIsNone(cache.plan)

    def test_dispatch_at_due_no_duplicate_and_retry(self):
        slot = 1774747800
        plan = self.config('base=enabled', 'heartbeat.random_delay=17')
        # Limit the test to the real heartbeat definition.
        definitions = [row for row in sc.job_definitions((ROOT / 'config/jobs.conf').read_text())
                       if row[0] == 'heartbeat']
        with tempfile.TemporaryDirectory() as name:
            path = Path(name)
            state = {}
            def read(file, count):
                return state.get(file.name)
            def write(file, *values):
                state[file.name] = values
                if file.name == 'pending':
                    file.touch()
            with patch.object(scheduler, 'STATE', path), \
                    patch.object(scheduler, 'job_directory', return_value=path), \
                    patch.object(scheduler, 'read_numbers', side_effect=read), \
                    patch.object(scheduler, 'write_state', side_effect=write), \
                    patch.object(scheduler.random, 'randint', return_value=17), \
                    patch.object(scheduler, 'launch', side_effect=[False, True]) as launch:
                self.assertEqual(scheduler.dispatch(plan, definitions, slot), slot+17)
                launch.assert_not_called()
                scheduler.dispatch(plan, definitions, slot+17)
                self.assertEqual(launch.call_count, 1)
                # Failed attempt retains pending. Next invocation retries.
                scheduler.dispatch(plan, definitions, slot+18)
                self.assertEqual(launch.call_count, 2)
                self.assertEqual(state['last-scheduled'], (slot,))
                scheduler.dispatch(plan, definitions, slot+19)
                self.assertEqual(launch.call_count, 2)

    def test_batched_path_inspection(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name) / 'subdir'
            folder.mkdir()
            script = folder / 'job.sh'
            script.touch()
            symlink = folder / 'alias.sh'
            symlink.symlink_to(script)
            ancestor = Path(name) / 'alias-dir'
            ancestor.symlink_to(folder)
            body = PATH_CHECK + """
            stat() {
                [[ $1 == -c && $2 == '%u:%a' && $3 == -- ]] || return 9
                shift 3
                [[ "$#" -gt 1 ]] || return 9
                case "$MODE" in
                    fail) return 1 ;;
                    short) printf '0:755\\n'; return ;;
                esac
                for path in "$@"; do
                    case "$MODE:$path" in
                        owner:"$1") printf '1000:755\\n' ;;
                        write:"$1") printf '0:775\\n' ;;
                        *) printf '0:755\\n' ;;
                    esac
                done
            }
            MODE=good; safe_job_path "$1"
            for bad in "$2" "$3" "$4"; do
                if safe_job_path "$bad"; then exit 1; fi
            done
            for MODE in fail short owner write; do
                if safe_job_path "$1"; then exit 1; fi
            done
            """
            shell(body, str(script), str(symlink), str(ancestor / 'job.sh'),
                  str(folder / 'missing.sh'))

if __name__ == '__main__':
    unittest.main()
