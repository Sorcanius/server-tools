#!/usr/bin/python3
"""Complete effective configuration snapshots; no local incident history."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from decimal import Decimal
from hashlib import sha256
from zoneinfo import ZoneInfo
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scheduler'))
import configuration as sc
from monitoring import configured_services, configured_paths, configured_path_users
cfg = sc.cfg

STATE = Path('/run/server-tools/locks/config-snapshot.json')
TRUE = ('true', '1', 'yes', 'on', 'enabled')
THRESHOLD_METRICS = {
    'monitoring-cpu': ('cpu_usage_percent', 'cpu_load_normalized_5m',
                       'cpu_iowait_percent', 'cpu_steal_percent'),
    'monitoring-memory': ('ram_used_percent', 'swap_used_percent'),
    'monitoring-filesystem': ('filesystem_used_percent', 'inode_used_percent'),
}


def enabled(value):
    return value.lower() in TRUE


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)


def snapshot_timing(settings, identity):
    interval = settings['snapshot_interval_s']
    if not re.fullmatch(r'[1-9][0-9]{0,5}', interval) or not 60 <= int(interval) <= 604800:
        raise ValueError('snapshot_interval_s')
    seconds = int(interval)
    # A periodic snapshot has its own distribution even during the job-jitter pilot.
    maximum = sc.automatic_delay_limit(seconds, int(settings['asymptotic_time_limit']),
                                       Decimal(settings['damping_multiplier']))
    offset = sc.automatic_offset_seconds(maximum, sc.device_delay_factor(identity))
    return seconds, offset


def cron_timezone():
    """Only publish a proven IANA time zone, never guess from current offset."""
    zone_root = Path('/usr/share/zoneinfo').resolve()
    env = os.environ.get('TZ')
    if env:
        name = env.removeprefix(':')
        if name.startswith('/'):
            name = str(Path(name).resolve().relative_to(zone_root))
        ZoneInfo(name)
        return name
    local = Path('/etc/localtime')
    try:
        name = str(local.resolve().relative_to(zone_root))
        ZoneInfo(name)
        return name
    except (ValueError, OSError, KeyError):
        name = Path('/etc/timezone').read_text(encoding='utf-8').strip()
        ZoneInfo(name)
        if local.read_bytes() != (zone_root / name).read_bytes():
            raise ValueError('cron_timezone')
        return name


def read_effective_thresholds():
    # Load only when a snapshot is due, not on the minute-by-minute due check.
    # Reuse the same reader as the collectors without another process.
    import importlib.util
    spec = importlib.util.spec_from_file_location('system_monitor_config',
                                                  ROOT / 'lib/system-monitor-config.py')
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    return reader.read_effective()


def invalid_configuration(row):
    # Fixed machine-readable diagnosis; no raw values, credentials or users.
    row.update(configuration_status='invalid', error_code='CONFIG_INVALID_VALUE')


def snapshot_details(jobs_text, effective, service_settings, timezone, revision, identity,
                     path_settings='{}', *, thresholds, path_user_settings='{}'):
    settings = effective['snapshot_settings']
    interval, offset = snapshot_timing(settings, identity)
    groups = {k: enabled(v) for k, v in effective['groups'].items()}
    jobs = []
    published_metrics = set()
    for line in jobs_text.splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        fields = line.split('|')
        job, group = fields[:2]
        service = fields[7] if len(fields) == 10 else job
        values = effective['jobs']
        plan = effective['delay_plans'][job]
        active = groups[group] and enabled(values[job + '.enabled'])
        if active and plan['source'] == 'unavailable':
            raise ValueError('unschedulable enabled job')
        expected = values[job + '.expected_duration_s']
        jobs.append(dict(job_id=job, service_name=service, group=group, enabled=active,
                         job_enabled=enabled(values[job + '.enabled']),
                         activation_reason=effective['activation_reasons'][job],
                         schedule=values[job + '.schedule'],
                         interval_s=effective['intervals'][job], max_delay_s=plan['max_delay_s'],
                         delay_source=plan['source'], offset_s=plan['offset_s'],
                         timeout_s=int(values[job + '.timeout']),
                         expected_duration_s=None if expected == 'null' else int(expected),
                         run_telemetry=enabled(values[job + '.run_telemetry'])))
        if job == 'monitoring-system':
            jobs[-1]['failed_units_enabled'] = active and enabled(values[job + '.failed_units'])
        if active and effective['activation_reasons'][job] == 'configuration_unknown':
            invalid_configuration(jobs[-1])
        if job in THRESHOLD_METRICS:
            metrics = THRESHOLD_METRICS[job]
            if thresholds is None:
                jobs[-1]['effective_thresholds'] = None
                invalid_configuration(jobs[-1])
            else:
                jobs[-1]['effective_thresholds'] = {metric: thresholds[metric] for metric in metrics}
                published_metrics.update(metrics)
    if not jobs:
        raise ValueError('empty job definitions')
    if thresholds is not None and published_metrics != set(thresholds):
        raise ValueError('unmapped monitoring threshold')
    by_job = {row['job_id']: row for row in jobs}

    def target_rows(job, parse, raw, project):
        row = by_job.get(job)
        if row is None or not row['enabled']:
            return []
        try:
            if row.get('configuration_status') == 'invalid' or raw is None:
                raise ValueError('invalid target declaration')
            return [project(k, v) for k, v in sorted(parse(raw).items())]
        except (ValueError, KeyError, TypeError, RecursionError):
            invalid_configuration(row)
            # Unknown is not a verified empty selection.
            return None

    def parse_paths(raw):
        paths = configured_paths(raw)
        configured_path_users(path_user_settings, paths)
        return paths

    units = target_rows('monitoring-services', configured_services, service_settings,
                        lambda k, v: dict(name=k, expected=v))
    paths = target_rows('monitoring-paths', parse_paths, path_settings,
                        lambda k, v: dict(path=k, severity=v))
    details = dict(snapshot_version=1, snapshot_status='complete',
                   cron_timezone=timezone, git_commit=revision,
                   snapshot_interval_s=interval, snapshot_offset_s=offset,
                   groups=groups, jobs=sorted(jobs, key=lambda row: row['job_id']),
                   services=units, paths=paths)
    details['monitoring_profile'] = effective.get('monitoring_profile', 'disabled')
    details['snapshot_hash'] = sha256(canonical(details).encode('ascii')).hexdigest()
    return details


def bucket(now, interval, offset):
    return (now - offset) // interval


def conditional_state(rows):
    return {row['job_id']: [row['enabled'], row['activation_reason']]
            for row in rows if row['job_id'] in sc.CONDITIONAL_JOBS}


def conditional_plan_state(effective):
    return {job: [job in effective['launch_tokens'], effective['activation_reasons'][job]]
            for job in sc.CONDITIONAL_JOBS if job in effective['activation_reasons']}


def needs_publish(previous, interval, offset, identity, now, activation=None):
    current = bucket(now, interval, offset)
    return (previous.get('device_id') != identity or
            previous.get('interval') != interval or
            previous.get('offset') != offset or
            previous.get('bucket') != current or
            (activation is not None and previous.get('conditional_jobs') != activation))


def read_state(path):
    text, _ = cfg.read_secure(path, optional=True, gid=0, mode=0o600)
    if text is None:
        return {}
    try:
        result = json.loads(text)
        return result if isinstance(result, dict) else {}
    except ValueError:
        return {}


def write_state(path, details, identity, now):
    cfg.secure_dir(path.parent)
    record = dict(device_id=identity, snapshot_hash=details['snapshot_hash'],
                  interval=details['snapshot_interval_s'], offset=details['snapshot_offset_s'],
                  bucket=bucket(now, details['snapshot_interval_s'], details['snapshot_offset_s']),
                  conditional_jobs=conditional_state(details['jobs']))
    fd, name = tempfile.mkstemp(prefix='.snapshot-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(canonical(record) + '\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def publish(details):
    # Strict broker acknowledgement; do not mark success on disabled or failed output.
    command = '''
        set -eu
        source /opt/server-tools/lib/output.sh
        output_ready || exit $?
        details=$(cat)
        event=$(output_build_event info config-snapshot "Effective configuration snapshot" 0 "$details")
        output_publish_prepared "$event"
    '''
    result = subprocess.run(['/usr/bin/timeout', '--signal=TERM', '--kill-after=2s', '5s',
                             '/usr/bin/bash', '-c', command],
                            input=canonical(details), text=True, check=False)
    return result.returncode


def due(effective, now):
    identity = cfg.read_secure(Path('/etc/server-tools/device-id'), gid=0, mode=0o600)[0].strip()
    interval, offset = snapshot_timing(effective['snapshot_settings'], identity)
    return needs_publish(read_state(STATE), interval, offset, identity, now, conditional_plan_state(effective))


def main():
    if os.geteuid() != 0:
        return 1
    try:
        effective = json.load(sys.stdin)
        identity = cfg.read_secure(Path('/etc/server-tools/device-id'), gid=0, mode=0o600)[0].strip()
        interval, offset = snapshot_timing(effective['snapshot_settings'], identity)
        now = int(time.time())
        previous = read_state(STATE)
        if not needs_publish(previous, interval, offset, identity, now, conditional_plan_state(effective)):
            return 0
        jobs_text, _ = cfg.read_secure(sc.JOBS)
        revision = cfg.read_secure(Path('/var/lib/server-tools/public/revision'))[0].strip()
        if not re.fullmatch(r'[0-9a-f]{40,64}', revision):
            raise ValueError('revision')
        # Reuse the validated declarations captured with the effective plan.
        # Missing declarations are unknown, not empty; all job rows still publish.
        targets = effective['monitoring_targets']
        service_settings = json.dumps(targets['monitoring-services']) if 'monitoring-services' in targets else None
        path_settings = json.dumps(targets['monitoring-paths']) if 'monitoring-paths' in targets else None
        try:
            thresholds = read_effective_thresholds()
        except (cfg.ConfigError, ValueError, OSError, KeyError, TypeError, RuntimeError):
            thresholds = None
        details = snapshot_details(jobs_text, effective, service_settings, cron_timezone(),
                                   revision, identity, path_settings, thresholds=thresholds)
        rc = publish(details)
        if rc == 2:  # output_ready: intentionally disabled
            return 0
        if rc:
            return 1
        write_state(STATE, details, identity, now)
    except (cfg.ConfigError, ValueError, OSError, KeyError, TypeError, RuntimeError,
            subprocess.SubprocessError):
        # Do not log raw configuration strings or exception payloads.
        print('server-tools: CONFIG_SNAPSHOT_INVALID', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
