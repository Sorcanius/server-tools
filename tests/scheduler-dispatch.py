#!/usr/bin/python3
"""Exercise the actual scheduler's row extraction and local cron matching offline."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / 'scheduler/run-scheduler.sh').read_text()
ROWS = SCRIPT[SCRIPT.index('job_rows='):SCRIPT.index('cron_atom_match()')]
CRON = SCRIPT[SCRIPT.index('cron_atom_match()'):SCRIPT.index('launch_job()')]
RUNNER = (ROOT / 'scheduler/run-job.sh').read_text()
PATH_CHECK = RUNNER[RUNNER.index('safe_job_path()'):RUNNER.index('safe_job_path "$script" || exit 2')]
spec = importlib.util.spec_from_file_location('scheduler_configuration', ROOT / 'scheduler/configuration.py')
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)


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
        groups, jobs, _ = sc.resolve_monitoring_profile(groups, jobs, local)
        settings = {'automatic_delay_enabled': 'true', 'asymptotic_time_limit': '7200',
                    'damping_multiplier': '3'}
        plans = sc.effective_delay_plans(jobs, local, settings, '12345678-1234-4234-8234-123456789abc')
        return dict(groups=groups, jobs=jobs, delay_plans=plans,
                    launch_tokens=sc.launch_tokens(definitions, groups, jobs, plans),
                    intervals={k[:-9]: sc.nominal_interval_seconds(v)
                               for k, v in jobs.items() if k.endswith('.schedule')})

    def test_one_projection_and_enabled_jobs(self):
        effective = self.config('base=enabled\nmonitoring=lxc',
                                'heartbeat.schedule=*/5 * * * *\nheartbeat.random_delay=0\nmonitoring-cpu.enabled=false')
        result = shell('configuration=$(cat)\n' + ROWS +
                       'for job in "${!job_config[@]}"; do printf "%s|%s\\n" "$job" "${job_config[$job]}"; done',
                       data=json.dumps(effective))
        rows = {line.split('|')[0]: line.split('|')[1:] for line in result.splitlines()}
        self.assertEqual(set(rows), set(effective['launch_tokens']))
        self.assertNotIn('monitoring-cpu', rows)
        self.assertNotIn('monitoring-smart', rows)
        self.assertEqual(rows['heartbeat'], [
            '*/5 * * * *', '0', '60', 'server-tools',
            effective['launch_tokens']['heartbeat'], 'false', 'null', 'override', '300', '0'])
        for job, row in rows.items():
            self.assertEqual(row[4], effective['launch_tokens'][job])
            self.assertEqual(row[7], effective['delay_plans'][job]['source'])
            self.assertEqual(row[8], str(effective['intervals'][job] or 'null'))
            self.assertEqual(row[9], str(effective['delay_plans'][job]['offset_s'] or 0))

    def test_empty_configuration(self):
        effective = self.config('', '')
        out = shell('configuration=$(cat)\n' + ROWS +
                    'printf "%s" "$job_rows"', data=json.dumps(effective))
        self.assertEqual(out, '')

    def test_local_cron_fields(self):
        # UTC 2026-03-29 01:30 -> Europe/Berlin 03:30 on Sunday.
        # Also compare Bash conversion with GNU date in two time zones.
        body = CRON + '''
        for zone in UTC Europe/Berlin; do
            export TZ=$zone
            for epoch in 1774747800 1792891800 1797709200; do
                printf -v fields '%(%M %H %d %m %w)T' "$epoch"
                [[ "$fields" == "$(date -d "@$epoch" '+%M %H %d %m %w')" ]]
                cron_matches '* * * * *' "$epoch"
            done
        done
        export TZ=Europe/Berlin
        cron_matches '30 3 * * 7' 1774747800
        ! cron_matches '30 2 * * 7' 1774747800
        '''
        shell(body)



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
