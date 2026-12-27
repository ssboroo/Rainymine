"""Reference parity and atomicity for the disk-backed contact model."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import numpy as np

from rainymine.disk_model import DiskModel
from rainymine.strata_disk import BatchIDW, create_strata_store
from rainymine.strata_model import build_strata
from tests.test_strata import fixture, recipe


class BatchEstimation(unittest.TestCase):
    def test_constant_percent_grades_are_exact_at_the_upper_bound(self):
        rng = np.random.default_rng(35)
        samples = [dict(grade=100., hole_id=str(i), xyz=xyz)
                   for i, xyz in enumerate(rng.normal(size=(12, 3)))]
        points = rng.normal(size=(100, 3))
        engine = BatchIDW(samples, dict(method="idw"))
        self.assertTrue(np.all(engine.predict(points) == 100))
        self.assertTrue(all(engine.est.predict(p)["grade"] == 100 for p in points))

    def test_search_rotation_caps_exact_hits_hole_limits_and_missing(self):
        rng = np.random.default_rng(1042)
        for size, maximum in ((1, 1), (16, 1), (120, 1), (120, 64)):
            samples = [dict(grade=float(rng.random()), hole_id=str(i % 8), xyz=xyz)
                       for i, xyz in enumerate(rng.uniform(-4, 4, (size, 3)))]
            settings = dict(method="idw", radii=[6, 4, 3], search_angles=[60, 25, 4],
                            neighbors=7, minimum=2 if size > 1 else 1,
                            max_per_hole=maximum, minimum_holes=2 if size > 1 else 1,
                            top_cut=.8, power=1.6)
            engine = BatchIDW(samples, settings)
            points = np.vstack([rng.uniform(-5, 5, (100, 3)), samples[0]["xyz"], [20, 20, 20]])
            expected = np.array([engine.est.predict(x)["grade"] for x in points], dtype=float)
            np.testing.assert_allclose(engine.predict(points), expected, equal_nan=True, atol=1e-12)

    def test_tie_at_k_and_heavily_capped_hole_match_scalar(self):
        samples = [dict(grade=i, hole_id="A" if i < 10 else "B", xyz=[(-1)**i*(i//2+1), 0, 0])
                   for i in range(12)]
        points = np.array([[0., 0, 0], [.45, 0, 0]])
        for k in (1, 2):
            engine = BatchIDW(samples, dict(method="idw", neighbors=k, minimum=k, max_per_hole=1))
            expected = [engine.est.predict(x)["grade"] for x in points]
            np.testing.assert_allclose(engine.predict(points), expected)


class StrataStore(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "Давхарга.rmdb"
        self.project = fixture()
        self.project.crs_code = "EPSG:32648"

    def test_regular_snapshot_matches_desktop_and_preserves_input(self):
        p, _ = build_strata(self.project, recipe())
        before = deepcopy(p)
        r = create_strata_store(p, self.path, [2, 2, 3])
        self.assertEqual(p, before)
        self.assertEqual((r["assigned"], r["estimated"]), (12, 12))
        with DiskModel(self.path) as db:
            rows = db.db.execute("SELECT domain, grade, density FROM blocks ORDER BY id").fetchall()
            for row, b in zip(rows, p.workspace["block_model"]["blocks"]):
                self.assertEqual(row[0], b["domain"])
                self.assertAlmostEqual(row[1], b["grade"])
                self.assertAlmostEqual(row[2], b["density"])
            self.assertEqual(db.meta["strata_snapshot"]["source_run"],
                             p.workspace["linked_strata"]["run_sha256"])
            self.assertAlmostEqual(db.totals()["tonnes"], 36000)
            with self.assertRaisesRegex(ValueError, "barriers"):
                db.estimate_idw([[0., 0., 0., 1.]])
            db.edit(0, 2, 3, "Edited")
            self.assertTrue(db.undo())
            self.assertEqual(db.totals()["tonnes"], 36000)
        with self.assertRaisesRegex(ValueError, "new"):
            create_strata_store(p, self.path, [1, 1, 1])
        with DiskModel(self.path) as db:
            self.assertEqual(db.count(), 12)

    def test_null_mass_and_geology_only(self):
        p, _ = build_strata(self.project, recipe(densities={"B": 3}))
        create_strata_store(p, self.path, [2, 2, 3])
        with DiskModel(self.path) as db:
            self.assertIsNone(db.totals()["estimated_tonnes"])
            self.assertIsNone(db.totals()["contained_metal_tonnes"])
            self.assertEqual(db.totals(5)["estimated_tonnes"], 12000)
        p, _ = build_strata(self.project, recipe(estimate=None, bounds=[-10, 0, 0, 20, 20, 30]))
        path = self.path.with_name("geology.rmdb")
        report = create_strata_store(p, path, [3, 2, 3])
        self.assertEqual((report["estimated"], report["assigned"], report["unsupported"]), (0, 12, 6))
        with DiskModel(path) as db:
            self.assertEqual(db.totals()["unestimated_blocks"], 18)
            self.assertEqual(db.db.execute("SELECT count(*) FROM blocks WHERE domain IS NULL").fetchone()[0], 6)

    def test_cancelled_after_first_chunk_and_concurrent_destination(self):
        p, _ = build_strata(self.project, recipe())
        observed = []
        with self.assertRaises(RuntimeError):
            create_strata_store(p, self.path, [30, 30, 30], cancel=lambda: bool(observed),
                                progress=lambda n, total: observed.append(n))
        self.assertEqual(observed, [8192])
        self.assertEqual(list(self.path.parent.iterdir()), [])
        with self.assertRaises(FileExistsError):
            create_strata_store(p, self.path, [2, 2, 3],
                                progress=lambda n, total: self.path.write_bytes(b"keep"))
        self.assertEqual(self.path.read_bytes(), b"keep")

    def test_crs_limits_and_method_checked_before_publish(self):
        p, _ = build_strata(self.project, recipe(estimate=dict(method="kriging")))
        with self.assertRaisesRegex(ValueError, "IDW"):
            create_strata_store(p, self.path, [2, 2, 2])
        with self.assertRaises(ValueError):
            create_strata_store(p, self.path, [1000]*3)
        self.project.crs_code = "EPSG:4326"
        p, _ = build_strata(self.project, recipe())
        with self.assertRaisesRegex(ValueError, "Projected"):
            create_strata_store(p, self.path, [2, 2, 2])
        self.assertFalse(self.path.exists())
