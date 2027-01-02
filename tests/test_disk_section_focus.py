"""Projected disk sections in the desktop controls, without a GPU."""
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
import unittest
from unittest.mock import patch

import numpy as np
from vtk.util.numpy_support import vtk_to_numpy
from rainymine.core import Project, load_project, save_project
from rainymine.disk_model import DiskModel
from rainymine.viewing import SECTION_OFFSET_LIMIT, named_section, validate_section
from tests.test_disk_workspace_slab import grid, make_scene, payload


class DiskSectionFocusTests(unittest.TestCase):
    def test_section_tab_reaches_projected_store_and_round_trips(self):
        from tests.test_workspace import WorkspaceLayoutTests
        WorkspaceLayoutTests.setUpClass()
        window = WorkspaceLayoutTests.make_window(self)
        window.project = Project(crs_code='EPSG:32648')
        window.refresh()
        scene = window.scene
        if scene.cutaway:  # The startup demo can leave this viewport filter enabled.
            window.display_buttons['Тасалж харах'].click()
        self.assertEqual(scene.origin, (0, 0, 0))
        with TemporaryDirectory() as folder:
            db = Path(folder) / 'sample.rmdb'
            DiskModel.create(db, [500000, 5300000, 1000], [3, 3, 1], [4, 6, 2],
                             'EPSG:32648', '%')
            before = db.read_bytes()
            with DiskModel(db, read_only=True) as model:
                scene.show_disk_overlay(model.preview(), 'sample', 'hidden')
            layer = scene.disk_overlay
            window.open_section_controls()
            self.assertTrue(window.project_pages.currentWidget().isAncestorOf(window.disk_section_button))
            window.width.setValue(.1)
            self.assertFalse(layer.actor.GetVisibility())
            for azimuth, offset, ids in [(0, 5300009, [3, 4, 5]), (90, 500006, [1, 4, 7]),
                                         (270, -500006, [1, 4, 7]), (180, -5300009, [3, 4, 5])]:
                window.angle.setValue(azimuth)
                with patch('PySide6.QtWidgets.QMessageBox.critical') as error:
                    window.disk_section_button.click()
                    error.assert_not_called()
                self.assertEqual(scene.section, (azimuth, offset, .1))
                self.assertTrue(layer.actor.GetVisibility())
                points = layer.mapper.GetInput().GetPointData()
                np.testing.assert_array_equal(vtk_to_numpy(points.GetArray('source_index')), ids)
                np.testing.assert_allclose(scene.renderer.GetActiveCamera().GetFocalPoint(),
                                           [500006, 5300009, 1001], rtol=0, atol=.01)
            self.assertEqual(db.read_bytes(), before)
            self.assertFalse(window.project.workspace.get('sections'))
            path = Path(folder) / 'section.rmine'
            save_project(path, named_section(window.project, 'A', list(scene.section)))
            window.project = load_project(path)
            window.refresh()
            with DiskModel(db, read_only=True) as model:
                scene.show_disk_overlay(model.preview(), "sample", "hidden")
            window.slab.setChecked(False)
            window.offset.setValue(0)
            with patch.object(window, 'choose', return_value=0):
                window.open_section()
            self.assertEqual(scene.section, (180, -5300009, .1))
            self.assertTrue(scene.disk_overlay.actor.GetVisibility())
            window.angle.setValue(45)
            with self.assertRaises(ValueError):
                window.focus_disk_section()
            self.assertEqual(scene.section, (45, -5300009, .1))
            window.angle.setValue(0)
            scene.set_cutaway(True)
            with self.assertRaises(ValueError):
                window.focus_disk_section()
            self.assertEqual(window.offset.value(), -5300009)

    def test_sparse_gap_and_nonzero_scene_origin_use_original_sample(self):
        scene = make_scene(payload([[0, 0, 0], [0, 40, 0], [0, 100, 0]]))
        scene.set_section((0, 100, .1))
        layer = scene.disk_overlay
        self.assertEqual(layer.central_section_offset(0), 40)
        self.assertEqual(layer.central_section_offset(180), -40)
        self.assertIsNone(layer.central_section_offset(89.99))
        layer.payload['grid_angles'] = [95, 0, 0]
        self.assertIsNone(layer.central_section_offset(90))

    def test_offset_bounds_are_finite_and_symmetric(self):
        for sign in (-1, 1):
            validate_section([0, sign * SECTION_OFFSET_LIMIT, .1])
            for invalid in (SECTION_OFFSET_LIMIT + 1, float('inf'), float('nan')):
                with self.assertRaises(ValueError):
                    validate_section([0, sign * invalid, .1])


if __name__ == '__main__':
    layer = make_scene(grid()).disk_overlay
    times = []
    for _ in range(22):
        start = perf_counter()
        offset = layer.central_section_offset(0)
        times.append((perf_counter()-start)*1000)
        assert offset == 1494  # equally close rows, first sample wins
    print('100k centres / offset only, median ms (21 runs)', median(times[1:]))
