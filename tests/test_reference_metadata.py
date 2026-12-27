"""Declared reference CRS and grade units must agree before matching centres."""
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from pyproj import CRS
from rainymine.benchmark import compare_reference, compare_block_geometry, write_comparison_report
from rainymine.core import Project, save_project


class ReferenceMetadataTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / "reference.csv"
        self.model = {"blocks": [
            dict(x=500005, y=5300005, z=95, dx=10, dy=10, dz=10, grade=1, density=2),
            dict(x=500015, y=5300005, z=95, dx=10, dy=10, dz=10, grade=3, density=2),
        ]}
        self.fields = ["x", "y", "z", "dx", "dy", "dz", "grade", "density"]

    def write(self, declarations, fields=("crs", "grade_unit")):
        with self.path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(self.fields + list(fields))
            for b, declaration in zip(self.model["blocks"], declarations):
                writer.writerow([b[k] for k in self.fields] + list(declaration))

    def reports(self, crs="EPSG:32648", unit="%"):
        return [compare_reference(self.model, self.path, grade_unit=unit, model_crs=crs),
                compare_block_geometry(self.model, self.path, [90, 0, 0],
                                       model_crs=crs, grade_unit=unit)]

    def reject(self, regex, crs="EPSG:32648", unit="%"):
        # Neither comparator may reach coordinate matching on inconsistent metadata.
        for call in (lambda: compare_reference(self.model, self.path, grade_unit=unit, model_crs=crs),
                     lambda: compare_block_geometry(self.model, self.path, [90, 0, 0],
                                                    model_crs=crs, grade_unit=unit)):
            with patch("rainymine.benchmark._unique_centre_matches") as match:
                with self.assertRaisesRegex(ValueError, regex):
                    call()
                match.assert_not_called()

    def test_matching_declarations_and_equivalent_wkt(self):
        for declaration in ("EPSG:32648", CRS.from_epsg(32648).to_wkt()):
            self.write([(declaration, "%")] * 2)
            for report in self.reports():
                self.assertTrue(report["numerical_pass"])
                self.assertEqual(report["reference_metadata"]["status"], "matched_declared")
                self.assertFalse(report["independent_review_verified"])

    def test_wrong_crs_despite_identical_numeric_coordinates(self):
        self.write([("EPSG:32649", "%")] * 2)
        self.reject("CRS must match")

    def test_wrong_grade_unit_despite_identical_numeric_grades(self):
        self.write([("EPSG:32648", "ppm")] * 2)
        self.reject("grade unit must match")

    def test_no_implicit_conversion_even_for_equal_mass_fractions(self):
        self.write([("EPSG:32648", "g/t")] * 2)
        self.reject("grade unit must match", unit="ppm")

    def test_incomplete_declarations(self):
        for fields, value in ((("crs",), "EPSG:32648"), (("grade_unit",), "%")):
            self.write([(value,)] * 2, fields)
            self.reject("requires both")
        for pair, message in ((("", "%"), "explicitly declared"), (("EPSG:32648", ""), "grade unit")):
            self.write([pair] * 2)
            self.reject(message)

    def test_inconsistent_rows(self):
        for second in (("EPSG:32649", "%"), ("EPSG:32648", "g/t"), ("", "%")):
            self.write([("EPSG:32648", "%"), second])
            self.reject("consistent on every row")

    def test_invalid_or_unknown_project_crs(self):
        self.write([("EPSG:32648", "%")] * 2)
        self.reject("explicitly declared", crs="")
        self.reject("Invalid reference or project CRS", crs="not a CRS")
        self.write([("EPSG:999999", "%")] * 2)
        self.reject("Invalid reference or project CRS")

    def test_nonmetre_or_compound_crs_rejected(self):
        for crs in ("EPSG:4326", "EPSG:2263", "EPSG:32648+5773"):
            self.write([(crs, "%")] * 2)
            self.reject("2D projected metre CRS", crs=crs)

    def test_legacy_csv_is_unverified_and_html_warns(self):
        self.write([(), ()], fields=())
        reports = self.reports()
        for report in reports:
            self.assertTrue(report["numerical_pass"])
            self.assertEqual(report["reference_metadata"]["status"], "unverified")
            self.assertFalse(report["independent_review_verified"])
        output = self.path.with_suffix(".html")
        write_comparison_report(output, reports[0])
        self.assertIn("Жишиг CRS ба агуулгын нэгж баталгаажаагүй", output.read_text(encoding="utf-8"))

    def test_crs_parsing_does_not_scale_with_row_count(self):
        self.write([("EPSG:32648", "%")] * 2)
        with patch("pyproj.CRS.from_user_input", wraps=CRS.from_user_input) as parse:
            compare_reference(self.model, self.path, grade_unit="%", model_crs="EPSG:32648")
        # Each comparison checks the declarations once, independent of row count.
        baseline = parse.call_count
        count = 1000
        self.model["blocks"] = [dict(self.model["blocks"][0], x=500005+i*10) for i in range(count)]
        self.write([("EPSG:32648", "%")] * count)
        with patch("pyproj.CRS.from_user_input", wraps=CRS.from_user_input) as parse:
            report = compare_reference(self.model, self.path, grade_unit="%", model_crs="EPSG:32648")
        self.assertEqual(parse.call_count, baseline)
        self.assertTrue(report["numerical_pass"])
        self.assertEqual(report["model_count"], count)

    def test_cli_reports_match_and_rejects_mismatch(self):
        project = Project(crs_code="EPSG:32648", grade_unit="%")
        project.workspace["block_model"] = self.model
        project_path = self.path.with_suffix(".rmine")
        save_project(project_path, project)
        script = Path(__file__).resolve().parents[1] / "scripts" / "compare_reference.py"
        cmd = [sys.executable, str(script), str(project_path), str(self.path)]
        self.write([("EPSG:32648", "%")] * 2)
        good = subprocess.run(cmd, capture_output=True, encoding="utf-8", env=os.environ.copy() | {"PYTHONIOENCODING": "utf-8"})
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertEqual(json.loads(good.stdout)["reference_metadata"]["status"], "matched_declared")
        self.write([("EPSG:32649", "%")] * 2)
        bad = subprocess.run(cmd, capture_output=True, encoding="utf-8", env=os.environ.copy() | {"PYTHONIOENCODING": "utf-8"})
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("Reference CRS must match", bad.stderr)
        self.assertEqual(bad.stdout, "")
