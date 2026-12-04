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
        return dict(zone=ZoneInfo('UTC'),intervals=[900,3600],temperature=False,
                    panels=[dict(wp=1000,orientation=(0,180),loss=1,gain=0,
                                 gamma=-0.004,noct=45,mppt=None)],limits={})

    def test_interval_label(self):
        r=pv.read_series(dict(time=[900,1800],global_tilted_irradiance=[100,200],
                              temperature_2m=[20,21]),900)
        self.assertEqual(r[0],(100,20))
        self.assertEqual(r[900],(200,21))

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

    def test_missing_site(self):
        with self.assertRaises(pv.shared.ConfigError):
            pv.settings(pv.shared.parse(pv.DEFAULTS.read_text(),pv.DEFAULTS))


if __name__=='__main__':
    unittest.main()
