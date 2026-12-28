"""Audit the existing desktop two-point measurement without an OpenGL window."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


class MeasurementWorkflowTests(unittest.TestCase):
    def test_two_points_report_distance_and_elevation_then_reset(self):
        from rainymine.ui import Window
        window = SimpleNamespace(measure_mode=False, pick_points=[],
                                 measure_label=Mock(), vtk=Mock(),
                                 scene=SimpleNamespace(renderer=Mock()))
        window.vtk.GetEventPosition.return_value = (15, 20)
        picker = Mock()
        picker.Pick.side_effect = [False, True, True]
        picker.GetPickPosition.side_effect = [(100., 200., 300.), (103., 204., 312.)]
        with patch('rainymine.ui.vtk.vtkCellPicker', return_value=picker):
            Window.toggle_measure(window, True)
            Window.on_click(window, None, None)  # miss must not consume a point
            self.assertEqual(window.pick_points, [])
            Window.on_click(window, None, None)
            self.assertEqual(window.pick_points, [(100., 200., 300.)])
            Window.on_click(window, None, None)
            window.measure_label.setText.assert_called_with('3D зай: 13.000 м\nΔZ: 12.000 м')
            self.assertEqual(window.pick_points, [])
            Window.toggle_measure(window, False)
            Window.on_click(window, None, None)
            self.assertEqual(picker.Pick.call_count, 3)
            self.assertFalse(window.measure_mode)
