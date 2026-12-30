"""Main workspace camera LOD on actual SQLite blocks, without an OpenGL context."""
import faulthandler
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import vtk
from vtk.util.numpy_support import vtk_to_numpy

from rainymine.core import Project
from rainymine.disk_model import DiskModel
from rainymine.large_view import (DISK_MOTION_LIMIT, DiskWorkspaceOverlay,
                                  interaction_lod, preview_polydata)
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
        # Capture the Python call stack on a native CI stall instead of
        # waiting silently for the workflow-wide timeout. No test is skipped.
        faulthandler.dump_traceback_later(90)
        self.addCleanup(faulthandler.cancel_dump_traceback_later)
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


class InteractionLodSamplingTests(unittest.TestCase):
    def test_repeated_100k_samples_are_deterministic_owned_and_exact(self):
        count = 100000
        row = np.arange(count, dtype=np.int64)
        payload = dict(kind='blocks', xyz=np.column_stack((500000.+row%400,
                       5300000.+row//400, 1000.+row%3)),
                       sizes=np.column_stack((1.+row%3, 2.+row%5, 3.+row%7)),
                       source_index=2*row[::-1]+17,
                       grade=np.where(row%2==0, row*.01, np.nan))
        poly, _ = preview_polydata(payload)
        # Any call to the native random filter is a regression, not a fallback.
        with patch.object(vtk, 'vtkMaskPoints', side_effect=AssertionError('native random sampler')):
            expected = None
            for _ in range(16):
                out = interaction_lod(poly, DISK_MOTION_LIMIT).GetOutput()
                ids = vtk_to_numpy(out.GetPointData().GetArray('source_index')).copy()
                self.assertEqual(out.GetNumberOfPoints(), DISK_MOTION_LIMIT)
                self.assertEqual(out.GetNumberOfVerts(), DISK_MOTION_LIMIT)
                self.assertEqual(len(np.unique(ids)), DISK_MOTION_LIMIT)
                rows = count-1-(ids-17)//2
                self.assertEqual((int(rows[0]), int(rows[-1])), (0, count-1))
                interval = np.arange(DISK_MOTION_LIMIT, dtype=np.int64)
                self.assertTrue(np.all(rows>=interval*count//DISK_MOTION_LIMIT))
                self.assertTrue(np.all(rows<(interval+1)*count//DISK_MOTION_LIMIT))
                if expected is None:
                    expected = ids
                else:
                    np.testing.assert_array_equal(ids, expected)
                np.testing.assert_array_equal(vtk_to_numpy(out.GetPoints().GetData()),
                                              vtk_to_numpy(poly.GetPoints().GetData())[rows])
                np.testing.assert_array_equal(vtk_to_numpy(out.GetPointData().GetArray('size')),
                                              vtk_to_numpy(poly.GetPointData().GetArray('size'))[rows])
                np.testing.assert_allclose(vtk_to_numpy(out.GetPointData().GetScalars()),
                                           vtk_to_numpy(poly.GetPointData().GetScalars())[rows],
                                           equal_nan=True)
            # The reduced VTK data owns its arrays: modifying the source
            # after sampling cannot change already-displayed ID/scalar data.
            poly.GetPointData().GetScalars().SetTuple1(0, 123456.)
            poly.GetPointData().GetArray('source_index').SetTuple1(0, 999.)
            self.assertEqual(out.GetPointData().GetScalars().GetTuple1(0), 0.)
            self.assertEqual(int(out.GetPointData().GetArray('source_index').GetTuple1(0)),
                             int(expected[0]))

    def test_small_full_and_empty_point_cloud_budgets(self):
        count = 17
        row = np.arange(count, dtype=np.int64)
        poly, _ = preview_polydata(dict(kind='points', xyz=np.column_stack((row,row*2,row*3)),
                                  source_index=row+100, intensity=row*.5))
        for budget in (1, 5, count, count+1):
            with self.subTest(budget=budget):
                sample = interaction_lod(poly, budget).GetOutput()
                ids = vtk_to_numpy(sample.GetPointData().GetArray('source_index'))
                self.assertEqual(len(ids), min(budget,count))
                self.assertEqual(sample.GetNumberOfVerts(), min(budget,count))
                self.assertEqual(len(np.unique(ids)), len(ids))
                np.testing.assert_array_equal(vtk_to_numpy(sample.GetPointData().GetScalars()),
                                              (ids-100)*.5)
                if budget>=count:
                    np.testing.assert_array_equal(ids, row+100)
        empty = interaction_lod(vtk.vtkPolyData(), 5).GetOutput()
        self.assertEqual(empty.GetNumberOfPoints(), 0)
        self.assertEqual(empty.GetNumberOfVerts(), 0)
        for invalid in (0, -1, 1.5, True):
            with self.assertRaises(ValueError):
                interaction_lod(poly, invalid)


if __name__ == '__main__':
    unittest.main()
