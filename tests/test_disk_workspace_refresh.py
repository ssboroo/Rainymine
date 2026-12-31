"""Exercise disk UI commands with SQLite, VTK geometry and a queued test worker."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import numpy as np
import vtk
from vtk.util.numpy_support import vtk_to_numpy

from rainymine.core import Project
from rainymine.disk_model import DiskModel
from rainymine.foundation_ui import FoundationTools
from rainymine.scene import Scene


class Window(FoundationTools):
    def __init__(self, path):
        self.path = path
        self.project = Project(crs_code='EPSG:32648', grade_unit='%')
        self._engineering_tasks = []
        self.computing = False
        self.statusBar = Mock()
        self.pending = []
        window = vtk.vtkRenderWindow()
        window.SetSize(800, 600)
        window.Render = lambda: None
        self.scene = Scene(window)
        self.scene.configure_presentation()
        self.scene.load(self.project)

    def disk_path(self):
        return str(self.path)

    def launch_task(self, title, work, apply):
        self.pending.append((work, apply))

    def finish(self):
        work, apply = self.pending.pop()
        apply(work(lambda: False))

    def edit(self, grade, block=0):
        self.foundation_params = lambda title, fields: {
            **fields, 'Block ID': block, 'Grade (blank=NULL)': grade}
        self.disk_edit()


class WorkspaceRefreshTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'Зэс #1.rmdb'
        DiskModel.create(self.path, [500000., 5300000., 1000.], [201, 201, 1],
                         [3., 4., 10.], 'EPSG:32648', '%', 2.7)
        self.ui = Window(self.path)
        self.scene = self.ui.scene
        self.ui.disk_workspace_preview()
        self.ui.finish()
        self.scene.view('top')

    def test_edit_undo_redo_refreshes_grade_and_lod_without_camera_reset(self):
        camera = self.scene.renderer.GetActiveCamera()
        camera.Zoom(1.4)
        pose = (camera.GetPosition(), camera.GetFocalPoint(), camera.GetParallelScale())
        before = self.ui.project.to_dict()
        for command, expected in [(lambda: self.ui.edit('0'), 0.),
                                  (self.ui.disk_undo, None),
                                  (lambda: self.ui.disk_undo(True), 0.),
                                  (lambda: self.ui.edit('3.25'), 3.25)]:
            old = self.scene.disk_overlay
            old.set_interaction_mode('measure')
            command()
            self.assertIsNone(self.scene.disk_overlay)
            self.assertFalse(self.scene.renderer.HasViewProp(old.actor))
            self.ui.finish()
            layer = self.scene.disk_overlay
            self.assertIsNone(layer.interaction_mode)
            self.assertEqual(pose, (camera.GetPosition(), camera.GetFocalPoint(),
                                    camera.GetParallelScale()))
            layer.set_interaction_mode('inspect')
            for moving in (False, True):
                layer.set_motion(moving)
                self.assertEqual(layer.motion, moving)
                scalars = vtk_to_numpy(layer.mapper.GetInput().GetPointData().GetScalars())
                np.testing.assert_equal(scalars[0], np.nan if expected is None else expected)
                local = layer.payload['xyz'][0] - np.array(self.scene.origin)
                renderer = self.scene.renderer
                renderer.SetWorldPoint(*local, 1)
                renderer.WorldToDisplay()
                hit = layer.pick_display(renderer, *renderer.GetDisplayPoint()[:2])
                self.assertEqual((hit['source_index'], hit['grade']), (0, expected))
        self.assertEqual(before, self.ui.project.to_dict())

    def test_other_store_same_filename_no_history_and_invalid_edit_keep_layer(self):
        old = self.scene.disk_overlay
        self.ui.disk_undo()
        with self.assertRaises(ValueError):
            self.ui.edit('101')
        other = self.path.parent / 'other' / self.path.name
        other.parent.mkdir()
        DiskModel.create(other, [0., 0., 0.], [2, 2, 2], [1., 1., 1.], 'EPSG:32648', '%')
        self.ui.path = other
        self.ui.edit('4')
        self.ui.disk_undo()
        self.assertIs(self.scene.disk_overlay, old)
        self.assertFalse(self.ui.pending)

    def test_cancel_drops_old_grade_but_preserves_committed_edit(self):
        self.ui.edit('2.5')
        work, _ = self.ui.pending.pop()
        with self.assertRaises(RuntimeError):
            work(lambda: True)
        self.assertIsNone(self.scene.disk_overlay)
        with DiskModel(self.path, read_only=True) as db:
            self.assertEqual(db.db.execute('SELECT grade FROM blocks WHERE id=0').fetchone(), (2.5,))

    def test_missing_store_is_not_recreated_and_old_layer_stays_detached(self):
        self.ui.edit('2')
        self.path.unlink()
        with self.assertRaises(ValueError):
            self.ui.finish()
        self.assertFalse(self.path.exists())
        self.assertIsNone(self.scene.disk_overlay)

    def test_hidden_layer_refresh_respects_section_and_keeps_later_replacement(self):
        self.scene.set_section((90, 0, 5))
        self.ui.edit('4.25')
        self.ui.finish()
        layer = self.scene.disk_overlay
        self.assertFalse(layer.actor.GetVisibility())
        self.scene.set_section(None)
        self.assertTrue(layer.actor.GetVisibility())
        self.assertEqual(layer.payload['grade'][0], 4.25)
        self.ui.edit('5')
        work, apply = self.ui.pending.pop()
        fresh = work(lambda: False)
        self.scene.show_disk_overlay(fresh, 'newer layer', 'hidden')
        replacement = self.scene.disk_overlay
        apply(fresh)
        self.assertIs(self.scene.disk_overlay, replacement)

    def test_rejects_changed_geometry_without_showing_partial_rows(self):
        self.ui.edit('2')
        with DiskModel(self.path) as db:
            db.db.execute('UPDATE blocks SET z=z+1 WHERE id=40000')
            db.db.commit()
        with self.assertRaisesRegex(ValueError, 'geometry'):
            self.ui.finish()
        self.assertIsNone(self.scene.disk_overlay)

    def test_refresh_reads_one_snapshot_across_batches_and_never_scans_all_grades(self):
        with DiskModel(self.path) as writer:
            self.assertEqual(writer.db.execute('PRAGMA journal_mode=WAL').fetchone()[0], 'wal')
            preview = writer.preview(2500)
            last = int(preview['source_index'][-1])
            self.assertLess(len(preview['xyz']), preview['source_points'])
            writer.edit(0, 1.25, 2.7, None)
            calls = []

            def during_read():
                calls.append(True)
                if len(calls) == 2:
                    writer.edit(last, 2.5, 2.7, None)
                return False

            with DiskModel(self.path, read_only=True) as reader:
                queries = []
                reader.db.set_trace_callback(queries.append)
                refreshed = reader.refresh_preview_grades(preview, during_read)
                self.assertFalse(reader.db.in_transaction)
                self.assertGreaterEqual(len(calls), 3)
                self.assertTrue(np.isnan(preview['grade'][0]))
                self.assertEqual(refreshed['grade'][0], 1.25)
                self.assertTrue(np.isnan(refreshed['grade'][-1]))
                self.assertNotIn('unestimated_source_blocks', refreshed)
                batches = [q for q in queries if 'FROM blocks WHERE id IN' in q]
                self.assertEqual(len(batches), (len(preview['xyz']) + 899)//900)
                self.assertFalse(any('COUNT(' in q.upper() for q in queries))
                self.assertEqual(reader.refresh_preview_grades(preview)['grade'][-1], 2.5)


def benchmark_refresh(counts=(100, 100, 100)):
    """Compare a full preview and a grade-only refresh, excluding rendering."""
    from statistics import median
    from timeit import repeat

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'refresh.rmdb'
        DiskModel.create(path, [500000., 5300000., 1000.], list(counts),
                         [3., 4., 10.], 'EPSG:32648', '%', 2.7)
        with DiskModel(path) as writer:
            snapshot = writer.preview(100000)
            writer.edit(0, 3.25, 2.7, None)
        with DiskModel(path, read_only=True) as reader:
            def refresh():
                return reader.refresh_preview_grades(snapshot)
            updated = refresh()
            full = reader.preview(100000)
            for key in ('source_index', 'xyz', 'sizes', 'grade'):
                np.testing.assert_equal(updated[key], full[key])
            print('source', full['source_points'], 'sample', len(full['xyz']))
            for name, action in [('preview', reader.preview), ('refresh', refresh)]:
                print(name, round(1000 * median(repeat(action, number=1, repeat=5)), 2), 'ms')
