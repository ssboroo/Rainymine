"""Main workspace camera LOD on actual SQLite blocks, without an OpenGL context."""
import hashlib
from pathlib import Path
import tempfile
import unittest

import numpy as np
import vtk
from vtk.util.numpy_support import vtk_to_numpy

from rainymine.core import Project
from rainymine.disk_model import DiskModel
from rainymine.large_view import DISK_MOTION_LIMIT, DiskWorkspaceOverlay
from rainymine.scene import Scene


class NoRenderWindow:
    def __init__(self):
        self.window = vtk.vtkRenderWindow()
        self.window.SetSize(960, 640)
        self.renders = 0

    def AddRenderer(self, renderer):
        self.window.AddRenderer(renderer)

    def GetInteractor(self):
        return None

    def Render(self):
        self.renders += 1


class DiskWorkspaceLodTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.path = Path(temp.name) / 'lod.rmdb'
        DiskModel.create(cls.path, [500000., 5300000., 1000.],
                         [400, 400, 1], [3., 4., 12.], 'EPSG:32648', '%', 2.7)
        with DiskModel(cls.path) as db:
            db.db.execute('UPDATE blocks SET grade = id * 0.0001 WHERE id % 2 = 0')
            db.db.commit()
            cls.payload = db.preview(100000)
        # Deliberately reverse rows: the mapper's source IDs are not row indices.
        cls.payload = {**cls.payload, **{key: cls.payload[key][::-1].copy()
                       for key in ('xyz', 'sizes', 'grade', 'source_index')}}
        cls.digest = hashlib.sha256(cls.path.read_bytes()).hexdigest()

    def setUp(self):
        self.project = Project(crs_code='EPSG:32648')
        self.scene = Scene(NoRenderWindow())
        self.scene.load(self.project)
        self.scene.show_disk_overlay(self.payload, 'LOD test', 'hidden')
        self.layer = self.scene.disk_overlay
        self.scene.view('top')

    def display(self, xyz):
        renderer = self.scene.renderer
        renderer.SetWorldPoint(*(xyz - self.scene.origin), 1)
        renderer.WorldToDisplay()
        return renderer.GetDisplayPoint()[:2]

    def hit(self, xyz):
        return self.layer.pick_display(self.scene.renderer, *self.display(xyz))

    def test_camera_drag_switches_once_restores_and_preserves_extent(self):
        # Exercise actual VTK style drag callbacks, not just InvokeEvent.
        interactor = vtk.vtkGenericRenderWindowInteractor()
        interactor.SetRenderWindow(self.scene.window.window)
        interactor.EnableRenderOff()
        style = vtk.vtkInteractorStyleTrackballCamera()
        interactor.SetInteractorStyle(style)
        self.scene.bind_disk_camera_lod(style)
        bounds = self.layer.bounds()
        full_count = len(self.payload['xyz'])
        count = self.scene.window.renders
        interactor.SetEventPosition(480, 320)
        style.OnLeftButtonDown()
        self.assertFalse(self.layer.motion, 'button press alone must not thin for a click')
        interactor.SetEventPosition(490, 330)
        style.OnMouseMove()
        self.assertTrue(self.layer.motion)
        self.assertLessEqual(self.layer.mapper.GetInput().GetNumberOfPoints(), DISK_MOTION_LIMIT)
        self.assertEqual(self.layer.bounds(), bounds)
        self.assertIn('25,000 / 160,000', self.layer.note.GetInput())
        self.assertEqual(self.scene.window.renders, count + 1)
        interactor.SetEventPosition(510, 340)
        style.OnMouseMove()
        self.assertEqual(self.scene.window.renders, count + 1)
        style.OnLeftButtonUp()
        self.assertFalse(self.layer.motion)
        self.assertIs(self.layer.mapper.GetInput(), self.layer.poly)
        self.assertIn(f'{full_count:,} / 160,000', self.layer.note.GetInput())
        self.assertEqual(self.scene.window.renders, count + 2)
        self.assertEqual(self.layer.bounds(), bounds)

    def test_mapper_and_ray_share_original_ids_size_grade_and_hidden_miss(self):
        before = self.project.to_dict()
        self.layer.set_interaction_mode('inspect')
        self.assertTrue(self.layer.set_motion(True))
        poly = self.layer.mapper.GetInput()
        ids = vtk_to_numpy(poly.GetPointData().GetArray('source_index'))
        self.assertEqual(len(ids), DISK_MOTION_LIMIT)
        active = self.layer.active_payload
        np.testing.assert_array_equal(ids, active['source_index'])
        np.testing.assert_allclose(vtk_to_numpy(poly.GetPointData().GetArray('size')),
                                   active['sizes'], rtol=0)
        np.testing.assert_allclose(vtk_to_numpy(poly.GetPointData().GetScalars()),
                                   active['grade'], rtol=1e-6, equal_nan=True)
        for pos in (0, len(ids)//2, len(ids)-1):
            xyz = active['xyz'][pos]
            result = self.hit(xyz)
            self.assertEqual(result['source_index'], int(ids[pos]))
            self.assertEqual(result['centre'], xyz.tolist())
            self.assertEqual(result['size'], [3., 4., 12.])
            grade = active['grade'][pos]
            self.assertEqual(result['grade'], float(grade) if np.isfinite(grade) else None)
        omitted = int(np.flatnonzero(~np.isin(self.payload['source_index'], ids))[0])
        omitted_xyz = self.payload['xyz'][omitted]
        self.assertIsNone(self.hit(omitted_xyz))
        self.assertFalse(self.layer.selection_actor.GetVisibility())
        self.layer.set_motion(False)
        self.assertEqual(self.hit(omitted_xyz)['source_index'],
                         int(self.payload['source_index'][omitted]))
        self.assertEqual(self.project.to_dict(), before)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), self.digest)

    def test_measurement_anchor_survives_motion_and_hide_resets(self):
        self.layer.set_interaction_mode('measure')
        a = self.payload['xyz'][0]
        first = self.hit(a)
        self.assertTrue(first['awaiting_second'])
        self.layer.set_motion(True)
        self.assertEqual(self.layer.measure_anchor[0], first['source_index'])
        self.layer.set_motion(False)
        b = self.payload['xyz'][-1]
        second = self.hit(b)['measurement']
        self.assertEqual(second['from_id'], first['source_index'])
        self.assertEqual(second['distance'], np.linalg.norm(b-a))
        self.assertTrue(self.hit(a)['awaiting_second'])
        self.layer.set_motion(True)
        self.scene.set_section((90, 0, 10))
        self.assertFalse(self.layer.motion)
        self.assertIsNone(self.layer.measure_anchor)
        self.assertIs(self.layer.mapper.GetInput(), self.layer.poly)
        self.assertFalse(self.layer.set_motion(True))
        self.scene.set_section(None)
        self.layer.set_motion(True)
        self.scene.clear_disk_overlay()
        self.assertFalse(self.layer.motion)
        self.assertIsNone(self.scene.disk_overlay)

    def test_rotated_glyph_arrays_keep_orientation_and_world_centres(self):
        rotated = {**self.payload, 'grid_angles': [37., 17., -5.]}
        layer = DiskWorkspaceOverlay(rotated, self.scene.origin, 'rotated', 'hidden')
        self.assertTrue(layer.mapper.GetOrient())
        self.assertTrue(layer.set_motion(True))
        poly = layer.mapper.GetInput()
        full = vtk_to_numpy(layer.poly.GetPointData().GetArray('orientation'))
        reduced = vtk_to_numpy(poly.GetPointData().GetArray('orientation'))
        self.assertEqual(reduced.shape, (DISK_MOTION_LIMIT, 4))
        np.testing.assert_allclose(reduced, np.tile(full[0], (len(reduced), 1)))
        world = vtk_to_numpy(poly.GetPoints().GetData()) + layer.origin
        np.testing.assert_allclose(world, layer.active_payload['xyz'], atol=1e-4, rtol=0)

    def test_small_snapshot_no_switch_and_no_outline_bounds_stable(self):
        small = {**self.payload, **{key:self.payload[key][:5]
                 for key in ('xyz', 'sizes', 'grade', 'source_index')}}
        small.pop('source_bounds', None)
        layer = DiskWorkspaceOverlay(small, self.scene.origin, 'small', 'hidden')
        self.assertFalse(layer.set_motion(True))
        self.assertIs(layer.active_payload, small)
        big = {**self.payload}
        big.pop('source_bounds', None)
        layer = DiskWorkspaceOverlay(big, self.scene.origin, 'no outline', 'hidden')
        self.assertIsNone(layer.outline)
        bounds = layer.bounds()
        self.assertTrue(layer.set_motion(True))
        self.assertEqual(layer.bounds(), bounds)
        layer.set_motion(False)
        self.assertEqual(layer.bounds(), bounds)


if __name__ == '__main__':
    unittest.main()
