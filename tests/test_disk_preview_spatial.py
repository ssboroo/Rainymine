"""Regression for fixed-stride aliasing, actual source geometry and bounded display."""
import csv
from pathlib import Path
import tempfile
import unittest

import numpy as np

from rainymine.disk_model import DiskModel, regular_preview_ids
from rainymine.disk_import import import_disk_csv
from rainymine.large_view import preview_polydata, preview_mapper, source_outline, interaction_lod, pick_blocks_ray


class DiskPreviewSpatialTests(unittest.TestCase):
    def test_fifty_million_grid_id_plan_has_all_three_axes(self):
        # Exactly the previous failing shape: stride 500 selects only x=0.
        counts = [500, 500, 200]
        ids = regular_preview_ids(counts, 100_000)
        self.assertLessEqual(len(ids), 100_000)
        self.assertGreaterEqual(len(ids), 90_000)
        np.testing.assert_array_equal(ids, regular_preview_ids(counts, 100_000))
        self.assertTrue(np.all(np.diff(ids) > 0))
        for coords, maximum in ((ids % 500, 499), (ids // 500 % 500, 499),
                                (ids // 250_000, 199)):
            self.assertGreater(len(np.unique(coords)), 20)
            self.assertEqual((coords.min(), coords.max()), (0, maximum))
        self.assertEqual((ids[0], ids[-1]), (0, 49_999_999))

    def test_anisotropic_thin_and_tiny_budgets(self):
        for counts, cap in [([500_000, 2, 1], 99), ([1, 1, 100], 10),
                            ([5, 5, 5], 1), ([5, 5, 5], 2), ([2, 2, 2], 8)]:
            with self.subTest(counts=counts, cap=cap):
                ids = regular_preview_ids(counts, cap)
                self.assertTrue(0 < len(ids) <= cap)
                self.assertTrue(np.all(np.diff(ids) > 0))
                self.assertLess(ids[-1], np.prod(counts))
                if cap >= 2:
                    self.assertEqual((ids[0], ids[-1]), (0, np.prod(counts)-1))

    def test_actual_database_preserves_geometry_grade_id_and_extent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.rmdb"
            origin, counts, size = [500000., 5300000., 1000.], [100, 100, 20], [10., 20., 5.]
            DiskModel.create(path, origin, counts, size, "EPSG:32648", "%", 2.7)
            with DiskModel(path) as store:
                # Assign grades only at two known source IDs; NULLs must stay NULL.
                store.db.execute("UPDATE blocks SET grade=CASE WHEN id=0 THEN 0.0 ELSE 1.25 END WHERE id IN (0,199999)")
                store.db.commit()
                payload = store.preview(2000)
                repeated = store.preview(2000)
                self.assertEqual(payload["sampling"], "regular_xyz")
                self.assertEqual(payload["source_points"], 200_000)
                self.assertEqual(payload["unestimated_source_blocks"], 199_998)
                self.assertLessEqual(len(payload["xyz"]), 2000)
                self.assertEqual(payload["grade"][0], 0)
                self.assertEqual(payload["grade"][-1], 1.25)
                self.assertEqual(np.isnan(payload["grade"]).sum(), len(payload["grade"])-2)
                ids = payload["source_index"]
                np.testing.assert_array_equal(ids, repeated["source_index"])
                self.assertGreater(len(np.unique(ids % 100)), 1)
                self.assertGreater(len(np.unique(ids // 100 % 100)), 1)
                self.assertGreater(len(np.unique(ids // 10000)), 1)
                ijk = np.column_stack([ids % 100, ids // 100 % 100, ids // 10000])
                np.testing.assert_allclose(payload["xyz"], np.array(origin) + (ijk + .5)*size)
                np.testing.assert_allclose(payload["sizes"], np.broadcast_to(size, payload["sizes"].shape))
                np.testing.assert_allclose(payload["source_bounds"], [500000,501000,5300000,5302000,1000,1100])
                self.assertEqual(store.count(), 200000)
                self.assertEqual(store.db.execute("PRAGMA quick_check").fetchone()[0], "ok")
            poly, local = preview_polydata(payload)
            self.assertEqual(poly.GetNumberOfPoints(), len(ids))
            self.assertEqual(poly.GetPointData().GetArray("source_index").GetValue(len(ids)-1), 199999)
            mapper = preview_mapper(poly, payload)
            self.assertIn("Glyph3DMapper", mapper.GetClassName())
            np.testing.assert_allclose(mapper.GetBounds(), np.array(payload["source_bounds"])-np.repeat(local,2))
            envelope = source_outline(payload, local)
            self.assertEqual(envelope.GetPickable(), 0)
            np.testing.assert_allclose(envelope.GetBounds(), np.array(payload["source_bounds"])-np.repeat(local,2))
            selected = pick_blocks_ray(payload["xyz"][0] - [100,0,0], [1,0,0], payload)
            self.assertEqual(selected["source_index"], 0)
            reduced = interaction_lod(poly, 500).GetOutput()
            self.assertEqual(reduced.GetNumberOfPoints(), 500)
            original = reduced.GetPointData().GetArray("source_index")
            reduced_ids = np.array([original.GetValue(i) for i in range(500)])
            self.assertTrue(np.isin(reduced_ids, ids).all())
            for axis in (reduced_ids % 100, reduced_ids // 100 % 100, reduced_ids // 10000):
                self.assertGreater(len(np.unique(axis)), 1)

    def test_unstructured_import_uses_interval_sample_without_false_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "import.rmdb"
            source = Path(tmp) / "source.csv"
            columns = ["x","y","z","dx","dy","dz","grade"]
            with source.open("w",newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(columns)
                for i in range(1000):
                    writer.writerow([500000+i%10*10,5300000+i//10%10*10,100+i//100*10,10,10,10,i%10])
            import_disk_csv(source,path,{k:k for k in columns},"EPSG:32648","%")
            with DiskModel(path) as store:
                payload = store.preview(100)
                self.assertEqual(payload["sampling"], "id_intervals")
                self.assertEqual(len(payload["xyz"]), 100)
                self.assertGreater(len(np.unique(payload["xyz"][:,0])), 1)
                self.assertNotIn("source_bounds",payload)
                complete = store.preview(1000)
                self.assertEqual(complete["sampling"], "all")
                self.assertIn("source_bounds",complete)
                np.testing.assert_array_equal(complete["source_index"],np.arange(1000))

    def test_cancel_and_reopen_and_invalid_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.rmdb"
            DiskModel.create(path,[0,0,0],[10,10,10],[1,1,1],"EPSG:32648","%")
            with DiskModel(path) as store:
                with self.assertRaisesRegex(RuntimeError,"cancelled"):
                    store.preview(100,cancel=lambda: True)
                self.assertGreater(len(store.preview(100)["xyz"]),0)
                # Simulate a corrupted store. Do not silently invent a missing ID.
                store.db.execute("DELETE FROM blocks WHERE id=10")
                store.db.commit()
                with self.assertRaisesRegex(ValueError,"not contiguous"):
                    store.preview(100)


class DiskPreviewEntryTests(unittest.TestCase):
    def test_attached_store_opens_its_own_viewer(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from rainymine.foundation_ui import FoundationTools, QFileDialog
        window = SimpleNamespace(_engineering_tasks=[], link_disk=Mock(), _show_disk_preview=Mock())
        with patch.object(QFileDialog, "getOpenFileName", return_value=("actual.rmdb","")):
            FoundationTools.disk_attach(window)
        window.link_disk.assert_called_once_with("actual.rmdb")
        window._show_disk_preview.assert_called_once_with("actual.rmdb")
        window.link_disk.reset_mock()
        window._show_disk_preview.reset_mock()
        with patch.object(QFileDialog, "getOpenFileName", return_value=("","")):
            FoundationTools.disk_attach(window)
        window.link_disk.assert_not_called()
        window._show_disk_preview.assert_not_called()


if __name__ == "__main__":
    unittest.main()
