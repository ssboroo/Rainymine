"""Primary scene disk snapshots: coordinate registration, bounds and lifecycle."""
import hashlib
import itertools
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import numpy as np
import vtk

from rainymine.core import demo, Project
from rainymine.disk_model import DiskModel
from rainymine.scene import Scene


class NoRenderWindow:
    def __init__(self):
        self.window = vtk.vtkRenderWindow()
        self.window.SetSize(900, 500)

    def AddRenderer(self, renderer):
        self.window.AddRenderer(renderer)

    def GetInteractor(self):
        return None

    def Render(self):
        pass


class DiskWorkspaceOverlayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "model.rmdb"
        DiskModel.create(self.path, [500000., 5300000., 1000.],
                         [100, 100, 20], [10., 20., 5.], "EPSG:32648", "%", 2.7)
        with DiskModel(self.path) as db:
            db.db.execute("UPDATE blocks SET grade=1.25 WHERE id=199999")
            db.db.execute("UPDATE blocks SET grade=0 WHERE id=0")
            db.db.commit()
            self.payload = db.preview(100000)
        self.project = demo()
        self.project.crs_code = "EPSG:32648"
        self.scene = Scene(NoRenderWindow())
        self.scene.configure_presentation()
        self.scene.load(self.project)

    def show(self):
        self.scene.show_disk_overlay(self.payload, "sample", "hidden by clipping")
        return self.scene.disk_overlay

    def test_real_database_overlay_world_registration_and_bounded_camera(self):
        before = self.project.to_dict()
        disk_hash = hashlib.sha256(self.path.read_bytes()).hexdigest()
        origin, holes = self.scene.origin, self.scene.sources['holes']
        layer = self.show()
        self.assertEqual(layer.poly.GetNumberOfPoints(), len(self.payload["xyz"]))
        self.assertLessEqual(layer.poly.GetNumberOfPoints(), 100000)
        ids = layer.poly.GetPointData().GetArray("source_index")
        self.assertEqual(ids.GetValue(0), 0)
        self.assertEqual(ids.GetValue(ids.GetNumberOfTuples()-1), 199999)
        self.assertEqual(layer.poly.GetPointData().GetScalars().GetValue(0), 0)
        self.assertTrue(np.isnan(layer.poly.GetPointData().GetScalars().GetValue(1)))
        self.assertEqual(layer.actor.GetPickable(), 0)
        self.assertEqual(layer.outline.GetPickable(), 0)
        self.assertNotIn(layer.actor, self.scene.actors.values())
        self.assertIs(self.scene.sources['holes'], holes)
        self.assertEqual(self.scene.origin, origin)
        # A point in the shifted glyph dataset plus the actor translation
        # plus the shared scene origin equals the original world centre.
        for i in (0, len(self.payload['xyz'])-1):
            actual = np.array(layer.poly.GetPoint(i))+layer.actor.GetPosition()+np.array(origin)
            np.testing.assert_allclose(actual, self.payload['xyz'][i], atol=1e-5, rtol=0)
        np.testing.assert_allclose(layer.bounds(), np.array(self.payload['source_bounds'])-np.repeat(origin,2), atol=1e-5, rtol=0)
        self.assertIn(f"{len(self.payload['xyz']):,} / 200,000", layer.note.GetInput())
        for width, height in ((900, 500), (320, 690)):
            self.scene.window.window.SetSize(width, height)
            for view in ('iso', 'top', 'north', 'east'):
                self.scene.view(view)
                bounds = layer.bounds()
                for xyz in itertools.product(bounds[:2], bounds[2:4], bounds[4:]):
                    self.scene.renderer.SetWorldPoint(*xyz, 1)
                    self.scene.renderer.WorldToDisplay()
                    x,y,_ = self.scene.renderer.GetDisplayPoint()
                    self.assertTrue(.08 <= x/width <= .92, (view,x,width))
                    self.assertTrue(.04 <= y/height <= .96, (view,y,height))
        self.assertEqual(self.project.to_dict(), before)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), disk_hash)

    def test_clipping_hides_unsupported_overlay_and_rebuild_removes_it(self):
        layer = self.show()
        self.scene.set_section((90,0,80))
        self.assertTrue(layer.actor.GetVisibility())
        self.assertFalse(layer.outline.GetVisibility())
        mask = abs(self.payload['xyz'][:,0] - self.scene.origin[0]) < 45
        np.testing.assert_array_equal(layer.active_payload['source_index'], self.payload['source_index'][mask])
        np.testing.assert_allclose(layer.bounds()[:2], [-40, 40], atol=1e-8)
        # An oblique slab cannot be represented by scaling an axis-aligned box.
        self.scene.set_section((45,0,80))
        self.assertEqual(layer.actor.GetVisibility(), 0)
        self.assertEqual(layer.outline.GetVisibility(), 0)
        self.assertEqual(layer.legend.GetVisibility(), 0)
        self.assertIn("hidden by clipping", layer.note.GetInput())
        self.assertIsNone(layer.bounds())
        self.scene.set_section(None)
        self.assertEqual(layer.actor.GetVisibility(), 1)
        self.scene.set_cutaway(True)
        self.assertEqual(layer.actor.GetVisibility(), 0)
        self.scene.set_cutaway(False)
        self.assertEqual(layer.actor.GetVisibility(), 1)
        self.project.workspace['render_options']={'clip_bounds':[500000,5300000,1000,501000,5302000,1100]}
        self.scene.apply_render_controls()
        self.assertEqual(layer.actor.GetVisibility(), 0)
        self.project.workspace.pop('render_options')
        self.scene.apply_render_controls()
        self.assertEqual(layer.actor.GetVisibility(), 1)
        self.scene.load(Project())
        self.assertIsNone(self.scene.disk_overlay)
        for prop in (layer.actor,layer.outline,layer.legend,layer.note):
            self.assertFalse(self.scene.renderer.HasViewProp(prop))

    def test_mismatched_or_empty_payload_leaves_previous_overlay(self):
        first = self.show()
        for changes in ({'crs':'EPSG:32647'}, {'grade_unit':'g/t'}, {'kind':'points'},
                        {'xyz':np.empty((0,3))}):
            with self.subTest(changes=list(changes)):
                with self.assertRaises(ValueError):
                    self.scene.show_disk_overlay({**self.payload,**changes}, "bad", "hidden")
                self.assertIs(self.scene.disk_overlay, first)
                self.assertTrue(self.scene.renderer.HasViewProp(first.actor))
        self.scene.clear_disk_overlay()
        self.scene.clear_disk_overlay()
        self.assertFalse(self.scene.renderer.HasViewProp(first.actor))

    def test_empty_project_with_explicit_crs_fits_disk_only(self):
        self.scene.load(Project(crs_code="EPSG:32648"))
        layer = self.show()
        self.assertIsNone(self.scene.coordinate_grid)
        self.scene.view("top")
        centre = (np.array(layer.bounds())[::2]+np.array(layer.bounds())[1::2])/2
        np.testing.assert_allclose(self.scene.renderer.GetActiveCamera().GetFocalPoint(), centre, atol=1e-5, rtol=0)

    def test_gui_command_reads_actual_db_and_applies_only_as_snapshot(self):
        from rainymine.foundation_ui import FoundationTools
        def launch(title, work, apply):
            payload = work(lambda:False)
            self.assertLessEqual(len(payload['xyz']),100000)
            apply(payload)
        window = SimpleNamespace(disk_path=lambda:str(self.path),scene=self.scene,
                                 launch_task=Mock(side_effect=launch),_engineering_tasks=[])
        FoundationTools.disk_workspace_preview(window)
        window.launch_task.assert_called_once()
        self.assertIsNotNone(self.scene.disk_overlay)
        self.assertIn(self.path.name,self.scene.disk_overlay.note.GetInput())
        window._engineering_tasks = [object()]
        with self.assertRaises(ValueError):
            FoundationTools.disk_workspace_clear(window)
        window._engineering_tasks = []
        FoundationTools.disk_workspace_clear(window)
        self.assertIsNone(self.scene.disk_overlay)
        window.disk_path = lambda:None
        FoundationTools.disk_workspace_preview(window)
        window.launch_task.assert_called_once()


if __name__ == "__main__":
    unittest.main()
