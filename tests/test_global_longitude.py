import unittest

import numpy as np
import pandas as pd

import meteva.base as meb


class LongitudeConventionTest(unittest.TestCase):
    def test_periodic_grid_to_station(self):
        points = np.array([-180., -1., 181., 10., 315., 359.5])
        for start in (-180, 0):
            for step in (90, 30, 1, .5):
                with self.subTest(start=start, step=step):
                    grid = meb.grid([start, start + 360 - step, step], [0, 1, 1])
                    wind = meb.grid_data(grid)
                    lons = wind.lon.values
                    samples = np.cos(np.deg2rad(lons))
                    wind.values[...] = samples
                    stations = meb.sta_data(pd.DataFrame({
                        "id": np.arange(points.size), "lon": points, "lat": 0.5,
                    }))
                    stations.index = [3, 3, 1, 3, 0, 0]
                    before = stations.copy(deep=True)
                    field = wind.copy(deep=True)
                    found = meb.interp_gs_linear(wind, stations)
                    np.testing.assert_array_equal(found.lon, points)
                    np.testing.assert_array_equal(found.id, stations.id)
                    np.testing.assert_array_equal(found.index, stations.index)
                    np.testing.assert_allclose(
                        found.data0, np.interp(points, lons, samples, period=360),
                        rtol=0, atol=1e-7,
                    )
                    self.assertTrue(field.identical(wind))
                    pd.testing.assert_frame_equal(before, stations)

    def test_explicit_opt_out_and_latitude(self):
        grid = meb.grid([0, 330, 30], [0, 1, 1])
        field = meb.grid_data(grid)
        field.values[...] = 5
        stations = meb.sta_data(pd.DataFrame({
            "id": [0, 1, 2, 3], "lon": [-1., 181., 10., -1.],
            "lat": [.5, .5, .5, 2.],
        }))
        np.testing.assert_array_equal(meb.interp_gs_linear(field, stations).id, [0, 1, 2])
        np.testing.assert_array_equal(
            meb.interp_gs_linear(field, stations, reset_lon_range=False).id, [1, 2])

    def test_numeric_object_longitudes(self):
        grid = meb.grid([0, 330, 30], [0, 1, 1])
        field = meb.grid_data(grid)
        field.values[...] = 5
        stations = meb.sta_data(pd.DataFrame({
            "id": [0, 1], "lon": pd.Series([45., 17.], dtype=object), "lat": [.5, .5],
        }))
        result = meb.interp_gs_linear(field, stations)
        np.testing.assert_array_equal(result.lon, stations.lon)
        np.testing.assert_allclose(result.data0.astype(float), [5., 5.])

    def test_periodic_vertical_and_lead_time(self):
        points = [-180., -1., 181., 10.]
        for mode, levels, dtimes, dtime in [
            ("xyz", [800, 900], [0], 0),
            ("xydt", [850], [0, 6], 3),
        ]:
            with self.subTest(mode=mode):
                grid = meb.grid([0, 270, 90], [-2, 2, 1],
                                level_list=levels, dtime_list=dtimes)
                field = meb.grid_data(grid)
                samples = np.cos(np.deg2rad(field.lon.values))
                for i, level in enumerate(levels):
                    for j, dt in enumerate(dtimes):
                        field.values[0, i, 0, j] = (
                            samples + field.lat.values[:, None] * .25 + level / 100 + dt
                        )
                stations = meb.sta_data(pd.DataFrame({
                    "id": np.arange(len(points)), "lon": points, "lat": .5,
                    "level": 850, "dtime": dtime,
                }))
                result = meb.interp_gs_linear(field, stations, used_coords=mode)
                np.testing.assert_array_equal(result.lon, points)
                reference = np.interp(points, field.lon.values, samples, period=360)
                np.testing.assert_allclose(result.data0, reference + .125 + 8.5 + dtime,
                                           rtol=0, atol=1e-7)

    def test_netcdf_encoded_global_longitudes(self):
        from pathlib import Path
        import tempfile
        import xarray as xr

        points = np.array([-180., -1.0375, 181.0275, 10.0125, 359.9875, 721.125])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "wind.nc"
            for step, dtype in [(0.1, np.float32), (0.2, np.float32), (0.05, np.float32),
                                (0.25, np.float32), (0.1, np.float64), (0.01, np.float32)]:
                for start in (0., -180.):
                    with self.subTest(step=step, dtype=dtype, start=start):
                        lons = (start + np.arange(round(360 / step)) * step).astype(dtype)
                        # Vary consecutive values strongly: a wrongly rebuilt axis cannot pass
                        # merely because a cosine is locally smooth.
                        samples = np.cos(np.deg2rad(lons.astype(float))) + np.arange(lons.size) % 2
                        data = samples[None, :] + np.array([-1., 0., 1.])[:, None] / 8
                        xr.Dataset({"u": (("latitude", "longitude"), data)}, coords={
                            "latitude": np.array([-1., 0., 1.], dtype=dtype), "longitude": lons,
                        }).to_netcdf(path, engine="scipy")
                        field = meb.read_griddata_from_nc(str(path), value_name="u")
                        before = field.copy(deep=True)
                        stations = meb.sta_data(pd.DataFrame({
                            "id": np.arange(points.size), "lon": points, "lat": .375,
                        }))
                        result = meb.interp_gs_linear(field, stations)
                        np.testing.assert_array_equal(result.id, stations.id)
                        np.testing.assert_array_equal(result.lon, stations.lon)
                        reference = np.interp(points, lons.astype(float), samples, period=360) + .375 / 8
                        np.testing.assert_allclose(result.data0, reference, rtol=0, atol=1e-10)
                        self.assertTrue(before.identical(field))

    def test_global_axis_classification(self):
        from meteva.base.fun.interpolating import _periodic_longitudes

        for step in (.05, .1, .2, .25):
            for origin in (0., -180., .125, -179.875):
                size = round(360 / step)
                for dtype in (np.float32, np.float64):
                    for coordinates in (
                        (origin + np.arange(size) * step).astype(dtype),
                        dtype(origin) + np.arange(size, dtype=dtype) * dtype(step),
                    ):
                        with self.subTest(step=step, origin=origin, dtype=dtype):
                            self.assertIsNotNone(_periodic_longitudes(coordinates))
                            self.assertIsNone(_periodic_longitudes(coordinates[:-1]))
                            self.assertIsNone(_periodic_longitudes(np.delete(coordinates, size // 2)))
                            closed = np.append(coordinates, dtype(origin + 360))
                            self.assertIsNone(_periodic_longitudes(closed))
        self.assertIsNone(_periodic_longitudes(np.arange(100., 120., .1)))

    def test_missing_coordinates_and_valid_multiple_turns(self):
        grid = meb.grid([0, 357.5, 2.5], [-1, 1, 1], level_list=[850])
        field = meb.grid_data(grid)
        samples = np.cos(np.deg2rad(field.lon.values))
        field.values[...] = samples
        for dtype in ("float64", "object", "Float64"):
            with self.subTest(dtype=dtype):
                stations = meb.sta_data(pd.DataFrame({
                    "id": list(range(9)),
                    "lon": pd.Series([10., meb.IV, np.nan, np.inf, -np.inf, 370., -350., 730., 10.],
                                     dtype=dtype),
                    "lat": [0., 0., 0., 0., 0., 0., 0., 0., meb.IV],
                }))
                result = meb.interp_gs_linear(field, stations)
                np.testing.assert_array_equal(result.id, [0, 5, 6, 7])
                np.testing.assert_array_equal(result.lon, [10., 370., -350., 730.])
                np.testing.assert_allclose(result.data0.astype(float), np.cos(np.deg2rad(10.)),
                                           rtol=0, atol=1e-12)

    def test_global_float32_latitude_endpoints_and_weights(self):
        import tempfile
        from pathlib import Path
        import xarray as xr

        lats = (-89.9 + .1 * np.arange(1799)).astype(np.float32)
        lons = np.arange(0., 360., 30., dtype=np.float32)
        points = [float(lats[0]), -89.87, 13.111, 89.87, float(lats[-1])]
        samples = np.arange(lats.size) % 2
        data = np.broadcast_to(samples[:, None], (lats.size, lons.size)).astype(float)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "latitude.nc"
            xr.Dataset({"u": (("latitude", "longitude"), data)}, coords={
                "latitude": lats, "longitude": lons,
            }).to_netcdf(path, engine="scipy")
            g = meb.read_griddata_from_nc(str(path), value_name="u")
            stations = meb.sta_data(pd.DataFrame({
                "id": np.arange(len(points)), "lon": 10., "lat": points,
            }))
            result = meb.interp_gs_linear(g, stations)
            np.testing.assert_array_equal(result.id, stations.id)
            np.testing.assert_array_equal(result.lat, stations.lat)
            np.testing.assert_allclose(result.data0, np.interp(points, lats, samples), rtol=0, atol=1e-10)

    def test_promoted_grid_step_and_encoded_coordinates(self):
        from meteva.base.fun.interpolating import _periodic_longitudes

        points = np.array([-1.0375, 181.0275, 10.0125, 359.9875, 721.125])
        for step in (.05, .1, .2, .25, .01):
            for origin in (0., -180., .125, -179.875):
                for constructor in (float, np.float32, np.float64):
                    with self.subTest(step=step, origin=origin, constructor=constructor):
                        delta = constructor(step)
                        grid = meb.grid([origin, origin + 360 - float(delta), delta], [-1, 1, 1])
                        field = meb.grid_data(grid)
                        lons = field.lon.values
                        self.assertEqual(lons.size, round(360 / step))
                        self.assertIsNotNone(_periodic_longitudes(lons))
                        # A partial or closed axis may not be classified as a full half-open circle.
                        self.assertIsNone(_periodic_longitudes(lons[:-1]))
                        self.assertIsNone(_periodic_longitudes(np.delete(lons, lons.size // 2)))
                        self.assertIsNone(_periodic_longitudes(np.append(lons, lons[0] + 360)))
                        samples = np.cos(np.deg2rad(lons)) + np.arange(lons.size) % 2
                        field.values[...] = samples
                        before = field.copy(deep=True)
                        stations = meb.sta_data(pd.DataFrame({
                            "id": np.arange(len(points)), "lon": points, "lat": 0.,
                        }))
                        result = meb.interp_gs_linear(field, stations)
                        np.testing.assert_array_equal(result.id, stations.id)
                        np.testing.assert_array_equal(result.lon, stations.lon)
                        np.testing.assert_allclose(result.data0, np.interp(points, lons, samples, period=360),
                                                   rtol=0, atol=1e-10)
                        self.assertTrue(before.identical(field))

    def test_netcdf_promoted_low_precision_axis(self):
        from pathlib import Path
        import tempfile
        import xarray as xr
        from meteva.base.fun.interpolating import _periodic_longitudes

        points = np.array([-180., -1.0375, 181.0275, 10.0125, 359.9875])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "promoted.nc"
            for step, origin in [(s, o) for s in (.05, .1, .2) for o in (0., -179.875)]:
                n = round(360 / step)
                for lons in (
                    (origin + np.arange(n) * step).astype(np.float32).astype(float),
                    origin + np.arange(n) * float(np.float32(step)),
                ):
                    with self.subTest(step=step, origin=origin):
                        self.assertEqual(lons.dtype, np.float64)
                        self.assertIsNotNone(_periodic_longitudes(lons))
                        self.assertIsNone(_periodic_longitudes(lons[:-1]))
                        self.assertIsNone(_periodic_longitudes(np.delete(lons, n // 2)))
                        self.assertIsNone(_periodic_longitudes(np.append(lons, lons[0] + 360)))
                        samples = np.sin(np.deg2rad(lons)) + np.arange(n) % 2
                        xr.Dataset({"u": (("latitude", "longitude"), np.broadcast_to(samples, (3,n)))},
                                   coords={"latitude": [-1., 0., 1.], "longitude": lons}).to_netcdf(path, engine="scipy")
                        field = meb.read_griddata_from_nc(str(path), value_name="u")
                        stations = meb.sta_data(pd.DataFrame({
                            "id": np.arange(len(points)), "lon": points, "lat": 0.,
                        }))
                        result = meb.interp_gs_linear(field, stations)
                        np.testing.assert_array_equal(result.id, stations.id)
                        np.testing.assert_allclose(result.data0, np.interp(points, lons, samples, period=360),
                                                   rtol=0, atol=1e-10)
