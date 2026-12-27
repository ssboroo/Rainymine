"""Qt delivery, native data pipelines and editor coverage without a display."""
from copy import deepcopy
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QTimer, QEventLoop
from PySide6.QtWidgets import QApplication, QMessageBox
from rainymine.i18n import set_language
from rainymine.strata_model import build_strata
from rainymine.strata_section import StrataSection
from rainymine.strata_ui import StrataDialog
from tests.test_scene import NoRenderWindow, Scene
from tests.test_strata import fixture, recipe


class StrataUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self):
        set_language("mn", persist=False)

    def test_editor_reorder_density_and_estimation_switch(self):
        for locale in ("mn", "en"):
            set_language(locale, persist=False)
            dialog = StrataDialog(None, fixture())
            self.addCleanup(dialog.close)
            dialog.table.item(0, 1).setText("2.6")
            dialog.move_row(1)
            self.assertEqual(dialog.recipe()["densities"], {"A": 2.6})
            self.assertEqual(dialog.recipe()["order"], ["B", "A", "C"])
            dialog.method.setCurrentIndex(0)
            self.assertIsNone(dialog.recipe()["estimate"])
            dialog.method.setCurrentIndex(dialog.method.findData("kriging"))
            self.assertEqual(dialog.recipe()["estimate"]["range_m"], 100)
            self.assertTrue(dialog.family.isEnabled())
            dialog.grid_fields[6].setText("0")
            with self.assertRaises(ValueError):
                dialog.recipe()

    def test_interactive_slices_and_categorical_ids_preserve_nulls(self):
        project, _ = build_strata(fixture(), recipe(estimate=None))
        project.workspace["render_options"] = {"scalar_range": [10, 20]}
        scene = Scene(NoRenderWindow())
        scene.mode = "lithology"
        scene.load(project)
        self.assertEqual(scene.lut.GetNumberOfAnnotatedValues(), 3)
        self.assertEqual(scene.lut.GetTableRange(), (0, 3))
        self.assertTrue(scene.actors["blocks"].GetVisibility())
        self.assertGreater(scene.sources["blocks"].GetNumberOfCells(), 0)
        info = scene.identify(scene.actors["blocks"], 0)
        self.assertIn(info["lithology"], "ABC")
        self.assertIsNone(info["grade"])
        scene.mode = "assay"
        scene.load(project)
        self.assertEqual(scene.lut.GetTableRange(), (10, 20))
        self.assertEqual(scene.sources["blocks"].GetNumberOfCells(), 0)
        section = StrataSection(project)
        self.addCleanup(section.close)
        section.resize(850, 420)
        section.show()
        for i in range(3):
            section.axis.setCurrentIndex(i)
            section.slider.setValue(1000)
            self.app.processEvents()
            self.assertTrue(section.canvas.visible)
            self.assertFalse(section.grab().isNull())
        section.rock.setCurrentIndex(section.rock.findData("B"))
        self.assertFalse(section.canvas.visible)
        section.slider.setValue(500)
        self.assertEqual({b["domain"] for b in section.canvas.visible}, {"B"})

    def test_background_apply_real_workspace_undo_invalidate_and_restore(self):
        from tests.test_workspace import WorkspaceLayoutTests
        window = WorkspaceLayoutTests.make_window(self)
        window.project = original = fixture()
        window.refresh()
        window.set_language("en", persist=False)
        self.assertEqual(window.tool_catalog["Давхарга шинэчлэх"].text(), "Rebuild strata")
        window.record_start()
        with patch.object(window, "strata_results") as shown, \
                patch.object(QMessageBox, "critical") as critical, \
                patch.object(QMessageBox, "warning") as warning:
            window.strata_run(recipe())
            loop = QEventLoop()
            window._engineering_tasks[0].worker.finished.connect(loop.quit)
            QTimer.singleShot(5000, loop.quit)
            loop.exec()
            self.app.processEvents()
            critical.assert_not_called()
            warning.assert_not_called()
            shown.assert_called_once()
        self.assertEqual(len(window.history.undo_items), 1)
        self.assertEqual(window._recorded_steps[-1]["tool"], "logged_strata")
        self.assertEqual(window.block_model.rowCount(), 12)
        edited = deepcopy(window.project)
        edited.assays.pop()
        window.guard(lambda: window.commit(edited))
        self.assertEqual(window.block_model.rowCount(), 0)
        window.undo()
        self.assertEqual(window.block_model.rowCount(), 12)
        window.undo()
        self.assertEqual(window.project, original)
        window.redo()
        self.assertEqual(window.block_model.rowCount(), 12)
