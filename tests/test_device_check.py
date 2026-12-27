"""Offline acceptance probes do not read the active project or activate a license."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from rainymine.device_check import graphics_info, run_device_check, save_report
from rainymine.device_ui import report_html
from rainymine.i18n import set_language
from tests import test_workspace


def display(language="mn"):
    return dict(opengl={"vendor":"Mesa", "renderer":"Example <GPU>", "version":"4.5"},
                language=language, qt="6", vtk="9", viewport=[800, 600],
                screen_logical=[1280, 720], scale_percent=115, device_pixel_ratio=1.5)


class DeviceTests(unittest.TestCase):
    def test_parse_only_allowed_driver_fields(self):
        result = graphics_info("OpenGL vendor string: Test\n"
                               "OpenGL renderer string: NVIDIA GeForce Example/PCIe/SSE2\n"
                               "OpenGL version string: 4.6\n"
                               "OpenGL extensions: do not include\n"
                               "user: test@host\nhost: confidential")
        self.assertEqual(result, {"vendor":"Test", "renderer":"NVIDIA GeForce Example/PCIe/SSE2", "version":"4.6"})
        self.assertEqual(graphics_info("OpenGL renderer string: /home/name/info\n"
                                       "OpenGL vendor string: C:\\Users\\name\\info"), {})

    def test_synthetic_controls_and_offline_exports(self):
        with patch("rainymine.device_check.native_probe", return_value="fixture"):
            for language in ("en","mn"):
                info = run_device_check(display(language))
                self.assertTrue(info["checks_passed"])
                self.assertFalse(info["production_approved"])
                self.assertEqual(len(info["checks"]), 6)
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder) / "Хяналт.json"
                    save_report(path, info)
                    self.assertEqual(json.loads(path.read_text(encoding="utf-8")), info)
                    save_report(path.with_suffix(".html"), info)
                    html = path.with_suffix(".html").read_text(encoding="utf-8")
                    self.assertNotIn("Example <GPU>", html)
                    self.assertIn("Example &lt;GPU&gt;", html)
                    self.assertIn("38,000 t", html)
                    self.assertIn("6 / 6", html)
                    self.assertIn("Device check" if language == "en" else "Төхөөрөмжийн шалгалт", html)
                    self.assertNotIn("http", html)
                    with self.assertRaises(ValueError):
                        save_report(path.with_suffix(".rmine"), info)

    def test_save_failure_is_sanitized_and_recovery_still_runs(self):
        with patch("rainymine.device_check.native_probe", return_value="fixture"), \
                patch("rainymine.device_check.save_project", side_effect=PermissionError("secret/location")):
            report = run_device_check(display("en"))
        states = {item["key"]:item["status"] for item in report["checks"]}
        self.assertFalse(report["checks_passed"])
        self.assertEqual(states["project"], "failed")
        self.assertEqual(states["csv"], "passed")
        self.assertEqual(states["recovery"], "passed")
        self.assertNotIn("secret", json.dumps(report))
        self.assertIn("PermissionError", report_html(report))
        self.assertIn("5 / 6", report_html(report))

    def test_missing_sample_and_driver_never_count_as_success(self):
        with patch("rainymine.device_check.training_project", side_effect=FileNotFoundError("private path")), \
                patch("rainymine.device_check.native_probe", side_effect=ImportError):
            info = run_device_check(dict(display(), opengl={}))
        self.assertEqual([item["status"] for item in info["checks"]], ["failed"]*3 + ["skipped"]*3)
        self.assertFalse(info["checks_passed"])
        self.assertNotIn("private path", report_html(info))
        self.assertIn("Алгассан", report_html(info))

    def test_cancel_does_not_trigger_probe(self):
        with patch("rainymine.device_check.training_project") as example:
            with self.assertRaisesRegex(RuntimeError, "cancelled"):
                run_device_check(display(), cancel=lambda:True)
            example.assert_not_called()


class DeviceWindowTests(unittest.TestCase):
    def test_bilingual_device_button_preserves_project_path_and_undo(self):
        test_workspace.WorkspaceLayoutTests.setUpClass()
        owner = test_workspace.WorkspaceLayoutTests()
        self.addCleanup(owner.doCleanups)
        self.addCleanup(lambda:set_language("mn", persist=False))
        window = owner.make_window()
        window.path = "example-private.rmine"
        window.project.name = "private project"
        window.dirty = True
        before = window.project.to_dict()
        undo_count = len(window.history.undo_items)
        with patch.object(window, "launch_task", side_effect=lambda title,work,done:done(work(lambda:False))), \
                patch("rainymine.device_ui.DeviceDialog.exec", autospec=True) as dialog, \
                patch("rainymine.device_ui.desktop_snapshot", return_value=display()), \
                patch("rainymine.device_check.native_probe", return_value="fixture"):
            for language, label in (("mn", "Төхөөрөмж шалгах"), ("en", "Check device")):
                window.set_language(language, persist=False)
                button = window.tool_catalog["Төхөөрөмж шалгах"]
                self.assertEqual(button.caption(), label)
                self.assertFalse(button.icon().isNull())
                button.click()
                self.assertEqual(window.path, "example-private.rmine")
                self.assertEqual(window.project.to_dict(), before)
                self.assertTrue(window.dirty)
                self.assertEqual(len(window.history.undo_items), undo_count)
            self.assertEqual(dialog.call_count, 2)
