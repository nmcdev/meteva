"""Physical units do not come from SWAN's numeric packing or the grid member name."""
import bz2
import struct
from pathlib import Path
import tempfile
import unittest

import numpy as np

import meteva.base as meb


def swan_grid(product, version=b'2.0'):
    header = bytearray(1024)
    struct.pack_into('<12s38s8s8s9hi7f', header, 0,
                     b'diamond 131', product, b'SWAN', version,
                     2025, 5, 9, 18, 30, 6, 2, 2, 1, 1,
                     110, 32, 110.5, 31.5, 1, 1, 1500)
    # Unsigned bytes; version 2 applies the header's offset and scale.
    struct.pack_into('<hhff', header, 852, 1, 0, -2, 0.25)
    return header + bytes((4, 8, 12, 16))


class SwanUnitsTest(unittest.TestCase):
    def test_product_is_not_packing(self):
        for product, expected in [(b'QPE', 'mm'), (b'MCR', 'dBZ'), (b'ET', 'km'),
                                  (b'VIL', 'kg m-2'), (b'ZDR', 'dB'), (b'zdr\x00ignored', 'dB'),
                                  (b' CR ', 'dBZ'), (b'REF', 'dBZ'), (b'TOP', 'km'), (b'MZDR', 'dB')]:
            for packing in (0, 1):
                with self.subTest(product=product, packing=packing):
                    grid = meb.decode_griddata_from_swan_d131_byteArray(swan_grid(product), scale_type=packing)
                    self.assertEqual(grid.attrs['units'], expected)
                    np.testing.assert_array_equal(grid.values.squeeze(), [[1, 2], [-1, 0]])

    def test_timestamped_product_names(self):
        # Product names observed in the NMC metradar public SWAN example files.
        for code, expected in [(b'MCR', 'dBZ'), (b'TDMOSAIC', 'dBZ'), (b'ZDR', 'dB'),
                               (b'KDP', 'degree km-1'), (b'CC', '1'), (b'HCA', None),
                               (b'QPE', 'mm'), (b'ET', 'km')]:
            for suffix in (b'', b'_20230316193000'):
                with self.subTest(code=code, suffix=suffix):
                    grid = meb.decode_griddata_from_swan_d131_byteArray(swan_grid(code+suffix),
                                                                      data_name='rain')
                    self.assertEqual(grid.attrs.get('units'), expected)
                    np.testing.assert_array_equal(grid.values.squeeze(), [[1, 2], [-1, 0]])

    def test_unknown_or_ambiguous_product_is_not_a_unit(self):
        for name in (b'', b'QPE_RATE', b'REF quality index', b'\xff\xfe',
                     b'MCR_QUALITY_20230316193000', b'QPE_20230316193000_RATE',
                     b'MCR_2023031619300', b'MCR_202303161930000', b'MCR_20230316193BAD',
                     b'UNKNOWN_20230316193000'):
            with self.subTest(name=name):
                grid = meb.decode_griddata_from_swan_d131_byteArray(swan_grid(name), data_name='CR')
                self.assertEqual(grid.attrs['short_name'], 'CR')
                self.assertNotIn('units', grid.attrs)

    def test_unidentified_legacy_rain_can_keep_its_units(self):
        # The same 0.1 packing is used for both rain depth and echo-top height.
        raw = swan_grid(b'', version=b'1.0')
        unknown = meb.decode_griddata_from_swan_d131_byteArray(raw)
        self.assertNotIn('units', unknown.attrs)
        for unit in ('mm', 'km'):
            with self.subTest(unit=unit):
                known = meb.decode_griddata_from_swan_d131_byteArray(raw, units=unit)
                self.assertEqual(known.attrs['units'], unit)
                np.testing.assert_array_equal(known.values, unknown.values)

    def test_units_can_be_supplied_separately_from_the_name(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'example.bin.bz2'
            path.write_bytes(bz2.compress(swan_grid(b'QPE', version=b'1.0')))
            grid = meb.read_griddata_from_swan_d131(str(path), data_name=None, units='mm h-1')
        self.assertNotIn('short_name', grid.attrs)
        self.assertEqual(grid.attrs['units'], 'mm h-1')
        np.testing.assert_allclose(grid.values.squeeze(), [[1.2, 1.6], [0.4, 0.8]])
