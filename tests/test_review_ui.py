"""Panel reuse and unit-aware estimation settings without a physical monitor."""
import os
import unittest
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtWidgets import QApplication
from tests.test_strata import fixture
from rainymine.strata_ui import StrataDialog


class ReviewUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_floating_data_table_focus_and_return(self):
        from tests.test_workspace import WorkspaceLayoutTests
        window = WorkspaceLayoutTests.make_window(self)
        window.show()
        self.app.processEvents()
        for _ in range(2):
            window.detach_action.setChecked(True)
            self.app.processEvents()
            self.assertIs(window.table_panel.widget(),window.data_tabs)
            self.assertTrue(window.table_panel.isVisible())
            window.focus_workspace()
            self.assertFalse(window.table_panel.isVisible())
            window.focus_workspace()
            self.assertTrue(window.table_panel.isVisible())
            window.table_panel.close()
            self.assertFalse(window.data_action.isChecked())
            window.data_action.setChecked(True)
            window.detach_action.setChecked(False)
            self.app.processEvents()
            self.assertIs(window.data_tabs.parent(),window.workspace_split)
            self.assertTrue(window.data_tabs.isVisible())
        for name in ("Судал ба атираа","Агуулгын хяналт","Овоолгын хуваарь"):
            self.assertTrue(window.tool_catalog[name].isEnabled())
        window.set_language("en",persist=False)
        self.assertEqual(window.tool_catalog["Овоолгын хуваарь"].text(),"Stockpile plan")
        window.set_language("mn",persist=False)

    def test_covariance_axes_do_not_override_search_ellipsoid(self):
        dialog = StrataDialog(None, fixture())
        self.addCleanup(dialog.close)
        dialog.method.setCurrentIndex(dialog.method.findData("kriging"))
        dialog.settings["variogram_ranges"].setText("100, 30, 20")
        dialog.settings["variogram_angles"].setText("45, 0, 10")
        params = dialog.recipe()["estimate"]
        self.assertNotIn("range_m",params)
        self.assertEqual(params["variogram_angles"],[45,0,10])
        self.assertNotEqual(params["radii"],params["variogram_ranges"])
        dialog.settings["variogram_ranges"].setText("20,-10,30")
        with self.assertRaises(ValueError):
            dialog.recipe()
        dialog.settings["variogram_ranges"].clear()
        self.assertEqual(dialog.recipe()["estimate"]["range_m"],100)
        self.assertNotIn("variogram_angles",dialog.recipe()["estimate"])
