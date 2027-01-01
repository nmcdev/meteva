"""Station catalog dispatch for supported MICAPS file types."""
from pathlib import Path
import tempfile
import unittest

import numpy as np
import pandas as pd

import meteva.base as meb


# Valid surface, upper-air, and city forecast records. The first four fields
# of each are station ID, longitude, latitude, and elevation (meters).
CASES = {
    '1': ('2024 6 9 8 2', '1 7 270 3 1012 2 1 2 0.5 30 4 2500 10.7 30 60 16.8 27 17 1 2 0 0', 0, 0),
    '2': ('95 11 24 20 250 2', '1 1031 -56 8 220 33', 250, 0),
    '8': ('2024 1 2 20 24 2', '1 45 3 -5 5 2 90 4', 0, 24),
}
STATIONS = ('03496 100.25 30.5 14', '61052 101.5 31.75 227')


def write_fixture(root, kind, encoding, short_forecast=False):
    header, fields, _, _ = CASES[kind]
    if short_forecast:
        fields = "1 45 3 -5 5"  # single forecast period, as in the documented Diamond8 variant
    text = f'diamond {kind} 站点例子\n{header}\n'
    text += '\n'.join(station + ' ' + fields for station in STATIONS) + '\n'
    path = root / ('example-' + kind + '.dat')
    path.write_bytes(text.replace('\n', '\r\n').encode(encoding))
    return str(path)


class ReadStationTest(unittest.TestCase):
    def assert_station(self, sta, keep_alt):
        self.assertIsNotNone(sta)
        name = 'alt' if keep_alt else 'data0'
        self.assertEqual(list(sta.columns), ['level','time','dtime','id','lon','lat',name])
        np.testing.assert_array_equal(sta['id'], [3496,61052])
        np.testing.assert_array_equal(sta['lon'], [100.25,101.5])
        np.testing.assert_array_equal(sta['lat'], [30.5,31.75])
        np.testing.assert_array_equal(sta[name], [14,227] if keep_alt else [0,0])
        self.assertTrue((sta['time'] == pd.Timestamp('2099-01-01 08:00')).all())
        np.testing.assert_array_equal(sta['level'], [0,0])
        np.testing.assert_array_equal(sta['dtime'], [0,0])
        self.assertEqual(sta.attrs['dtime_units'], 'hour')

    def test_read_station_surface_upper_air_city_forecast(self):
        with tempfile.TemporaryDirectory() as temp:
            for kind, (_, _, level, lead) in CASES.items():
                for encoding in ('utf-8', 'gb18030'):
                    path = write_fixture(Path(temp), kind, encoding)
                    direct = meb.read_stadata_from_micaps1_2_8(path, column=3)
                    self.assertIsNotNone(direct)
                    np.testing.assert_array_equal(direct['level'], [level,level])
                    np.testing.assert_array_equal(direct['dtime'], [lead,lead])
                    expected_time = {'1':'2024-06-09 08:00','2':'1995-11-24 20:00','8':'2024-01-02 20:00'}[kind]
                    self.assertTrue((direct['time'] == pd.Timestamp(expected_time)).all())
                    for keep_alt in (False, True):
                        with self.subTest(kind=kind, encoding=encoding, keep_alt=keep_alt):
                            self.assert_station(meb.read_station(path, keep_alt), keep_alt)

    def test_single_period_city_forecast(self):
        with tempfile.TemporaryDirectory() as temp:
            path = write_fixture(Path(temp), '8', 'gb18030', short_forecast=True)
            for keep_alt in (False, True):
                with self.subTest(keep_alt=keep_alt):
                    self.assert_station(meb.read_station(path, keep_alt), keep_alt)

    def test_other_supported_types(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'stations.dat'
            for kind, content in (
                ('3', 'diamond 3 fixtures\n2024 6 9 08 0 0 0 0 0\n1 2\n'
                      '03496 100.25 30.5 14 8.5\n61052 101.5 31.75 227 10.1\n'),
                ('16','diamond 16 fixtures\n03496 10015 3030 14\n61052 10130 3145 227\n'),
            ):
                path.write_text(content, encoding='utf8')
                for keep_alt in (False,True):
                    with self.subTest(kind=kind, keep_alt=keep_alt):
                        self.assert_station(meb.read_station(str(path), keep_alt), keep_alt)

    def test_unsupported_type_still_returns_none(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'grid.dat'
            path.write_text('diamond 4 grid\n2024 6 9 8\n',encoding='utf8')
            self.assertIsNone(meb.read_station(str(path)))
