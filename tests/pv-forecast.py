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
        return dict(zone=ZoneInfo('UTC'),days=2,short=1,temperature=False,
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

    def test_missing_site(self):
        with self.assertRaises(pv.shared.ConfigError):
            pv.settings(pv.shared.parse(pv.DEFAULTS.read_text(),pv.DEFAULTS))


if __name__=='__main__':
    unittest.main()
