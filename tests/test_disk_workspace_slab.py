"""Real VTK data and camera projection, no OpenGL context required."""
import unittest
from statistics import median
from time import perf_counter

import numpy as np
from vtk.util.numpy_support import vtk_to_numpy

from rainymine.core import Collar, Project
from rainymine.scene import Scene
from tests.test_disk_workspace_overlay import NoRenderWindow


ORIGIN = np.array([500000., 5300000., 1000.])


def payload(points):
    n = len(points)
    return dict(kind='blocks', xyz=ORIGIN + points, sizes=np.tile([4., 6., 2.], (n, 1)),
                grade=np.arange(n, dtype=float), source_index=np.arange(n, dtype=np.int64)*11+7,
                source_points=n*11+7, crs='EPSG:32648', grade_unit='%')


def make_scene(data):
    scene = Scene(NoRenderWindow())
    scene.load(Project(crs_code='EPSG:32648', collars=[Collar('A', *ORIGIN, 15)]))
    scene.show_disk_overlay(data, 'sample', 'hidden')
    scene.view('top')
    return scene


class DiskSlabTests(unittest.TestCase):
    def setUp(self):
        self.data = payload([[-5, 0, 0], [0, 0, 0], [4, 10, 0], [5, 20, 0]])
        self.data['grade'][2] = np.nan
        self.scene = make_scene(self.data)
        self.layer = self.scene.disk_overlay

    def hit(self, x, y):
        renderer = self.scene.renderer
        renderer.SetWorldPoint(x, y, 0, 1)
        renderer.WorldToDisplay()
        return self.layer.pick_display(renderer, *renderer.GetDisplayPoint()[:2])

    def test_partial_boxes_use_visible_geometry_but_original_measurements(self):
        # Slab [1,3]. Two fragments [1,2] and [2,3], both source centres outside.
        self.scene.set_section((90, 2, 2))
        layer = self.layer
        poly = layer.mapper.GetInput()
        self.assertEqual(poly.GetNumberOfPoints(), 2)
        np.testing.assert_array_equal(vtk_to_numpy(poly.GetPointData().GetArray('source_index')), [18, 29])
        np.testing.assert_allclose(vtk_to_numpy(poly.GetPoints().GetData())[:, 0]
                                   + layer.actor.GetPosition()[0], [1.5, 2.5])
        np.testing.assert_array_equal(vtk_to_numpy(poly.GetPointData().GetArray('size'))[:, 0], [1, 1])
        layer.set_interaction_mode('measure')
        self.assertIsNone(self.hit(0, 0))
        self.assertIsNone(self.hit(3.5, 20))  # touching face has zero volume
        first = self.hit(1.5, 0)
        self.assertEqual(first['source_index'], 18)
        self.assertEqual(first['centre'], ORIGIN.tolist())
        self.assertEqual(first['size'], [4, 6, 2])
        np.testing.assert_allclose(layer.selection_actor.GetBounds()[:2], [1, 2])
        second = self.hit(2.5, 10)
        self.assertIsNone(second['grade'])
        self.assertEqual(second['measurement']['to_id'], 29)
        self.assertAlmostEqual(second['measurement']['distance'], np.sqrt(116))
        self.scene.set_section(None)
        self.assertIs(layer.active_payload, self.data)
        self.assertIs(layer.mapper.GetInput(), layer.poly)
        self.assertFalse(layer.ruler_actor.GetVisibility())
        np.testing.assert_array_equal(self.data['sizes'][:, 0], [4]*4)
        np.testing.assert_array_equal(self.data['xyz'][:, 0]-ORIGIN[0], [-5, 0, 4, 5])

    def test_signed_offsets_empty_and_unsupported_reset_pending_pick(self):
        layer = self.layer
        self.scene.set_section((270, -2, 2))
        layer.set_interaction_mode('measure')
        self.assertTrue(self.hit(1.5, 0)['awaiting_second'])
        for azimuth, offset in [(0, 10), (180, -10)]:
            self.scene.set_section((azimuth, offset, 1))
            self.assertIsNone(layer.measure_anchor)
            self.assertIsNone(layer.interaction_mode)
            np.testing.assert_allclose(layer.bounds()[2:4], [9.5, 10.5])
            self.assertEqual(layer.active_payload['source_index'].tolist(), [29])
        for section in [(0, 100, 2), (89.99, 0, 2)]:
            self.scene.set_section(section)
            self.assertFalse(layer.actor.GetVisibility())
            self.assertIsNone(layer.bounds())
        self.scene.show_disk_overlay(dict(self.data, grid_angles=[30,0,0]), 'rotated', 'hidden')
        self.scene.set_section((90, 0, 2))
        self.assertFalse(self.scene.disk_overlay.actor.GetVisibility())

    def test_motion_sample_is_taken_from_slab_and_resets(self):
        scene = make_scene(grid())
        layer = scene.disk_overlay
        scene.set_section((90, 0, 400))
        poly = layer.mapper.GetInput()
        self.assertEqual(poly.GetNumberOfPoints(), 50000)
        self.assertTrue(layer.set_motion(True))
        moving = layer.mapper.GetInput()
        self.assertEqual(moving.GetNumberOfPoints(), 25000)
        ids = vtk_to_numpy(moving.GetPointData().GetArray('source_index'))
        np.testing.assert_array_equal(ids, layer.active_payload['source_index'])
        self.assertTrue(set(ids).issubset(set(layer.slab[0]['source_index'])))
        scene.sync_disk_overlay()
        self.assertIs(layer.mapper.GetInput(), moving)
        layer.set_motion(False)
        self.assertIs(layer.mapper.GetInput(), poly)
        scene.set_cutaway(True)
        self.assertFalse(layer.actor.GetVisibility())
        scene.set_cutaway(False)
        self.assertTrue(layer.actor.GetVisibility())
        scene.set_section(None)
        self.assertEqual(layer.mapper.GetInput().GetNumberOfPoints(), 100000)


def grid():
    rows = np.arange(100000)
    return payload(np.column_stack(((rows % 200)*4-398, (rows//200)*6, rows*0)))


if __name__ == '__main__':
    scene = make_scene(grid())
    times = []
    for i in range(22):
        start = perf_counter()
        scene.set_section((90, i*4, 400))
        times.append((perf_counter()-start)*1000)
        assert scene.disk_overlay.mapper.GetInput().GetNumberOfPoints() == 50000
    print('100k sample / 50k slab, median ms (21 updates, no rendering)', median(times[1:]))
