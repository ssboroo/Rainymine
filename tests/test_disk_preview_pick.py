"""Exercise the standalone dialog callbacks with Qt and VTK, without OpenGL."""
import unittest
from unittest.mock import patch

import numpy as np
import vtk
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QWidget
from shiboken6 import isValid
from vtkmodules.qt import QVTKRenderWindowInteractor as qvtk

from rainymine.large_view import LargePreviewFactory


class PreviewWidget(QWidget):
    """Keep VTK's real display transform, replacing only render and input dispatch."""
    def __init__(self, parent):
        super().__init__(parent)
        self.window = vtk.vtkRenderWindow()
        self.window.SetSize(800, 600)
        self.window.Render = lambda: None
        self.callbacks = {}

    def GetRenderWindow(self):
        return self.window

    def AddObserver(self, name, callback):
        self.callbacks[name] = callback

    def GetEventPosition(self):
        return 400, 300

    def SetInteractorStyle(self, style):
        self.style = style

    def Initialize(self):
        pass

    def Finalize(self):
        pass


class PreviewPickTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        # Only the two stacked blocks intersect the centre ray. Row 1 is
        # absent in motion. The last row is retained, with a 64-bit source ID.
        n = 50001
        xyz = np.zeros((n, 3))
        xyz[:, 0] = 10
        xyz[0, 0] = -10
        xyz[1] = [0, 0, 4]
        xyz[-1] = [0, 0, -4]
        xyz += [500000., 5300000., 1000.]
        grade = np.zeros(n)
        grade[1], grade[-1] = 2.75, 6.25
        payload = dict(kind='blocks', xyz=xyz, sizes=np.ones_like(xyz), grade=grade,
                       source_index=2**35 + np.arange(n), stride=1,
                       source_points=n, matched_before_sampling=n)
        self.parent = QWidget()
        self.parent._preview_dialogs = []
        self.addCleanup(self.close_preview_widget, self.parent)
        with patch.object(qvtk, 'QVTKRenderWindowInteractor', PreviewWidget):
            dialog = LargePreviewFactory.show(self.parent, payload, 'Test')
        self.addCleanup(self.close_preview_widget, dialog)
        _, _, renderer, self.mapper, _, widget, *_ = dialog.pipeline
        self.events = widget.callbacks
        self.camera = renderer.GetActiveCamera()
        self.camera.SetPosition(0, 0, 20)
        self.camera.SetFocalPoint(0, 0, 0)
        self.camera.SetViewUp(0, 1, 0)
        self.camera.SetClippingRange(1, 40)
        self.label = dialog.findChildren(QLabel)[-1]
        self.lod, self.measure = dialog.findChildren(QCheckBox)

    def close_preview_widget(self, widget):
        # LIFO: release the dialog before its parent, on the GUI thread.
        # Do not leave Qt/VTK teardown to another test's nested export loop
        # or dispatch unrelated timers, events or deferred deletes.
        self.assertTrue(widget.close())
        widget.deleteLater()
        QCoreApplication.sendPostedEvents(widget, QEvent.Type.DeferredDelete)
        self.assertFalse(isValid(widget), 'Preview widget survived test cleanup')

    def click(self):
        self.events['LeftButtonPressEvent'](None, None)
        return self.label.text()

    def test_motion_uses_drawn_rows_and_original_measurement_centres(self):
        self.measure.setChecked(True)
        self.assertIn(f'#{2**35 + 1} ', self.click())
        self.events['StartInteractionEvent'](None, None)
        self.assertEqual(self.mapper.GetInput().GetNumberOfPoints(), 25000)
        result = self.click()
        self.assertIn(f'#{2**35 + 50000} ', result)
        self.assertIn('6.25', result)
        self.assertIn('3D 8.000 m', result)
        self.assertIn('ΔZ -8.000 m', result)
        self.events['EndInteractionEvent'](None, None)
        self.assertIn(f'#{2**35 + 1} ', self.click())
        self.events['StartInteractionEvent'](None, None)
        self.lod.setChecked(False)
        self.assertIn(f'#{2**35 + 1} ', self.click())

    def test_clipped_miss_does_not_consume_measurement_anchor(self):
        for parallel in (True, False):
            with self.subTest(parallel=parallel):
                self.measure.setChecked(True)
                self.camera.SetParallelProjection(parallel)
                self.camera.SetClippingRange(1, 40)
                self.assertIn(f'#{2**35 + 1} ', self.click())
                self.camera.SetClippingRange(1, 10)
                self.assertNotIn('#', self.click())
                self.camera.SetClippingRange(18, 40)
                self.assertIn('3D 8.000 m', self.click())
                self.measure.setChecked(False)


def benchmark_clicks():
    """Median warm CPU click time in ms, without GPU rendering or CI timing gates."""
    from statistics import median
    from timeit import repeat

    PreviewPickTests.setUpClass()
    case = PreviewPickTests('test_motion_uses_drawn_rows_and_original_measurement_centres')
    try:
        case.setUp()
        for event, row in [('EndInteractionEvent', 1), ('StartInteractionEvent', 50000)]:
            case.events[event](None, None)
            case.assertIn(f'#{2**35 + row} ', case.click())
            timings = repeat(case.click, number=1, repeat=21)
            print(case.mapper.GetInput().GetNumberOfPoints(), round(median(timings)*1000, 2))
    finally:
        case.doCleanups()
