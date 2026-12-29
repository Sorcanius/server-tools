#!/usr/bin/python3
"""Verify the resident scheduler's metadata-bound start check offline."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scheduler'))
import launch_check as check
import daemon as scheduler

sc = scheduler.sc
TOKEN = 'a' * 64
NOW = 1774747800
STAMPS = (('code',), ('config',))


class ProofTests(unittest.TestCase):
    def proof(self, value='TRUE', checked=NOW, profile='lxc'):
        return check.make_proof('heartbeat', TOKEN, value, profile, checked, *STAMPS)

    def test_smart_configuration_and_validator_are_proof_inputs(self):
        with patch.object(check.os.path, 'lexists', return_value=True):
            names = {path for path, _, _ in check.config_inputs()}
        self.assertIn(str(ROOT / 'config/monitoring.conf'), names)
        self.assertIn('/etc/server-tools/jobs/monitoring.conf', names)
        with patch.object(check.os.path, 'lexists', return_value=False):
            self.assertNotIn('/etc/server-tools/jobs/monitoring.conf', {p for p, _, _ in check.config_inputs()})
        self.assertIn(str(ROOT / 'lib/monitoring.py'), {path for path, _, _ in check.code_inputs()})

    def test_exact_value_and_fast_path(self):
        for value in ('TRUE', 'false', 'null', 'enabled'):
            with patch.object(check, 'stamps', return_value=STAMPS) as stamps, \
                    patch.object(check.time, 'time', return_value=NOW), \
                    patch.object(check, 'full_check') as fallback:
                self.assertEqual(check.verify('heartbeat', TOKEN, self.proof(value)),
                                 (TOKEN, value, 'lxc'))
                self.assertEqual(stamps.call_count, 2)
                fallback.assert_not_called()

    def test_changed_or_expired_proof(self):
        proof = self.proof()
        for job, token, candidate, instant, stamps in (
                ('monitoring-cpu', TOKEN, proof, NOW, STAMPS),
                ('heartbeat', 'b'*64, proof, NOW, STAMPS),
                ('heartbeat', TOKEN, proof.replace(':TRUE:', ':false:'), NOW, STAMPS),
                ('heartbeat', TOKEN, proof[:-1], NOW, STAMPS),
                ('heartbeat', TOKEN, '', NOW, STAMPS),
                ('heartbeat', TOKEN, 'v1'+proof[2:], NOW, STAMPS),
                ('heartbeat', TOKEN, proof.replace(':lxc:', ':proxmox:'), NOW, STAMPS),
                ('heartbeat', TOKEN, proof.replace(':lxc:', ':invalid:'), NOW, STAMPS),
                ('heartbeat', TOKEN, proof, NOW-1, STAMPS),
                ('heartbeat', TOKEN, proof, NOW+check.MAX_AGE, STAMPS),
                ('heartbeat', TOKEN, proof, NOW, (('new-code',), STAMPS[1])),
                ('heartbeat', TOKEN, proof, NOW, (STAMPS[0], ('new-config',)))):
            with self.subTest(candidate=candidate, instant=instant, stamps=stamps), \
                    patch.object(check, 'stamps', return_value=stamps), \
                    patch.object(check.time, 'time', return_value=instant), \
                    patch.object(check, 'full_check', return_value=('', 'false', 'proxmox')) as fallback:
                self.assertEqual(check.verify(job, token, candidate), ('', 'false', 'proxmox'))
                fallback.assert_called_once_with(job, stamps)

    def test_concurrent_change_forces_fallback(self):
        changed = (STAMPS[0], ('changed',))
        with patch.object(check, 'stamps', side_effect=[STAMPS, changed, changed]), \
                patch.object(check.time, 'time', return_value=NOW), \
                patch.object(check, 'full_check', return_value=('b'*64, 'false', 'proxmox')) as fallback:
            self.assertEqual(check.verify('heartbeat', TOKEN, self.proof()), ('b'*64, 'false', 'proxmox'))
            fallback.assert_called_once_with('heartbeat', changed)

    def test_fallback_revalidates_current_plan(self):
        new_plan = {'launch_tokens': {'heartbeat': 'b'*64},
                    'jobs': {'monitoring-system.failed_units': 'false'},
                    'monitoring_profile': 'proxmox'}
        with patch.object(sc, 'validate_checkout') as validate, \
                patch.object(sc, 'read_plan', return_value=new_plan) as read, \
                patch.object(check, 'stamps', return_value=STAMPS):
            self.assertEqual(check.full_check('heartbeat', STAMPS), ('b'*64, 'false', 'proxmox'))
            validate.assert_called_once()
            read.assert_called_once_with(cached=True)
            self.assertEqual(check.full_check('disabled-job', STAMPS), ('', 'false', 'proxmox'))
        with patch.object(sc, 'validate_checkout', side_effect=ValueError('not ready')), \
                patch.object(sc, 'read_plan') as read:
            with self.assertRaises(ValueError):
                check.full_check('heartbeat', STAMPS)
            read.assert_not_called()
        with patch.object(sc, 'validate_checkout'), \
                patch.object(sc, 'read_plan', return_value=new_plan), \
                patch.object(check, 'stamps', return_value=((), ())):
            with self.assertRaises(OSError):
                check.full_check('heartbeat', STAMPS)

    def test_fstab_in_shared_metadata_inputs(self):
        self.assertIn(('/etc/fstab', True, None), check.config_inputs())
        self.assertIs(scheduler.config_inputs, check.config_inputs)

    def test_unsafe_inputs_are_not_reused(self):
        with patch.object(check, 'stamps', side_effect=OSError('unsafe')), \
                patch.object(check, 'full_check') as fallback:
            with self.assertRaises(OSError):
                check.verify('heartbeat', TOKEN, self.proof())
            fallback.assert_not_called()

    def test_launch_command_has_proof(self):
        plan = dict(jobs={'heartbeat.user': 'server-tools',
                          'heartbeat.timeout': '0',
                          'heartbeat.run_telemetry': 'false',
                          'heartbeat.expected_duration_s': 'null',
                          'monitoring-system.failed_units': 'false'},
                    intervals={'heartbeat': 60}, launch_tokens={'heartbeat': TOKEN},
                    monitoring_profile='lxc')
        with patch.object(scheduler, 'safe_script'), \
                patch.object(scheduler.pwd, 'getpwnam'), \
                patch.object(scheduler.subprocess, 'run',
                             return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertTrue(scheduler.launch('heartbeat', '/opt/server-tools/job.sh',
                                             plan, NOW, NOW, (NOW, *STAMPS)))
            args = run.call_args.args[0]
            self.assertEqual(args[-1], self.proof('false'))
            self.assertEqual(check.matching_value('heartbeat', TOKEN, args[-1], NOW, *STAMPS),
                             ('false', 'lxc'))
            scheduler.launch('heartbeat', '/opt/server-tools/job.sh', plan, NOW, NOW)
            self.assertEqual(run.call_args.args[0][-1], 'null')

    def test_runner_selects_checker_and_rejects_stale_token(self):
        runner = (ROOT / 'scheduler/run-job.sh').read_text()
        block = runner[runner.index('# Recheck effective enablement'):runner.index('exec 9>')]
        prefix = '''
job_id=heartbeat
launch_token="$1"
launch_proof="$2"
result="$3"
logfile=/dev/null
safe_job_path() { [[ "$1" == /opt/server-tools/scheduler/launch_check.py ]]; }
/usr/bin/python3() {
    if [[ -n "$launch_proof" ]]; then
        [[ "$*" == "-I -B -S /opt/server-tools/scheduler/launch_check.py $job_id $launch_token $launch_proof" ]] || return 2
    else
        [[ "$*" == "-I -B -S /opt/server-tools/scheduler/configuration.py check-job $job_id" ]] || return 2
    fi
    [[ "$result" != error ]] || return 2
    printf '%s\\n' "$result"
}
publish_run() { echo "skipped:$6"; }
'''
        def run(proof, result):
            return subprocess.run(['bash', '-eu', '-c', prefix+block+
                                   '\necho "start:$SERVER_TOOLS_FAILED_UNITS:$SERVER_TOOLS_MONITORING_PROFILE"\n',
                                   'test', TOKEN, proof, result], capture_output=True, text=True)
        for proof in (self.proof(), ''):
            self.assertEqual(run(proof, TOKEN+'|false|lxc').stdout, 'start:false:lxc\n')
            self.assertEqual(run(proof, '|false|lxc').stdout, 'skipped:configuration-changed\n')
            self.assertEqual(run(proof, 'error').returncode, 2)
            self.assertEqual(run(proof, TOKEN+'|false|invalid').returncode, 2)
            self.assertEqual(run(proof, TOKEN+'|false').returncode, 2)
            self.assertEqual(run(proof, TOKEN+'|true|proxmox').stdout, 'start:true:proxmox\n')


@unittest.skipUnless(os.geteuid() == 0, 'root-owned isolated fixture requires root')
class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir='/root', prefix='server-tools-proof-')
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.file = self.directory / 'config'
        self.optional = self.directory / 'optional'
        self.file.write_text('a')
        self.file.chmod(0o600)
        self.inputs = [(self.file, False, 0o600), (self.optional, True, 0o600)]

    def stamp(self):
        return check.fingerprint(self.inputs)

    def test_no_content_reads_and_same_size_change(self):
        before = self.stamp()
        with patch('builtins.open', side_effect=AssertionError('content read forbidden')), \
                patch.object(os, 'open', side_effect=AssertionError('content read forbidden')):
            self.assertEqual(self.stamp(), before)
        original = self.file.stat()
        time.sleep(0.01)
        self.file.write_text('b')
        os.utime(self.file, ns=(original.st_atime_ns, original.st_mtime_ns))
        self.assertNotEqual(before, self.stamp())
        before = self.stamp()
        self.optional.write_text('new')
        self.optional.chmod(0o600)
        self.assertNotEqual(before, self.stamp())
        self.optional.unlink()
        self.assertEqual(before, self.stamp())

    def test_unrelated_file_and_parent_replacement(self):
        before = self.stamp()
        (self.directory / 'unrelated').touch()
        self.assertEqual(before, self.stamp())
        old = self.directory / 'old'
        os.rename(self.file, old)
        self.file.write_text('a')
        self.file.chmod(0o600)
        self.assertNotEqual(before, self.stamp())
        before = self.stamp()
        nested = self.directory / 'nested'
        nested.mkdir()
        path = nested / 'file'
        path.write_text('a')
        path.chmod(0o600)
        inputs = [(path, False, 0o600)]
        before = check.fingerprint(inputs)
        nested.rename(self.directory / 'previous')
        nested.mkdir()
        (self.directory / 'previous' / 'file').rename(path)
        self.assertNotEqual(before, check.fingerprint(inputs))

    def test_reject_unsafe_file_and_directory(self):
        self.file.chmod(0o622)
        with self.assertRaises(OSError):
            self.stamp()
        self.file.chmod(0o600)
        self.directory.chmod(0o777)
        with self.assertRaises(OSError):
            self.stamp()
        self.directory.chmod(0o700)
        os.link(self.file, self.optional)
        with self.assertRaises(OSError):
            self.stamp()
        self.optional.unlink()
        self.optional.symlink_to(self.file)
        with self.assertRaises(OSError):
            self.stamp()
        self.optional.unlink()
        self.inputs.append((self.directory / 'missing' / 'optional', True, 0o600))
        with self.assertRaises(OSError):
            self.stamp()

    def test_parser_file_size_limit_matches(self):
        self.assertEqual(check.MAX_BYTES, sc.cfg.MAX_BYTES)
        with self.file.open('wb') as file:
            file.truncate(check.MAX_BYTES + 1)
        with self.assertRaises(OSError):
            self.stamp()


if __name__ == '__main__':
    unittest.main()
