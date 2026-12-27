"""Visible captions and overflow on small screens, both locales and larger fonts."""
import unittest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from tests.test_workspace import WorkspaceLayoutTests
from rainymine.ribbon import RibbonButton
from rainymine.theme import apply_light_palette


class ReadableWorkspaceTests(WorkspaceLayoutTests):
    def test_all_captions_fit_and_last_command_can_be_scrolled_into_view(self):
        window = self.make_window()
        window.show()
        if window.ribbon_collapsed:
            window.collapse_ribbon()
        for locale in ('mn', 'en'):
            window.set_language(locale, persist=False)
            for width, height in ((960, 640), (1280, 720), (1600, 900)):
                window.resize(width, height)
                for index in range(window.ribbon.count()):
                    window.ribbon.setCurrentIndex(index)
                    self.app.processEvents()
                    scroll = window.ribbon.widget(index)
                    buttons = scroll.findChildren(RibbonButton)
                    self.assertTrue(buttons)
                    for button in buttons:
                        self.assertLessEqual(button.caption_bounds().height(), button.caption_rect().height(), button.text())
                        self.assertGreaterEqual(button.caption_rect().width(), max(button.fontMetrics().horizontalAdvance(word) for word in button.caption().split()))
                        self.assertEqual(button.accessibleName(), button.caption())
                        self.assertLessEqual(button.mapTo(scroll.widget(), button.rect().bottomLeft()).y(), scroll.viewport().height())
                    last = max(buttons, key=lambda b: b.mapTo(scroll.widget(), b.rect().bottomRight()).x())
                    scroll.ensureWidgetVisible(last, 0, 0)
                    self.app.processEvents()
                    self.assertLessEqual(last.mapTo(scroll.viewport(), last.rect().bottomRight()).x(), scroll.viewport().width())
                    self.assertGreaterEqual(last.mapTo(scroll.viewport(), last.rect().topLeft()).x(), 0)

    def test_larger_font_keeps_full_caption_and_native_click(self):
        button = RibbonButton()
        font = QFont(self.app.font())
        font.setPixelSize(20)
        button.setFont(font)
        button.setText('Хөндлөн шалгалт / Cross-validation')
        button.show()
        self.app.processEvents()
        self.addCleanup(button.close)
        self.assertLessEqual(button.caption_bounds().height(), button.caption_rect().height())
        clicked=[]
        button.clicked.connect(lambda: clicked.append(True))
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        self.assertEqual(clicked,[True])

    def test_light_palette_replaces_inherited_dark_text_pairs(self):
        original=self.app.palette()
        self.addCleanup(lambda: self.app.setPalette(original))
        dark=QPalette();dark.setColor(QPalette.ColorRole.Text,QColor('white'))
        self.app.setPalette(dark)
        apply_light_palette(self.app)
        palette=self.app.palette()
        self.assertLess(palette.color(QPalette.ColorRole.Text).lightness(),80)
        self.assertGreater(palette.color(QPalette.ColorRole.Base).lightness(),240)

    def test_block_columns_keep_readable_width_and_scroll(self):
        window=self.make_window();window.resize(960,640);window.show();self.app.processEvents()
        self.assertTrue(all(window.block_table.columnWidth(i)>=105 for i in range(1,7)))
        self.assertGreater(window.block_table.horizontalScrollBar().maximum(),0)

    def test_scales_locales_and_ribbon_icons(self):
        from rainymine.icons import PATHS
        from rainymine.theme import INTERFACE_SCALES
        from rainymine.i18n import set_language
        self.addCleanup(lambda:set_language('mn', persist=False))
        window = self.make_window()
        window.resize(960, 640)
        window.show()
        if window.ribbon_collapsed:
            window.collapse_ribbon()
        self.assertEqual(window.scale_combo.count(), len(INTERFACE_SCALES))
        self.assertEqual(len({window.ribbon.tabIcon(i).cacheKey() for i in range(10)}), 10)
        for index, scale in enumerate(INTERFACE_SCALES):
            window.set_language(('mn', 'en')[index % 2], persist=False)
            window.set_interface_scale(scale, persist=False)
            for tab in range(window.ribbon.count()):
                window.ribbon.setCurrentIndex(tab)
                self.app.processEvents()
                page = window.ribbon.widget(tab)
                for button in page.findChildren(RibbonButton):
                    self.assertIn(button.property('iconKind'), PATHS, button.caption())
                    self.assertFalse(button.icon().pixmap(48, 48).isNull())
                    self.assertEqual(button.iconSize().width(), round(22*scale/100))
                    self.assertLessEqual(button.caption_bounds().height(), button.caption_rect().height())
                    self.assertEqual(button.accessibleName(), button.caption())
                    self.assertLess(button.mapTo(page.widget(), button.rect().bottomLeft()).y(),
                                    page.viewport().height(), button.caption())
            self.assertEqual(window.view_scroll.verticalScrollBar().maximum(), 0)
            self.assertTrue(all(a.icon().isNull() for a in window.menuBar().actions() if a.menu()))
            self.assertTrue(all(not entry[-1].isNull() for entry in window.tool_entries()))
        window.set_interface_scale('invalid', persist=False)
        self.assertEqual(window.interface_scale, 100)

    def test_training_button_discard_guard_save_reopen_and_csv(self):
        from pathlib import Path
        import csv
        import tempfile
        from unittest.mock import patch
        from rainymine.schedule_ui import ScheduleDialog
        from rainymine.core import load_project
        from rainymine.i18n import set_language
        self.addCleanup(lambda:set_language('mn', persist=False))
        w = self.make_window()
        w.dirty = True
        w.path = 'existing.rmine'
        start = w.tool_catalog['Жишээ ажиллуулах']
        original = w.project
        with patch.object(w, 'may_discard', return_value=False):
            start.click()
        self.assertIs(w.project, original)
        self.assertEqual(w.path, 'existing.rmine')
        with patch.object(w, 'may_discard', return_value=True), patch.object(w.recovery, 'clear'), \
                patch.object(w, 'launch_task', side_effect=lambda _,work,done:done(work(lambda:False))), \
                patch('rainymine.schedule_ui.show_plan') as report:
            start.click()
            self.assertIsNone(w.path)
            self.assertTrue(w.dirty)
            report.assert_called_once()
            w.tool_catalog['Хуваарийн тайлан'].click()
            self.assertEqual(report.call_count, 2)
        self.assertEqual(w.ribbon.currentIndex(), 4)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'Төлөвлөгөө.rmine'
            with patch('rainymine.ui.QFileDialog.getSaveFileName', return_value=(str(path), '')), \
                    patch.object(w.recovery, 'clear'):
                self.assertTrue(w.save())
            saved = load_project(path)
            self.assertEqual(saved.workspace['schedule'], w.project.workspace['schedule'])
            for locale, heading in (('en','Period'), ('mn','Үе')):
                w.set_language(locale, persist=False)
                dlg = ScheduleDialog(w, saved.workspace['schedule'])
                self.addCleanup(dlg.close)
                self.assertEqual(dlg.tabs.widget(0).model().headerData(0, Qt.Orientation.Horizontal), heading)
                for i, count in enumerate((8, 40)):
                    dlg.tabs.setCurrentIndex(i)
                    target = Path(folder) / f'{locale}-{i}.csv'
                    with patch.object(w, 'destination', return_value=str(target)):
                        dlg.export()
                    with target.open(encoding='utf-8-sig') as stream:
                        self.assertEqual(len(list(csv.DictReader(stream))), count)
