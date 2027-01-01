import unittest

import numpy as np
import pandas as pd
from matplotlib.figure import Figure

import meteva.base as meb


class WindInterpolationTest(unittest.TestCase):
    def test_default_and_disabled_longitude_reset(self):
        grid = meb.grid([0, 270, 90], [0, 1, 1])
        field = meb.grid_data(grid)
        field.values[...] = [0, 1, 0, -1]
        stations = meb.sta_data(pd.DataFrame({
            "id": [1, 2], "lon": [-45, 45], "lat": [0.5, 0.5],
        }))

        wrapped = meb.interp_gs_linear(field, stations)
        np.testing.assert_array_equal(wrapped.id, [1, 2])
        np.testing.assert_allclose(wrapped.data0, [-0.5, 0.5])

        native = meb.interp_gs_linear(field, stations, reset_lon_range=False)
        np.testing.assert_array_equal(native.id, [2])
        np.testing.assert_allclose(native.data0, [0.5])

    def test_meteor_tracks_follow_a_linear_wind_field(self):
        grid = meb.grid([100, 120, 1], [20, 40, 1], member_list=["u", "v"])
        wind = meb.grid_data(grid)
        wind.values[0] = 110 - wind.lon.values
        wind.values[1] = (30 - wind.lat.values)[:, None]
        tracks = meb.add_meteor(Figure().subplots(), wind, skip=10)
        segments = np.asarray(tracks.get_segments()).reshape(20, 9, 2, 2)
        starts = np.column_stack([a.ravel() for a in np.meshgrid([100, 110, 120], [20, 30, 40])])
        center = np.array([110, 30])
        np.testing.assert_allclose(segments[-1, :, 1], center + (starts - center) * 0.99**20)
