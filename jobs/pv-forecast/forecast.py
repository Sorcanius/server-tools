#!/usr/bin/python3
"""Generic, non-privileged PV generation forecast; no site profile in Git."""
import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import grp
import json
import math
import os
from pathlib import Path
import sys
import time
from urllib.parse import urlencode
from urllib.request import urlopen
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'lib'))
import config as shared

DEFAULTS = HERE / 'config.conf'
LOCAL = Path('/etc/server-tools/jobs/pv-forecast/config.conf')
UTC = timezone.utc
FIELDS = ('global_tilted_irradiance', 'temperature_2m')
MODEL = 'gti-noct-v1'
API = 'https://api.open-meteo.com/v1/forecast'


class ForecastError(Exception):
    pass


def fail(key, expected, missing=False):
    raise shared.ConfigError(
        'CONFIG_MISSING_VALUE' if missing else 'CONFIG_INVALID_VALUE',
        LOCAL, key=key, expected=expected)


def number(value, key, lo, hi):
    if isinstance(value, bool):
        fail(key, 'Numeric value in allowed range')
    try:
        n = float(value)
    except (ValueError, TypeError, OverflowError):
        fail(key, 'Numeric value in allowed range')
    if not math.isfinite(n) or not lo <= n <= hi:
        fail(key, f'Numeric value between {lo} and {hi}')
    return n


def integer(value, key, lo, hi):
    n = number(value, key, lo, hi)
    if n != int(n):
        fail(key, 'Integer required')
    return int(n)


def decode(value, key):
    def no_duplicates(pairs):
        out = {}
        for k, v in pairs:
            if k in out:
                raise ValueError()
            out[k] = v
        return out
    try:
        return json.loads(value, object_pairs_hook=no_duplicates)
    except (ValueError, RecursionError):
        fail(key, 'Valid JSON without duplicate keys')


def settings(values):
    for key in ('latitude', 'longitude', 'timezone'):
        if not values[key]:
            fail(key, 'Local site setting required', True)
    latitude = number(values['latitude'], 'latitude', -90, 90)
    longitude = number(values['longitude'], 'longitude', -180, 180)
    try:
        zone = ZoneInfo(values['timezone'])
    except (ZoneInfoNotFoundError, ValueError):
        fail('timezone', 'Valid IANA timezone')
    panels = decode(values['panels'], 'panels')
    limits = decode(values['mppt_limits'], 'mppt_limits')
    if not isinstance(panels, list) or not panels:
        fail('panels', 'Nonempty JSON panel array', not panels)
    if len(panels) > 256:
        fail('panels', 'At most 256 panels per job')
    if not isinstance(limits, dict):
        fail('mppt_limits', 'JSON object of MPPT limits')
    for k, v in limits.items():
        if not k or len(k) > 64:
            fail('mppt_limits', 'Nonempty MPPT identifiers up to 64 characters')
        limits[k] = number(v, 'mppt_limits', 1, 10000000)
    valid = {'wp', 'azimuth_deg', 'tilt_deg', 'loss_factor', 'bifacial_gain',
             'temperature_coefficient', 'noct_c', 'mppt'}
    out = []
    for p in panels:
        if not isinstance(p, dict) or set(p) - valid or not {'wp','azimuth_deg','tilt_deg'} <= set(p):
            fail('panels', 'Panel objects with wp, azimuth_deg, tilt_deg and documented optional fields')
        az = number(p['azimuth_deg'], 'panels', 0, 360) % 360
        tilt = number(p['tilt_deg'], 'panels', 0, 90)
        mppt = p.get('mppt')
        if mppt is not None and (not isinstance(mppt, str) or mppt not in limits):
            fail('panels', 'MPPT reference must identify a configured MPPT limit')
        out.append(dict(wp=number(p['wp'],'panels',1,10000),
                        orientation=(tilt, az if tilt else 180),
                        loss=number(p.get('loss_factor',1),'panels',0,1),
                        gain=number(p.get('bifacial_gain',0),'panels',0,1),
                        gamma=number(p.get('temperature_coefficient',-0.004),'panels',-0.02,0),
                        noct=number(p.get('noct_c',45),'panels',20,90),
                        mppt=mppt))
    if len({p['orientation'] for p in out}) > 16:
        fail('panels', 'At most 16 distinct orientations per job')
    if values['temperature_correction'] not in ('true','false'):
        fail('temperature_correction', 'true or false')
    return dict(latitude=latitude, longitude=longitude, zone=zone, panels=out,
                limits=limits, days=integer(values['forecast_days'],'forecast_days',1,7),
                short=integer(values['short_hours'],'short_hours',1,48),
                timeout=integer(values['http_timeout_seconds'],'http_timeout_seconds',1,30),
                attempts=integer(values['http_attempts'],'http_attempts',1,3),
                temperature=values['temperature_correction']=='true')


def load():
    central, _ = shared.read_secure(DEFAULTS)
    local, _ = shared.read_secure(LOCAL, optional=True,
                                  gid=grp.getgrnam('server-tools').gr_gid, mode=0o640)
    return settings(shared.effective(central, local or '', DEFAULTS, LOCAL))


def sync():
    gid = grp.getgrnam('server-tools').gr_gid
    # Check every existing directory before changing permissions.
    for directory in (LOCAL.parent.parent, LOCAL.parent):
        shared.secure_dir(directory.parent)
        directory.mkdir(mode=0o750, exist_ok=True)
        shared.secure_dir(directory)
        os.chown(directory, 0, gid)
        os.chmod(directory, 0o750)
    return shared.sync(DEFAULTS, LOCAL, gid)


def fetch(c, orientation):
    tilt, az = orientation
    args = dict(latitude=c['latitude'], longitude=c['longitude'], tilt=tilt,
                azimuth=az-180, timezone='GMT', timeformat='unixtime',
                hourly=','.join(FIELDS), minutely_15=','.join(FIELDS),
                forecast_days=c['days']+2, forecast_minutely_15=4*c['short']+8)
    url = API+'?'+urlencode(args)
    for attempt in range(c['attempts']):
        try:
            with urlopen(url, timeout=c['timeout']) as response:
                raw = response.read(2*1024*1024+1)
            if len(raw) > 2*1024*1024:
                raise ValueError()
            data = json.loads(raw)
            return {step: read_series(data[key], step) for key, step in
                    (('hourly',3600),('minutely_15',900))}
        except (OSError, ValueError, KeyError, TypeError, ForecastError):
            if attempt+1 < c['attempts']:
                time.sleep(2**attempt)
    # Do not log request URLs, response bodies, or coordinates.
    raise ForecastError('WEATHER_DATA_UNAVAILABLE')


def read_series(data, step):
    ts = data['time']
    columns = [data[k] for k in FIELDS]
    if not isinstance(ts,list) or not ts or any(len(x)!=len(ts) for x in columns):
        raise ForecastError('WEATHER_DATA_INVALID')
    result = {}
    previous = None
    for t, gti, temp in zip(ts,*columns):
        if type(t) is not int or t%step or (previous is not None and t!=previous+step):
            raise ForecastError('WEATHER_DATA_INVALID')
        previous=t
        # API labels radiation averages at the END of each interval.
        result[t-step]=(gti,temp)
    return result


def power(c, weather):
    total = 0.0
    groups = defaultdict(float)
    for p in c['panels']:
        gti, temp = weather[p['orientation']]
        if not isinstance(gti,(float,int)) or isinstance(gti,bool) or not math.isfinite(gti):
            raise ForecastError('WEATHER_DATA_MISSING')
        gti = max(0,gti)
        correction = 1.0
        if c['temperature'] and gti:
            if not isinstance(temp,(float,int)) or isinstance(temp,bool) or not math.isfinite(temp):
                raise ForecastError('WEATHER_DATA_MISSING')
            cell = temp + (p['noct']-20)*gti/800
            correction = max(0,1+p['gamma']*(cell-25))
        watts = p['wp']*gti/1000*correction*p['loss']*(1+p['gain'])
        if p['mppt'] is None:
            total += watts
        else:
            groups[p['mppt']] += watts
    return total + sum(min(v,c['limits'][k]) for k,v in groups.items())


def iso(t):
    return datetime.fromtimestamp(t,UTC).isoformat()


def day_start(day,zone):
    return int(datetime.combine(day,datetime.min.time(),zone).timestamp())


def forecast(c, series, now, forecast_id):
    """Emit daily chunks with no coordinates, orientations or panel identifiers."""
    start = math.ceil(now/900)*900
    switch = math.floor((start+c['short']*3600)/3600)*3600
    today = datetime.fromtimestamp(now,c['zone']).date()
    end = day_start(today+timedelta(days=c['days']),c['zone'])
    if start >= end:
        raise ForecastError('FORECAST_WINDOW_EMPTY')
    by_day = defaultdict(list)
    t = start
    while t < end:
        # Keep the transition aligned to a full UTC hour. If start is after
        # switch (e.g. short window), wait until the next hour on 15-min data.
        step = 900 if t < switch or t%3600 else 3600
        try:
            watts = power(c,{orientation: data[step][t] for orientation,data in series.items()})
        except KeyError:
            raise ForecastError('WEATHER_DATA_INCOMPLETE') from None
        # Split an interval at local midnight, including fractional offsets.
        stop = min(t+step,end)
        part=t
        while part<stop:
            day=datetime.fromtimestamp(part,c['zone']).date()
            boundary=day_start(day+timedelta(days=1),c['zone'])
            part_end=min(stop,boundary)
            if part_end<=part:
                raise ForecastError('FORECAST_WINDOW_INVALID')
            duration=part_end-part
            by_day[day].append(dict(start_utc=iso(part),end_utc=iso(part_end),
                 duration_seconds=duration,power_w=round(watts,2),
                 energy_wh=round(watts*duration/3600,3)))
            part=part_end
        t+=step
    result=[]
    for day,intervals in sorted(by_day.items()):
        peak=max(intervals,key=lambda x:x['power_w'])
        result.append(dict(forecast_id=forecast_id,generated_at_utc=iso(now),
                    forecast_date=day.isoformat(),provider='open-meteo',model_version=MODEL,
                    complete_day=(intervals[0]['start_utc']==iso(day_start(day,c['zone']))
                                  and intervals[-1]['end_utc']==iso(day_start(day+timedelta(days=1),c['zone']))),
                    energy_wh=round(sum(x['energy_wh'] for x in intervals),3),
                    peak_w=peak['power_w'],peak_start_utc=peak['start_utc'],intervals=intervals))
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['sync','forecast'])
    args=parser.parse_args()
    try:
        if args.action=='sync':
            sync()
        else:
            c=load()
            now=time.time()
            series={o:fetch(c,o) for o in sorted({p['orientation'] for p in c['panels']})}
            records=forecast(c,series,now,str(uuid4()))
            # Calculate everything before sending any result.
            for record in records:
                print(json.dumps(record,separators=(',',':'),allow_nan=False))
        return 0
    except shared.ConfigError as exc:
        details=exc.details('sync_aborted' if args.action=='sync' else 'job_aborted')
    except ForecastError as exc:
        details=dict(error_code=str(exc),action='job_aborted')
    except Exception:
        details=dict(error_code='PV_FORECAST_FAILED',action='job_aborted')
    # Never print an exception containing personal configuration or a URL.
    print(json.dumps(details),file=sys.stderr if args.action=='sync' else sys.stdout)
    return 1


if __name__=='__main__':
    sys.exit(main())
