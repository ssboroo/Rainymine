"""DXF geometry must be imported into project metres, never guessed."""
from pathlib import Path
import tempfile
import unittest

import ezdxf
from ezdxf import units

from rainymine.geometry import read_dxf, write_dxf, validate_polygon


class DxfUnitsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def save(self, doc, name='drawing.dxf'):
        path = self.root / name
        doc.saveas(path)
        return path

    def test_millimetre_line_polyline_and_face_convert_all_coordinates(self):
        doc = ezdxf.new('R2010', units=units.MM)
        layout = doc.modelspace()
        layout.add_line((1000, 2000, 3000), (4000, 6000, 3000))
        layout.add_lwpolyline([(1000, 2000), (4000, 2000)],
                              dxfattribs={'elevation': 3000})
        layout.add_polyline3d([(1000, 2000, 3000), (4000, 6000, 8000)])
        layout.add_3dface([(1000, 2000, 3000), (4000, 2000, 3000),
                           (1000, 6000, 3000)])
        path = self.save(doc)
        before = path.read_bytes()
        result, skipped = read_dxf(path)
        self.assertEqual(skipped, {})
        self.assertEqual([s['points'] for s in result['strings']], [
            [[1, 2, 3], [4, 6, 3]],
            [[1, 2, 3], [4, 2, 3]],
            [[1, 2, 3], [4, 6, 8]],
        ])
        self.assertEqual(result['meshes'][0]['vertices'],
                         [[1, 2, 3], [4, 2, 3], [1, 6, 3]])
        self.assertEqual(result['meshes'][0]['faces'], [[0, 1, 2]])
        self.assertEqual(path.read_bytes(), before)

    def test_centimetre_foot_and_metre(self):
        for code, length in [(units.CM, .01), (units.FT, .3048), (units.M, 1)]:
            with self.subTest(unit=code):
                doc = ezdxf.new('R2010', units=code)
                doc.modelspace().add_line((1, 2, 3), (4, 5, 6))
                data, _ = read_dxf(self.save(doc))
                for actual, nominal in zip(data['strings'][0]['points'][1], (4, 5, 6)):
                    self.assertAlmostEqual(actual, nominal * length, places=8)

    def test_legacy_2d_polyline_world_coordinates_and_elevation(self):
        doc = ezdxf.new('R2010', units=units.MM)
        doc.modelspace().add_polyline2d(
            [(1000, 2000), (3000, 4000)],
            dxfattribs={'elevation': (0, 0, 5000), 'extrusion': (0, 1, 0)})
        result, _ = read_dxf(self.save(doc))
        self.assertEqual(result['strings'][0]['points'], [[-1, 5, 2], [-3, 5, 4]])

    def test_missing_and_unitless_header_require_explicit_selection(self):
        for kind in ('unitless', 'missing', 'r12'):
            with self.subTest(kind=kind):
                doc = ezdxf.new('R12' if kind == 'r12' else 'R2010')
                if kind == 'unitless':
                    doc.header['$INSUNITS'] = 0
                elif kind == 'missing':
                    del doc.header['$INSUNITS']
                doc.modelspace().add_line((1000, 2000, 3000), (4000, 6000, 8000))
                path = self.save(doc, kind + '.dxf')
                with self.assertRaises(ValueError):
                    read_dxf(path)
                result, _ = read_dxf(path, unitless_unit=units.MM)
                self.assertEqual(result['strings'][0]['points'], [[1, 2, 3], [4, 6, 8]])

    def test_declared_units_cannot_be_silently_overridden(self):
        doc = ezdxf.new('R2010', units=units.MM)
        doc.modelspace().add_line((1000, 0, 0), (2000, 0, 0))
        result, _ = read_dxf(self.save(doc), unitless_unit=units.M)
        self.assertEqual(result['strings'][0]['points'], [[1, 0, 0], [2, 0, 0]])

    def test_unsupported_units_and_invalid_fallback_rejected(self):
        # ezdxf 1.4.2 cannot convert the US survey foot code (21).
        doc = ezdxf.new('R2010', units=21)
        doc.modelspace().add_line((1, 2, 3), (4, 5, 6))
        with self.assertRaises(ValueError):
            read_dxf(self.save(doc))
        with self.assertRaises(ValueError):
            read_dxf(self.save(doc), unitless_unit=units.M)
        doc.header['$INSUNITS'] = 0
        path = self.save(doc)
        for fallback in (0, -1, True, 999):
            with self.subTest(fallback=fallback), self.assertRaises(ValueError):
                read_dxf(path, unitless_unit=fallback)

    def test_arc_polyline_is_not_silently_replaced_by_straight_chord(self):
        for kind in ('legacy', 'lightweight', 'curve_fit'):
            with self.subTest(kind=kind):
                doc = ezdxf.new('R2010', units=units.M)
                layout = doc.modelspace()
                if kind == 'legacy':
                    poly = layout.add_polyline2d([(0, 0), (2, 0)])
                    poly.vertices[0].dxf.bulge = 1
                elif kind == 'curve_fit':
                    poly = layout.add_polyline2d([(0, 0), (2, 0)])
                    poly.dxf.flags |= 2
                else:
                    layout.add_lwpolyline([(0, 0, 1), (2, 0, 0)], format='xyb')
                with self.assertRaises(ValueError):
                    read_dxf(self.save(doc))

    def test_closed_area_and_5000_line_exchange(self):
        doc = ezdxf.new('R2010', units=units.MM)
        layout = doc.modelspace()
        layout.add_lwpolyline([(0, 0), (3000, 0), (3000, 2000), (0, 2000)],
                              close=True)
        for i in range(5000):
            layout.add_line((i*1000, 0, 1000), (i*1000, 3000, 1000))
        data, unsupported = read_dxf(self.save(doc))
        self.assertFalse(unsupported)
        self.assertEqual(len(data['strings']), 5001)
        self.assertEqual(validate_polygon(data['strings'][0]['points']), 6.0)
        for i, line in enumerate(data['strings'][1:]):
            self.assertEqual(line['points'], [[i, 0, 1], [i, 3, 1]])

    def test_export_remains_metre_roundtrip(self):
        original = {'strings': [{'name': 'line', 'points': [[1, 2, 3], [4, 5, 6]],
                                 'closed': False}], 'meshes': []}
        path = self.root / 'roundtrip.dxf'
        write_dxf(path, original)
        self.assertEqual(ezdxf.readfile(path).header['$INSUNITS'], units.M)
        result, _ = read_dxf(path)
        self.assertEqual(result['strings'][0]['points'], original['strings'][0]['points'])
        self.assertEqual(result['meshes'], [])


if __name__ == '__main__':
    unittest.main()
