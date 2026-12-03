#!/usr/bin/python3
"""Derive scheduler defaults from jobs.conf; use the shared file lifecycle."""
import argparse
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

def defaults(text):
    groups, overrides = {}, {}
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        fields = line.split('|')
        if len(fields) != 7:
            raise cfg.ConfigError('CONFIG_INVALID_SYNTAX', JOBS, number)
        job, group, schedule, delay, timeout, user, script = fields
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]*', job) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_-]*', group):
            raise cfg.ConfigError('CONFIG_INVALID_SYNTAX', JOBS, number)
        if job + '.enabled' in overrides:
            raise cfg.ConfigError('CONFIG_DUPLICATE_KEY', JOBS, number, job)
        groups[group] = 'disabled'
        for key, value in zip(('enabled','schedule','random_delay','timeout','user'), ('true',schedule,delay,timeout,user)):
            overrides[job + '.' + key] = value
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

    def expand(field, lo, hi):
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

    slots = [h * 60 + m for h in expand(hour, 0, 23)
             for m in expand(minute, 0, 59)]
    if not slots:
        return None
    gaps = {b - a for a, b in zip(slots, slots[1:] + [slots[0] + 1440])}
    return gaps.pop() * 60 if len(gaps) == 1 else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('sync','read'))
    args = parser.parse_args()
    try:
        central = defaults(cfg.read_secure(JOBS)[0])
        result = []
        for name, template in zip(('scheduler-groups.conf','jobs.local.conf'), central):
            target = LOCAL / name
            if args.action == 'sync':
                print(f'{name}: {cfg.sync(JOBS, target, 0, 0o600, central_text=template)}')
            else:
                local, _ = cfg.read_secure(target, optional=True, gid=0, mode=0o600)
                values = cfg.effective(template, local or '', JOBS, target)
                for key, value in values.items():
                    field = key.rsplit('.',1)[-1] if name == 'jobs.local.conf' else 'enabled'
                    valid = True
                    if field == 'enabled':
                        valid = value.lower() in ('true','false','1','0','yes','no','on','off','enabled','disabled')
                    elif field == 'random_delay':
                        valid = bool(re.fullmatch(r'0|[1-9][0-9]{0,5}', value))
                    elif field == 'timeout':
                        valid = bool(re.fullmatch(r'0|[1-9][0-9]{0,6}', value))
                    elif field == 'user':
                        valid = bool(re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]*', value))
                    elif field == 'schedule':
                        valid = valid_schedule(value)
                    if not valid:
                        raise cfg.ConfigError('CONFIG_INVALID_VALUE', target, key=key)
                result.append(values)
        if args.action == 'read':
            intervals = {key[:-len('.schedule')]: nominal_interval_seconds(value)
                         for key, value in result[1].items() if key.endswith('.schedule')}
            print(json.dumps(dict(groups=result[0], jobs=result[1], intervals=intervals)))
    except cfg.ConfigError as exc:
        print(json.dumps(exc.details('scheduler_aborted')), file=sys.stderr)
        return 1
    return 0

if __name__ == '__main__':
    sys.exit(main())
