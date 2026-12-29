"""Main-scene disk-only ray picking and centre measurement, no GPU required."""
import hashlib
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock
import unittest

import numpy as np
import vtk

from rainymine.core import demo, Project
from rainymine.disk_model import DiskModel
from rainymine.large_view import pick_blocks_ray
from rainymine.scene import Scene


class NoRenderWindow:
    def __init__(self):
        self.window = vtk.vtkRenderWindow()
        self.window.SetSize(960, 640)

    def AddRenderer(self, renderer):
        self.window.AddRenderer(renderer)

    def GetInteractor(self):
        return None

    def Render(self):
        pass


class DiskWorkspacePickTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'actual.rmdb'
        # Sparse sample has original IDs 0 and 26, not desktop rows 0 and 1.
        DiskModel.create(self.path,[500000.,5300000.,1000.],[3,3,3],
                         [3.,4.,12.],"EPSG:32648","%",2.7)
        with DiskModel(self.path) as store:
            store.db.execute('UPDATE blocks SET grade=0 WHERE id=0')
            store.db.commit()
            self.payload = store.preview(2)
        self.assertEqual(self.payload['source_index'].tolist(),[0,26])
        self.project = demo()
        self.project.crs_code = 'EPSG:32648'
        self.scene = Scene(NoRenderWindow())
        self.scene.configure_presentation()
        self.scene.load(self.project)
        self.scene.show_disk_overlay(self.payload,'actual sample','hidden')
        self.layer = self.scene.disk_overlay
        self.scene.view('top')

    def display(self, position):
        local = self.payload['xyz'][position] - np.asarray(self.scene.origin)
        renderer = self.scene.renderer
        renderer.SetWorldPoint(*local,1)
        renderer.WorldToDisplay()
        return renderer.GetDisplayPoint()[:2]

    def hit(self, position):
        return self.layer.pick_display(self.scene.renderer,*self.display(position))

    def test_source_id_coordinates_dimensions_and_null_not_zero(self):
        before = self.project.to_dict()
        digest = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.assertIsNone(self.hit(0))
        self.layer.set_interaction_mode('inspect','disk only')
        self.assertEqual(self.hit(0),{'source_index':0,'centre':self.payload['xyz'][0].tolist(),
                                      'size':[3.,4.,12.],'grade':0.,'grade_unit':'%'})
        other = self.hit(1)
        self.assertEqual(other['source_index'],26)
        self.assertIsNone(other['grade'])
        np.testing.assert_allclose(other['centre'],self.payload['xyz'][1])
        self.assertTrue(self.layer.selection_actor.GetVisibility())
        self.assertFalse(self.layer.selection_actor.GetPickable())
        self.assertFalse(self.layer.actor.GetPickable())
        centre = self.payload['xyz'][1]-np.asarray(self.scene.origin)
        half = np.asarray([3.,4.,12.])/2
        np.testing.assert_allclose(self.layer.selection_actor.GetBounds(),
                                  np.column_stack((centre-half,centre+half)).ravel(),atol=1e-5,rtol=0)
        self.assertEqual(self.project.to_dict(),before)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(),digest)

    def test_measurement_uses_centres_preserves_anchor_on_miss_and_signed_z(self):
        self.layer.set_interaction_mode('measure','disk centre measure')
        first = self.hit(0)
        self.assertTrue(first['awaiting_second'])
        self.assertIsNone(self.layer.pick_display(self.scene.renderer,-9999,-9999))
        self.assertEqual(self.layer.measure_anchor[0],0)
        self.assertFalse(self.layer.selection_actor.GetVisibility())
        second = self.hit(1)
        self.assertEqual(second['measurement'],{'from_id':0,'to_id':26,'distance':26.,'delta_z':24.})
        self.assertIsNone(self.layer.measure_anchor)
        self.assertTrue(self.layer.ruler_actor.GetVisibility())
        self.assertFalse(self.layer.ruler_actor.GetPickable())
        np.testing.assert_allclose(self.layer.ruler_line.GetPoint1(),
                                  self.payload['xyz'][0]-self.scene.origin)
        np.testing.assert_allclose(self.layer.ruler_line.GetPoint2(),
                                  self.payload['xyz'][1]-self.scene.origin)
        self.hit(1)
        reverse = self.hit(0)
        self.assertEqual(reverse['measurement'],{'from_id':26,'to_id':0,'distance':26.,'delta_z':-24.})

    def test_finite_ray_and_direction_is_not_mutated(self):
        centre = self.payload['xyz'][0]
        origin = centre - np.array([10.,0,0])
        direction = np.array([2.,0.,0.])
        self.assertIsNone(pick_blocks_ray(origin,direction,self.payload,max_distance=8.))
        self.assertEqual(pick_blocks_ray(origin,direction,self.payload,max_distance=8.5)['source_index'],0)
        np.testing.assert_array_equal(direction,[2.,0.,0.])
        self.layer.set_interaction_mode('inspect')
        camera = self.scene.renderer.GetActiveCamera()
        camera.SetClippingRange(1.,2.)
        self.assertIsNone(self.hit(0))

    def test_perspective_camera_and_clip_reset_and_detach(self):
        self.layer.set_interaction_mode('measure')
        camera = self.scene.renderer.GetActiveCamera()
        camera.ParallelProjectionOff()
        self.scene.renderer.ResetCameraClippingRange()
        self.assertTrue(self.hit(0)['awaiting_second'])
        self.scene.set_section((90,0,10))
        self.assertIsNone(self.layer.interaction_mode)
        self.assertIsNone(self.layer.measure_anchor)
        self.assertFalse(self.layer.selection_actor.GetVisibility())
        self.assertFalse(self.layer.ruler_actor.GetVisibility())
        self.assertIsNone(self.hit(0))
        with self.assertRaises(ValueError):
            self.layer.set_interaction_mode('inspect')
        self.scene.set_section(None)
        self.assertIsNone(self.layer.interaction_mode)
        self.scene.load(Project())
        self.assertIsNone(self.scene.disk_overlay)
        for actor in (self.layer.selection_actor,self.layer.ruler_actor):
            self.assertFalse(self.scene.renderer.HasViewProp(actor))

    def test_ui_mode_handles_hit_and_miss_without_ordinary_fallthrough(self):
        from rainymine.foundation_ui import FoundationTools
        from rainymine.i18n import set_language
        set_language('en')
        self.addCleanup(set_language,'mn')
        window = SimpleNamespace(scene=self.scene,pick_points=[(1,2,3)],
                                 measure=SimpleNamespace(setChecked=Mock()),
                                 vtk=SimpleNamespace(GetEventPosition=lambda:self.display(1)))
        self.assertFalse(FoundationTools.disk_workspace_click(window))
        FoundationTools.disk_workspace_interaction(window,'inspect')
        self.assertEqual(window.pick_points,[])
        window.measure.setChecked.assert_called_once_with(False)
        self.assertTrue(FoundationTools.disk_workspace_click(window))
        self.assertIn('ID 26',self.layer.note.GetInput())
        self.assertIn('NULL %',self.layer.note.GetInput())
        window.vtk.GetEventPosition=lambda:(-9999,-9999)
        self.assertTrue(FoundationTools.disk_workspace_click(window))
        self.assertIn('No sampled block hit',self.layer.note.GetInput())
        FoundationTools.disk_workspace_interaction(window,'inspect')
        self.assertFalse(FoundationTools.disk_workspace_click(window))
        self.assertIsNone(self.layer.interaction_mode)
        self.assertNotIn('No sampled block hit',self.layer.note.GetInput())
        FoundationTools.disk_workspace_interaction(window,'measure')
        FoundationTools.disk_workspace_exit_interaction(window)
        self.assertIsNone(self.layer.interaction_mode)
        self.assertIsNone(self.layer.measure_anchor)


if __name__ == '__main__':
    unittest.main()
