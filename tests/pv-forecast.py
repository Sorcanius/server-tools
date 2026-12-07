#!/usr/bin/python3
"""Synthetic offline tests; no actual site coordinates, network or MQTT."""
import sys
sys.dont_write_bytecode = True
import importlib.util
from datetime import datetime, timezone
from pathlib import Path
import unittest
from zoneinfo import ZoneInfo

path=Path(__file__).resolve().parents[1]/'jobs/pv-forecast/forecast.py'
spec=importlib.util.spec_from_file_location('pvforecast',path)
pv=importlib.util.module_from_spec(spec)
spec.loader.exec_module(pv)


class ForecastTest(unittest.TestCase):
    def config(self):
        return dict(latitude=0,longitude=0,zone=ZoneInfo('UTC'),intervals=[900,3600],temperature=False,
                    panels=[dict(wp=1000,orientation=(0,180),loss=1,gain=0,
                                 gamma=-0.004,noct=45,mppt=None)],limits={})

    def test_interval_label(self):
        r=pv.read_series(dict(time=[900,1800],global_tilted_irradiance=[100,200],
                              temperature_2m=[20,21]),900)
        self.assertEqual(r[0][:2],(100,20))
        self.assertEqual(r[900][:2],(200,21))
        self.assertTrue(all(v is None for v in r[0][2].values()))

    def test_energy_and_clip(self):
        c=self.config()
        weather={(0,180):(500,20)}
        self.assertEqual(pv.power(c,weather),500)
        c['panels'][0]['mppt']='synthetic'
        c['limits']={'synthetic':300}
        self.assertEqual(pv.power(c,weather),300)

    def test_missing_radiation(self):
        with self.assertRaises(pv.ForecastError):
            pv.power(self.config(),{(0,180):(None,20)})

    def test_daily_chunks(self):
        c=self.config()
        now=int(datetime(2026,1,1,12,1,tzinfo=timezone.utc).timestamp())
        start=now//3600*3600
        series={(0,180):{step:{t:(500,20) for t in range(start,start+3*86400,step)}
                           for step in (900,3600)}}
        a,b=pv.forecast(c,series,now,'synthetic')
        self.assertFalse(a['complete_day'])
        self.assertTrue(b['complete_day'])
        self.assertEqual(b['energy_wh'],12000)
        self.assertEqual(a['intervals'][0]['start_utc'],'2026-01-01T12:15:00+00:00')
        self.assertEqual(a['energy_wh'],5875)
        self.assertEqual(a['forecast_id'],b['forecast_id'])
        self.assertNotIn('panels',a)
        i=a['intervals'][0]
        self.assertIn('sun_azimuth_deg',i)
        self.assertIn('sun_elevation_deg',i)
        self.assertNotIn('latitude',i)
        self.assertEqual(i['orientations'][0]['power_after_mppt_w'],500)
        self.assertNotIn('azimuth_deg',i['orientations'][0])

    def test_interval_config(self):
        self.assertEqual(pv.forecast_intervals('[300,600,900,1800,3600,7200]'),
                         [300,600,900,1800,3600,7200])
        for bad in ('[]','[true]','[300.0]','[0]','[301]','[86401]',
                    '[1]', '{"day":3600}', '['+','.join(['3600']*15)+']'):
            with self.subTest(bad=bad), self.assertRaises(pv.shared.ConfigError):
                pv.forecast_intervals(bad)
        defaults=pv.shared.parse(pv.DEFAULTS.read_text(),pv.DEFAULTS)
        self.assertEqual(pv.forecast_intervals(defaults['forecast_intervals']),[3600]*10)

    def test_weather_request(self):
        c=self.config()
        c.update(latitude=0,longitude=0,intervals=[3600]*10)
        args=pv.weather_args(c,(0,180))
        self.assertEqual(args['forecast_days'],12)
        self.assertNotIn('minutely_15',args)
        c['intervals'][1]=600
        self.assertIn('minutely_15',pv.weather_args(c,(0,180)))

    def test_variable_intervals_and_energy(self):
        c=self.config()
        c['intervals']=[300,600,900,1800,3600,7200]
        now=int(datetime(2026,1,1,tzinfo=timezone.utc).timestamp())
        series={(0,180):{step:{t:(500,20) for t in range(now,now+7*86400,step)}
                           for step in (900,3600)}}
        records=pv.forecast(c,series,now,'synthetic')
        self.assertEqual(len(records),6)
        for day,step in zip(records,c['intervals']):
            self.assertTrue(day['complete_day'])
            self.assertEqual(len(day['intervals']),86400//step)
            self.assertEqual({i['duration_seconds'] for i in day['intervals']},{step})
            self.assertAlmostEqual(day['energy_wh'],12000,delta=0.15)

    def test_overlap_weighting(self):
        c=self.config()
        data={(0,180):{900:{0:(100,20),900:(200,20)}}}
        self.assertAlmostEqual(pv.interval_energy(c,data,600,1200,600,3600,{}),25)

    def test_today_hourly_and_dst(self):
        c=self.config()
        c.update(zone=ZoneInfo('Europe/Berlin'),intervals=[3600]*10)
        now=int(datetime(2026,3,28,12,30,tzinfo=timezone.utc).timestamp())
        start=now//3600*3600
        series={(0,180):{3600:{t:(500,20) for t in range(start,start+12*86400,3600)}}}
        records=pv.forecast(c,series,now,'synthetic')
        self.assertEqual(len(records),10)
        self.assertEqual(records[0]['intervals'][0]['start_utc'],'2026-03-28T13:00:00+00:00')
        self.assertFalse(records[0]['complete_day'])
        self.assertEqual(len(records[1]['intervals']),23)
        self.assertTrue(records[1]['complete_day'])
        self.assertEqual(records[1]['energy_wh'],11500)
        self.assertEqual(len(records[2]['intervals']),24)

    def test_no_remaining_slot_today(self):
        c=self.config()
        c['intervals']=[3600,3600]
        now=int(datetime(2026,1,1,23,30,tzinfo=timezone.utc).timestamp())
        start=now//3600*3600
        series={(0,180):{3600:{t:(500,20) for t in range(start,start+2*86400,3600)}}}
        records=pv.forecast(c,series,now,'synthetic')
        self.assertEqual([r['forecast_date'] for r in records],['2026-01-02'])

    def test_solar_position(self):
        # Synthetic locations, summer/winter geometric noon and midnight.
        for month, expected in ((6, 63.45), (12, 16.55)):
            ts=datetime(2026,month,21,12,tzinfo=timezone.utc).timestamp()
            pos=pv.solar_position(ts,50,0)
            self.assertAlmostEqual(pos['sun_elevation_deg'],expected,delta=0.6)
            self.assertAlmostEqual(pos['sun_azimuth_deg'],180,delta=2)
            self.assertLess(pv.solar_position(ts-43200,50,0)['sun_elevation_deg'],0)
        ts=datetime(2026,3,20,6,tzinfo=timezone.utc).timestamp()
        self.assertAlmostEqual(pv.solar_position(ts,0,0)['sun_azimuth_deg'],90,delta=2)
        self.assertAlmostEqual(pv.solar_position(ts+43200,0,0)['sun_azimuth_deg'],270,delta=2)
        self.assertGreater(pv.solar_position(ts,0,30)['sun_elevation_deg'],
                           pv.solar_position(ts,0,0)['sun_elevation_deg'])

    def test_diagnostics_and_clipping(self):
        c=self.config()
        c['temperature']=True
        p=c['panels'][0]
        p['mppt']='synthetic'
        c['limits']={'synthetic':300}
        c['panels'].append(dict(p,orientation=(30,180)))
        weather={(0,180):(500,20,{'cloud_cover_percent':40}), (30,180):(250,20)}
        power,d=pv.power_details(c,weather)
        self.assertEqual(power,300)
        self.assertAlmostEqual(d['power_before_mppt_w'],725.9375)
        self.assertAlmostEqual(d['mppt_clipping_w'],425.9375)
        self.assertEqual(d['cloud_cover_percent'],40)
        self.assertAlmostEqual(d[(1,'cell_temperature_c')],35.625)
        self.assertAlmostEqual(d[(1,'temperature_factor')],0.9575)
        self.assertAlmostEqual(d[(1,'power_after_mppt_w')]+d[(2,'power_after_mppt_w')],300)

    def test_diagnostic_overlap_and_missing(self):
        c=self.config()
        data={(0,180):{900:{0:(100,20,{'cloud_cover_percent':20}),
                          900:(200,30,{'cloud_cover_percent':80})}}}
        energy,d=pv.interval_details(c,data,600,1200,600,3600,{})
        self.assertAlmostEqual(energy,25)
        self.assertEqual(d['temperature_2m_c'],25)
        self.assertEqual(d['cloud_cover_percent'],50)
        self.assertIsNone(d['direct_radiation_w_m2'])
        self.assertEqual(d['orientations'][0]['gti_w_m2'],150)
        self.assertEqual(d['orientations'][0]['power_after_mppt_w'],150)
        data[(0,180)][900][900]=(200,30,{})
        self.assertIsNone(pv.interval_details(c,data,600,1200,600,3600,{})[1]['cloud_cover_percent'])

    def test_provider_diagnostics(self):
        r=pv.read_series(dict(time=[900],global_tilted_irradiance=[100],
                              temperature_2m=[20],shortwave_radiation=[90],
                              cloud_cover=[float('nan')]),900)
        self.assertEqual(r[0][2]['shortwave_radiation_w_m2'],90)
        self.assertIsNone(r[0][2]['cloud_cover_percent'])
        args=pv.weather_args(dict(self.config(),intervals=[900]),(0,180))
        for name in pv.EXTRA_FIELDS:
            self.assertIn(name,args['hourly'].split(','))
            self.assertIn(name,args['minutely_15'].split(','))

    def test_missing_site(self):
        with self.assertRaises(pv.shared.ConfigError):
            pv.settings(pv.shared.parse(pv.DEFAULTS.read_text(),pv.DEFAULTS))


if __name__=='__main__':
    unittest.main()
