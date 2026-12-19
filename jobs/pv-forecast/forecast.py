#!/usr/bin/python3
"""Generic, non-privileged PV generation forecast; no site profile in Git."""
import argparse
import calendar
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import grp
import json
import math
import os
from pathlib import Path
import sys
import stat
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
EXTRA_FIELDS = {
    'shortwave_radiation': 'shortwave_radiation_w_m2',
    'direct_radiation': 'direct_radiation_w_m2',
    'diffuse_radiation': 'diffuse_radiation_w_m2',
    'direct_normal_irradiance': 'direct_normal_irradiance_w_m2',
    'cloud_cover': 'cloud_cover_percent',
}
FIELDS = ('global_tilted_irradiance', 'temperature_2m', *EXTRA_FIELDS)
MODEL = 'gti-noct-v2'  # unchanged power model; interval diagnostics are additive
MAX_FORECAST_DAYS = 14  # two days of UTC/API boundary padding
FINE_HOURS = 48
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


def forecast_intervals(value):
    stages = decode(value, 'forecast_intervals')
    if not isinstance(stages, list) or not 1 <= len(stages) <= MAX_FORECAST_DAYS:
        fail('forecast_intervals', f'JSON array of 1 to {MAX_FORECAST_DAYS} daily intervals')
    if any(type(s) is not int or s < 300 or s > 86400 or 86400 % s
           for s in stages):
        fail('forecast_intervals', 'Integer seconds 300..86400 dividing 86400')
    return stages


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
                limits=limits, intervals=forecast_intervals(values['forecast_intervals']),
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
        metadata = directory.lstat()
        if metadata.st_gid != gid:
            os.chown(directory, 0, gid)
        if stat.S_IMODE(metadata.st_mode) != 0o750:
            os.chmod(directory, 0o750)
    return shared.sync(DEFAULTS, LOCAL, gid)


def weather_args(c, orientation):
    tilt, az = orientation
    args = dict(latitude=c['latitude'], longitude=c['longitude'], tilt=tilt,
                azimuth=az-180, timezone='GMT', timeformat='unixtime',
                hourly=','.join(FIELDS), forecast_days=len(c['intervals'])+2,
                past_days=1)
    # Only the first three local dates can intersect the next 48 hours.
    if any(s < 3600 for s in c['intervals'][:3]):
        args.update(minutely_15=','.join(FIELDS),
                    forecast_minutely_15=4*FINE_HOURS+8, past_minutely_15=4)
    return args


def fetch(c, orientation):
    args = weather_args(c, orientation)
    url = API+'?'+urlencode(args)
    for attempt in range(c['attempts']):
        try:
            with urlopen(url, timeout=c['timeout']) as response:
                raw = response.read(2*1024*1024+1)
            if len(raw) > 2*1024*1024:
                raise ValueError()
            data = json.loads(raw)
            sources = [('hourly',3600)]
            if 'minutely_15' in args:
                sources.append(('minutely_15',900))
            return {step: read_series(data[key], step) for key, step in sources}
        except (OSError, ValueError, KeyError, TypeError, ForecastError):
            if attempt+1 < c['attempts']:
                time.sleep(2**attempt)
    # Do not log request URLs, response bodies, or coordinates.
    raise ForecastError('WEATHER_DATA_UNAVAILABLE')


def finite(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value)


def read_series(data, step):
    ts = data['time']
    columns = [data[k] for k in FIELDS[:2]]
    if not isinstance(ts,list) or not ts or any(len(x)!=len(ts) for x in columns):
        raise ForecastError('WEATHER_DATA_INVALID')
    extra = {name: data.get(name) for name in EXTRA_FIELDS}
    for name, values in extra.items():
        if not isinstance(values, list) or len(values) != len(ts):
            extra[name] = [None] * len(ts)
    result = {}
    previous = None
    for i, (t, gti, temp) in enumerate(zip(ts,*columns)):
        if type(t) is not int or t%step or (previous is not None and t!=previous+step):
            raise ForecastError('WEATHER_DATA_INVALID')
        previous=t
        # Radiation is a preceding-interval mean; instantaneous temperature
        # and cloud cover use the same end label for this source interval.
        diagnostics = {key: extra[name][i] if finite(extra[name][i]) else None
                       for name, key in EXTRA_FIELDS.items()}
        result[t-step]=(gti,temp,diagnostics)
    return result


def solar_position(timestamp, latitude, longitude):
    """Approximate geometric sun position, NOAA fractional-year equations.
    UTC, longitude east-positive, azimuth clockwise from true north.
    No refraction, terrain or shading; negative elevation is retained.
    """
    dt = datetime.fromtimestamp(timestamp, UTC)
    hour = dt.hour + dt.minute/60 + (dt.second + dt.microsecond/1e6)/3600
    gamma = 2*math.pi/(366 if calendar.isleap(dt.year) else 365) * (
        dt.timetuple().tm_yday - 1 + (hour-12)/24)
    eqtime = 229.18*(0.000075 + 0.001868*math.cos(gamma) - 0.032077*math.sin(gamma)
                     - 0.014615*math.cos(2*gamma) - 0.040849*math.sin(2*gamma))
    decl = (0.006918 - 0.399912*math.cos(gamma) + 0.070257*math.sin(gamma)
            - 0.006758*math.cos(2*gamma) + 0.000907*math.sin(2*gamma)
            - 0.002697*math.cos(3*gamma) + 0.00148*math.sin(3*gamma))
    ha = math.radians(((hour*60 + eqtime + 4*longitude) % 1440)/4 - 180)
    lat = math.radians(latitude)
    east = -math.cos(decl)*math.sin(ha)
    north = math.cos(lat)*math.sin(decl) - math.sin(lat)*math.cos(decl)*math.cos(ha)
    up = math.sin(lat)*math.sin(decl) + math.cos(lat)*math.cos(decl)*math.cos(ha)
    azimuth = None if math.hypot(east,north) < 1e-12 else round(math.degrees(math.atan2(east,north)) % 360, 3) % 360
    return dict(sun_azimuth_deg=azimuth,
                sun_elevation_deg=round(math.degrees(math.asin(max(-1,min(1,up)))),3))


def power_details(c, weather):
    """Same DC model as power(); retain diagnostics from the actual calculation."""
    total = 0.0
    groups = defaultdict(float)
    orientations = {}
    group_orientation = defaultdict(lambda: defaultdict(float))
    for p in c['panels']:
        o = p['orientation']
        gti, temp = weather[o][:2]
        if not finite(gti):
            raise ForecastError('WEATHER_DATA_MISSING')
        gti = max(0,gti)
        correction = 1.0
        cell = temp + (p['noct']-20)*gti/800 if finite(temp) else None
        if c['temperature'] and gti:
            if cell is None:
                raise ForecastError('WEATHER_DATA_MISSING')
            correction = max(0,1+p['gamma']*(cell-25))
        watts = p['wp']*gti/1000*correction*p['loss']*(1+p['gain'])
        a = orientations.setdefault(o, dict(wp=0, gti_w_m2=gti, cell_sum=0,
                                             cell_valid=True, factor_sum=0,
                                             power_before_mppt_w=0, power_after_mppt_w=0))
        a['wp'] += p['wp']
        a['cell_valid'] &= cell is not None
        if cell is not None:
            a['cell_sum'] += p['wp']*cell
        a['factor_sum'] += p['wp']*correction
        a['power_before_mppt_w'] += watts
        if p['mppt'] is None:
            total += watts
            a['power_after_mppt_w'] += watts
        else:
            groups[p['mppt']] += watts
            group_orientation[p['mppt']][o] += watts
    for k, v in groups.items():
        ratio = min(1,c['limits'][k]/v) if v else 1
        for o, watts in group_orientation[k].items():
            orientations[o]['power_after_mppt_w'] += watts*ratio
    # Keep the original addition order and MPPT clipping formula.
    power_w = total + sum(min(v,c['limits'][k]) for k,v in groups.items())
    before = total + sum(groups.values())
    first = weather[min(orientations)]
    diagnostics = {key: (first[2].get(key) if len(first)>2 else None)
                   for key in EXTRA_FIELDS.values()}
    diagnostics.update(temperature_2m_c=first[1] if finite(first[1]) else None,
                       power_before_mppt_w=before,
                       mppt_clipping_w=before-power_w)
    # Index is one-based, sorted by (tilt, azimuth); no local profile or IDs.
    for index, o in enumerate(sorted(orientations),1):
        a = orientations[o]
        diagnostics.update({
            (index,'gti_w_m2'): a['gti_w_m2'],
            (index,'cell_temperature_c'): a['cell_sum']/a['wp'] if a['cell_valid'] else None,
            (index,'temperature_factor'): a['factor_sum']/a['wp'],
            (index,'power_before_mppt_w'): a['power_before_mppt_w'],
            (index,'power_after_mppt_w'): a['power_after_mppt_w'],
        })
    return power_w, diagnostics


def power(c, weather):
    return power_details(c, weather)[0]


def iso(t):
    return datetime.fromtimestamp(t,UTC).isoformat()


def day_start(day,zone):
    return int(datetime.combine(day,datetime.min.time(),zone).timestamp())


def interval_details(c, series, start, end, output_step, fine_end, cache):
    """Integrate DC power and time-weight diagnostics over source overlaps."""
    t = start
    energy = 0.0
    sums = defaultdict(float)
    missing = set()
    while t < end:
        fine = output_step < 3600 and t < fine_end
        step = 900 if fine else 3600
        source_start = t // step * step
        stop = min(end, source_start + step, fine_end if fine else end)
        key = (step, source_start)
        if key not in cache:
            try:
                cache[key] = power_details(c, {orientation: data[step][source_start]
                                      for orientation, data in series.items()})
            except KeyError:
                raise ForecastError('WEATHER_DATA_INCOMPLETE') from None
        watts, values = cache[key]
        seconds = stop-t
        energy += watts * seconds / 3600
        for name, value in values.items():
            if value is None:
                missing.add(name)
            else:
                sums[name] += value*seconds
        t = stop
    diagnostics = {}
    orientations = {}
    for key in sums.keys() | missing:
        value = None if key in missing else round(sums[key]/(end-start), 4 if isinstance(key,tuple) and key[1]=='temperature_factor' else 3)
        if isinstance(key,tuple):
            index, name = key
            orientations.setdefault(index,dict(orientation_index=index))[name] = value
        else:
            diagnostics[key] = value
    diagnostics['orientations'] = [orientations[k] for k in sorted(orientations)]
    return energy, diagnostics


def interval_energy(c, series, start, end, output_step, fine_end, cache):
    return interval_details(c, series, start, end, output_step, fine_end, cache)[0]


def forecast(c, series, now, forecast_id):
    """One resolution per local date; exclude already started output slots."""
    today = datetime.fromtimestamp(now,c['zone']).date()
    fine_end = math.floor(now / 900) * 900 + FINE_HOURS * 3600
    by_day = defaultdict(list)
    cache = {}
    for offset, step in enumerate(c['intervals']):
        day = today + timedelta(days=offset)
        start = day_start(day,c['zone'])
        end = day_start(day+timedelta(days=1),c['zone'])
        # Real elapsed seconds from local midnight, including DST days.
        t = start + max(0, math.ceil((now-start)/step)) * step
        while t < end:
            stop = min(t+step,end)
            duration = stop-t
            energy, diagnostics = interval_details(c,series,t,stop,step,fine_end,cache)
            diagnostics.update(solar_position((t+stop)/2,c['latitude'],c['longitude']))
            by_day[day].append(dict(start_utc=iso(t),end_utc=iso(stop),
                 duration_seconds=duration,power_w=round(energy*3600/duration,2),
                 energy_wh=round(energy,3), **diagnostics))
            t=stop
    if not by_day:
        raise ForecastError('FORECAST_WINDOW_EMPTY')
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
