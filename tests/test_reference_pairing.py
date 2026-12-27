"""Block geometry and grade comparisons must agree on the same physical pairs."""
import csv
from pathlib import Path
import tempfile
import unittest

from rainymine.benchmark import compare_block_geometry, compare_reference


class ReferencePairingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "control.csv"

    def reports(self, centres, inputs, tolerance=1.0):
        model = {"blocks": [dict(x=x, y=y, z=z, dx=1, dy=1, dz=1, grade=0)
                            for x, y, z in centres]}
        with self.path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["x", "y", "z", "dx", "dy", "dz", "grade"])
            for xyz in inputs:
                writer.writerow([*xyz, 1, 1, 1, 0])
        return (compare_block_geometry(model, self.path, [90, 0, 0], tolerance),
                compare_reference(model, self.path, tolerance))

    def test_shared_centre_rejects_both_claims_in_either_order(self):
        model = [(0, 0, 0), (5, 0, 0), (10, 0, 0)]
        inputs = [(0, 0, 0), (.5, 0, 0), (10, 0, 0)]
        for controls in (inputs, inputs[::-1]):
            for report in self.reports(model, controls):
                self.assertFalse(report["complete_coverage"])
                self.assertFalse(report["numerical_pass"])
                for centre, row in zip(controls, report["rows"]):
                    if centre[0] == 10:
                        self.assertEqual(row["model_index"], 2)
                        self.assertTrue(row["passed"])
                    else:
                        self.assertNotIn("model_index", row)
                        self.assertFalse(row["passed"])
                        self.assertEqual(row["status"], "ambiguous_or_missing_coordinate")

    def test_competing_rows_still_count_when_one_sees_two_blocks(self):
        for report in self.reports([(0,0,0), (0,0,1.5)], [(0,0,0), (0,0,.75)]):
            self.assertFalse(any(row["passed"] for row in report["rows"]))

    def test_single_block_exact_boundary_and_just_outside(self):
        for offset, expected in ((1., True), (1.00001, False)):
            for report in self.reports([(500000,5300000,20)], [(500000,5300000,20+offset)]):
                self.assertEqual(report["numerical_pass"], expected)
                self.assertEqual(report["complete_coverage"], expected)
                self.assertFalse(report["independent_review_verified"])

    def test_permuted_unique_centres_keep_original_model_indices(self):
        centres = [(0,0,0), (3,0,0), (0,3,0)]
        for report in self.reports(centres, centres[::-1]):
            self.assertTrue(report["numerical_pass"])
            self.assertEqual([row["model_index"] for row in report["rows"]], [2,1,0])

    def test_duplicate_model_centres_and_missing_reference_never_pair(self):
        for report in self.reports([(0,0,0), (0,0,0)], [(0,0,0), (3,0,0)]):
            self.assertFalse(any(row["passed"] for row in report["rows"]))

    def test_both_directions_agree_with_exhaustive_distance_checks(self):
        import numpy as np
        from rainymine.benchmark import _unique_centre_matches
        rng = np.random.default_rng(29)
        for _ in range(500):
            refs = rng.integers(-10, 11, (rng.integers(1, 50), 3))
            model = rng.integers(-10, 11, (rng.integers(1, 50), 3))
            radius = int(rng.integers(1, 9))
            squared = np.sum((refs[:, None, :] - model[None, :, :])**2, axis=2)
            pairs = squared <= radius**2
            expected = [None] * len(refs)
            for row, col in zip(*np.nonzero(pairs)):
                if pairs[row].sum() == 1 and pairs[:, col].sum() == 1:
                    expected[row] = int(col)
            self.assertEqual(_unique_centre_matches(refs, model, radius), expected)

    def test_full_desktop_limit_dense_and_unique_neighbourhoods(self):
        import numpy as np
        from rainymine.benchmark import _unique_centre_matches
        count = 50_000
        xyz = np.zeros((count, 3))
        xyz[:, 0] = np.arange(count) / 100_000
        self.assertEqual(_unique_centre_matches(xyz, xyz[::-1], 1.), [None] * count)
        self.assertEqual(_unique_centre_matches(xyz, xyz[::-1], 1e-6),
                         list(reversed(range(count))))
