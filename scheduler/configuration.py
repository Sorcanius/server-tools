#!/usr/bin/python3
"""Derive scheduler defaults from jobs.conf; use the shared file lifecycle."""
import argparse
from datetime import date
from decimal import Decimal
from fractions import Fraction
from functools import lru_cache
from hashlib import sha256
from uuid import UUID, RFC_4122
import json
from pathlib import Path
import re
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
import config as cfg

ROOT = Path(__file__).resolve().parents[1]
JOBS = ROOT / 'config/jobs.conf'
LOCAL = Path('/etc/server-tools/scheduler')
SETTINGS = ROOT / 'config/scheduler.conf'

# Declarative job-default overlays; resolution is shared by dispatch and snapshots.
MONITORING_PROFILES = {
    'disabled': {},
    'enabled': {},
    'lxc': {'monitoring-smart.enabled': 'false', 'monitoring-raid.enabled': 'false',
            'monitoring-system.failed_units': 'false'},
    'proxmox': {'monitoring-proxmox.enabled': 'true',
                'monitoring-proxmox-storage.enabled': 'true'},
}
MONITORING_DEFAULTS = {'monitoring-proxmox.enabled': 'false',
                       'monitoring-proxmox-storage.enabled': 'false'}


def resolve_monitoring_profile(groups, jobs, local_overrides):
    """Apply profile defaults, then explicit job overrides; group gating stays separate."""
    groups, jobs = dict(groups), dict(jobs)
    profile = groups.get('monitoring', 'disabled').lower()
    if profile not in MONITORING_PROFILES:
        raise cfg.ConfigError('CONFIG_INVALID_VALUE', LOCAL / 'scheduler-groups.conf', key='monitoring')
    if 'monitoring' in groups:
        groups['monitoring'] = 'disabled' if profile == 'disabled' else 'enabled'
    for overlay in (MONITORING_DEFAULTS, MONITORING_PROFILES[profile], local_overrides):
        jobs.update({k: v for k, v in overlay.items() if k in jobs})
    return groups, jobs, profile


def defaults(text):
    groups, overrides = {}, {}
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        fields = line.split('|')
        if len(fields) not in (7, 10):
            raise cfg.ConfigError('CONFIG_INVALID_SYNTAX', JOBS, number)
        job, group, schedule, delay, timeout, user, script = fields[:7]
        service, telemetry, expected = fields[7:] if len(fields) == 10 else (job, 'false', 'null')
        if not re.fullmatch(r'[a-z][a-z0-9-]{0,62}', service):
            raise cfg.ConfigError('CONFIG_INVALID_SYNTAX', JOBS, number)
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]*', job) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_-]*', group):
            raise cfg.ConfigError('CONFIG_INVALID_SYNTAX', JOBS, number)
        if job + '.enabled' in overrides:
            raise cfg.ConfigError('CONFIG_DUPLICATE_KEY', JOBS, number, job)
        groups[group] = 'disabled'
        if job == 'monitoring-system':
            overrides[job + '.failed_units'] = 'true'
        for key, value in zip(('enabled','schedule','random_delay','timeout','user','run_telemetry','expected_duration_s'), ('true',schedule,delay,timeout,user,telemetry,expected)):
            overrides[job + '.' + key] = value
    overrides.update({k: v for k, v in MONITORING_DEFAULTS.items() if k in overrides})
    return tuple(''.join(f'{k}={json.dumps(v)}\n' for k,v in mapping.items()) for mapping in (groups, overrides))

def valid_schedule(value):
    fields = value.split()
    if len(fields) != 5:
        return False
    for field, (lo, hi) in zip(fields, ((0,59),(0,23),(1,31),(1,12),(0,7))):
        for atom in field.split(','):
            match = re.fullmatch(r'(\*|[0-9]{1,2}(?:-[0-9]{1,2})?)(?:/([1-9][0-9]{0,2}))?', atom)
            if not match:
                return False
            base = match.group(1)
            if base != '*':
                nums = [int(n) for n in base.split('-')]
                if any(n < lo or n > hi for n in nums) or nums != sorted(nums):
                    return False
    return True

def nominal_interval_seconds(schedule):
    """Fixed daily-cycle interval of nominal cron slots, not execution jitter.

    Restricted calendar fields or unequal cyclic gaps have no single interval.
    Match the scheduler's minute/hour range and step semantics.
    """
    if not valid_schedule(schedule):
        return None
    minute, hour, dom, month, dow = schedule.split()
    if (dom, month, dow) != ('*', '*', '*'):
        return None

    slots = daily_slots(minute, hour)
    if not slots:
        return None
    gaps = {b - a for a, b in zip(slots, slots[1:] + [slots[0] + 1440])}
    return gaps.pop() * 60 if len(gaps) == 1 else None


def expand_cron_field(field, lo, hi):
    """Expand a validated numeric cron field using the current scheduler semantics."""
    values = set()
    for atom in field.split(','):
        base, sep, step = atom.partition('/')
        stride = int(step) if sep else 1
        if base == '*':
            start, end = lo, hi
        elif '-' in base:
            start, end = map(int, base.split('-'))
        else:
            start = end = int(base)
        values.update(range(start, end + 1, stride))
    return sorted(values)


def daily_slots(minute, hour):
    return [h * 60 + m for h in expand_cron_field(hour, 0, 23)
            for m in expand_cron_field(minute, 0, 59)]


@lru_cache(maxsize=256)
def shortest_regular_interval_seconds(schedule):
    """Minimum nominal wall-clock gap, not the DST-dependent elapsed interval.

    Use the repeating 400-year Gregorian calendar for restricted dates.
    Preserve the existing cron DOM/DOW OR and Sunday 0/7 semantics.
    Return None for invalid or impossible schedules; never guess a fallback.
    """
    if not valid_schedule(schedule):
        return None
    minute, hour, dom, month, dow = schedule.split()
    slots = daily_slots(minute, hour)
    intra = min((b - a for a, b in zip(slots, slots[1:])), default=None)

    if (dom, month, dow) == ('*', '*', '*'):
        day_gap = 1
    else:
        days = set(expand_cron_field(dom, 1, 31))
        months = set(expand_cron_field(month, 1, 12))
        weekdays = {v % 7 for v in expand_cron_field(dow, 0, 7)}
        first = previous = None
        day_gap = None
        start = date(2000, 1, 1).toordinal()
        end = date(2400, 1, 1).toordinal()
        for ordinal in range(start, end):
            day = date.fromordinal(ordinal)
            if day.month not in months:
                continue
            dom_ok = day.day in days
            dow_ok = (day.weekday() + 1) % 7 in weekdays
            if dom == '*':
                matches = dow_ok
            elif dow == '*':
                matches = dom_ok
            else:
                matches = dom_ok or dow_ok
            if not matches:
                continue
            if first is None:
                first = ordinal
            if previous is not None:
                gap = ordinal - previous
                day_gap = gap if day_gap is None else min(day_gap, gap)
                if day_gap == 1:
                    break
            previous = ordinal
        if first is None:
            return None
        if day_gap != 1:
            wrap = first + (end - start) - previous
            day_gap = wrap if day_gap is None else min(day_gap, wrap)

    across = day_gap * 1440 + slots[0] - slots[-1]
    return 60 * (across if intra is None else min(intra, across))


def automatic_delay_limit(interval_s, asymptotic_limit_s=7200, damping_multiplier=3):
    """Compute floor(A*T/(A*M+T)) without floating-point rounding."""
    if type(interval_s) is not int or interval_s <= 0:
        raise ValueError('interval_s must be a positive integer')
    if type(asymptotic_limit_s) is not int or asymptotic_limit_s < 0:
        raise ValueError('asymptotic_limit_s must be a nonnegative integer')
    if type(damping_multiplier) not in (int, Decimal):
        raise ValueError('damping_multiplier must be an integer or finite Decimal')
    if isinstance(damping_multiplier, Decimal) and not damping_multiplier.is_finite():
        raise ValueError('damping_multiplier must be finite')
    if damping_multiplier < 1:
        raise ValueError('damping_multiplier must be at least 1')
    multiplier = Fraction(damping_multiplier)
    limit = asymptotic_limit_s
    return int(Fraction(limit * interval_s, 1) / (limit * multiplier + interval_s))


def device_delay_factor(device_id):
    """Stable 0..100 factor for the canonical installation UUID v4."""
    if not isinstance(device_id, str):
        raise ValueError('device_id must be a canonical UUID v4')
    parsed = UUID(device_id)
    if str(parsed) != device_id or parsed.version != 4 or parsed.variant != RFC_4122:
        raise ValueError('device_id must be a canonical UUID v4')
    return int.from_bytes(sha256(device_id.encode('ascii')).digest(), 'big') % 101


def automatic_offset_seconds(max_delay_s, factor):
    if type(max_delay_s) is not int or max_delay_s < 0:
        raise ValueError('max_delay_s must be a nonnegative integer')
    if type(factor) is not int or not 0 <= factor <= 100:
        raise ValueError('factor must be an integer between 0 and 100')
    return max_delay_s * factor // 100


def shifted_slot(dispatch_minute, offset_s):
    """Return nominal slot and effective due epoch for a dispatch minute.

    A caller still needs cron matching, catch-up, locking and start validation.
    """
    if type(dispatch_minute) is not int or dispatch_minute % 60:
        raise ValueError('dispatch_minute must be a minute-aligned epoch')
    if type(offset_s) is not int or offset_s < 0:
        raise ValueError('offset_s must be a nonnegative integer')
    minutes, _ = divmod(offset_s, 60)
    nominal = dispatch_minute - minutes * 60
    return nominal, nominal + offset_s


def delay_settings(values):
    enabled = values['automatic_delay_enabled']
    limit = values['asymptotic_time_limit']
    multiplier = values['damping_multiplier']
    if enabled not in ('true', 'false'):
        raise ValueError('automatic_delay_enabled')
    if not re.fullmatch(r'0|[1-9][0-9]{0,5}', limit):
        raise ValueError('asymptotic_time_limit')
    if not re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,6})?', multiplier) or Decimal(multiplier) < 1:
        raise ValueError('damping_multiplier')
    return enabled == 'true', int(limit), Decimal(multiplier)


def effective_delay_plans(jobs, local_overrides, settings, identity=None):
    enabled, limit, multiplier = delay_settings(settings)
    factor = device_delay_factor(identity) if enabled else None
    plans = {}
    for key, schedule in jobs.items():
        if not key.endswith('.schedule'):
            continue
        job = key[:-len('.schedule')]
        delay_key = job + '.random_delay'
        if enabled and delay_key not in local_overrides:
            interval = shortest_regular_interval_seconds(schedule)
            if interval is None:
                # An impossible schedule has no due slots. Do not invent a delay.
                plans[job] = {'source': 'unavailable', 'max_delay_s': None, 'offset_s': None}
                continue
            maximum = automatic_delay_limit(interval, limit, multiplier)
            plans[job] = {'source': 'auto', 'max_delay_s': maximum,
                          'offset_s': automatic_offset_seconds(maximum, factor)}
        else:
            plans[job] = {'source': 'override' if delay_key in local_overrides else 'legacy',
                          'max_delay_s': int(jobs[delay_key]), 'offset_s': None}
    return plans


def launch_tokens(text, groups, jobs, plans):
    """Fingerprint only effective execution settings, not local comments."""
    result = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        fields = line.split('|')
        job, group, _, _, _, _, script = fields[:7]
        if (groups[group].lower() not in ('true','1','yes','on','enabled')
                or jobs[job + '.enabled'].lower() not in ('true','1','yes','on','enabled')
                or plans[job]['source'] == 'unavailable'):
            continue
        execution = {k: v for k, v in jobs.items() if k.startswith(job + '.')}
        record = [job, group, script, execution, plans[job]]
        result[job] = sha256(json.dumps(record, sort_keys=True).encode('utf-8')).hexdigest()
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('sync','read'))
    args = parser.parse_args()
    try:
        jobs_text = cfg.read_secure(JOBS)[0]
        central = defaults(jobs_text)
        settings_target = LOCAL / 'scheduler.conf'
        settings_template = cfg.read_secure(SETTINGS)[0]
        if args.action == 'sync':
            print(f'scheduler.conf: {cfg.sync(SETTINGS, settings_target, 0, 0o600)}')
        else:
            settings_local, _ = cfg.read_secure(settings_target, optional=True, gid=0, mode=0o600)
            settings = cfg.effective(settings_template, settings_local or '', SETTINGS, settings_target)
            try:
                automatic, _, _ = delay_settings(settings)
            except ValueError as exc:
                raise cfg.ConfigError('CONFIG_INVALID_VALUE', settings_target, key=str(exc)) from None
        result = []
        local_overrides = {}
        for name, template in zip(('scheduler-groups.conf','jobs.local.conf'), central):
            target = LOCAL / name
            if args.action == 'sync':
                print(f'{name}: {cfg.sync(JOBS, target, 0, 0o600, central_text=template)}')
            else:
                local, _ = cfg.read_secure(target, optional=True, gid=0, mode=0o600)
                values = cfg.effective(template, local or '', JOBS, target)
                if name == 'jobs.local.conf':
                    local_overrides = cfg.parse(local or '', target, allowed=values)
                for key, value in values.items():
                    field = key.rsplit('.',1)[-1] if name == 'jobs.local.conf' else 'enabled'
                    valid = True
                    if name == 'scheduler-groups.conf' and key == 'monitoring':
                        valid = value.lower() in MONITORING_PROFILES
                    elif field in ('enabled', 'run_telemetry', 'failed_units'):
                        valid = value.lower() in ('true','false','1','0','yes','no','on','off','enabled','disabled')
                    elif field == 'random_delay':
                        valid = bool(re.fullmatch(r'0|[1-9][0-9]{0,5}', value))
                    elif field == 'timeout':
                        valid = bool(re.fullmatch(r'0|[1-9][0-9]{0,6}', value))
                    elif field == 'expected_duration_s':
                        valid = value == 'null' or bool(re.fullmatch(r'[1-9][0-9]{0,6}', value))
                    elif field == 'user':
                        valid = bool(re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]*', value))
                    elif field == 'schedule':
                        valid = valid_schedule(value)
                    if not valid:
                        raise cfg.ConfigError('CONFIG_INVALID_VALUE', target, key=key)
                result.append(values)
        if args.action == 'read':
            result[0], result[1], profile = resolve_monitoring_profile(*result, local_overrides)
            intervals = {key[:-len('.schedule')]: nominal_interval_seconds(value)
                         for key, value in result[1].items() if key.endswith('.schedule')}
            for key, value in result[1].items():
                if key.endswith('.expected_duration_s') and value != 'null':
                    job = key[:-len('.expected_duration_s')]
                    if result[1][job + '.run_telemetry'].lower() not in ('true','1','yes','on','enabled'):
                        raise cfg.ConfigError('CONFIG_INVALID_VALUE', LOCAL / 'jobs.local.conf', key=key)
            identity = None
            if automatic:
                identity_path = Path('/etc/server-tools/device-id')
                identity = cfg.read_secure(identity_path, gid=0, mode=0o600)[0].strip()
                try:
                    device_delay_factor(identity)
                except ValueError:
                    raise cfg.ConfigError('CONFIG_INVALID_VALUE', identity_path) from None
            plans = effective_delay_plans(result[1], local_overrides, settings, identity)
            tokens = launch_tokens(jobs_text, result[0], result[1], plans)
            print(json.dumps(dict(groups=result[0], jobs=result[1], monitoring_profile=profile, intervals=intervals,
                                  delay_plans=plans, launch_tokens=tokens,
                                  snapshot_settings={k: settings[k] for k in ('snapshot_interval_s',
                                      'asymptotic_time_limit', 'damping_multiplier')})))
    except cfg.ConfigError as exc:
        print(json.dumps(exc.details('scheduler_aborted')), file=sys.stderr)
        return 1
    return 0

if __name__ == '__main__':
    sys.exit(main())
