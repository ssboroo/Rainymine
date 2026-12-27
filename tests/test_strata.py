"""Analytic controls for linked contacts, estimation, solids and proposed traces."""
from copy import deepcopy
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from rainymine.core import Assay, Collar, Lithology, Project, Survey, load_project, save_project
from rainymine.geometry import mesh_report
from rainymine.strata import LoggedStrata
from rainymine.strata_analysis import predict_hole, validation_report
from rainymine.strata_model import build_strata, domain_report, sync_strata
from rainymine.strata_solids import build_solids
from rainymine.workflow import run_workflow


def fixture(x0=0, y0=0, slope=0, centre=True):
    p = Project(name="Stepped test", grade_unit="g/t")
    points = [(0, 0), (20, 0), (0, 20), (20, 20)]
    if centre:
        points.append((10, 10))
    for i, (x, y) in enumerate(points):
        name = f"H{i}"
        p.collars.append(Collar(name, x+x0, y+y0, 30+slope*x, 30))
        for index, (rock, value) in enumerate(zip(["A", "B", "C"], [0, 10, 1])):
            a = 10*index
            p.lithology.append(Lithology(name, a, a+10, rock))
            p.assays.append(Assay(name, a, a+10, value))
    return p.validate()


def recipe(**changes):
    base = dict(order=["A", "B", "C"], bounds=[0, 0, 0, 20, 20, 30], size=[10]*3,
                densities={"A": 2, "B": 3, "C": 4},
                estimate=dict(method="idw", minimum=2, minimum_holes=2, composite_length=10))
    return dict(base, **changes)


class Contacts(unittest.TestCase):
    def test_large_coordinates_sloping_planar_and_contact_tie(self):
        p = fixture(500000, 5300000, .25)
        stack = LoggedStrata(p, ["A", "B", "C"])
        x = 500006
        codes, _ = stack.classify([[x, 5300010, z] for z in (25, 21.5, 20, 11.5, 0)]
                                  + [[x, 5300021, 21.5]])
        self.assertEqual(codes.tolist(), [0, 1, 1, 2, 2, -1])
        self.assertEqual(len(stack.meshes), 2)
        p.lithology.reverse()
        self.assertEqual(LoggedStrata(p, stack.order).meshes, stack.meshes)

    def test_deviated_survey_contact_uses_measured_depth(self):
        p = fixture()
        p.surveys = [Survey("H0", 0, 90, -30), Survey("H0", 30, 90, -30)]
        stack = LoggedStrata(p, ["A", "B", "C"])
        self.assertTrue(np.allclose(stack.picks[0, 0][0][2], [5*math.sqrt(3), 0, 25]))
        self.assertTrue(np.allclose(stack.picks[0, 1][0][2], [10*math.sqrt(3), 0, 20]))

    def test_missing_and_nonadjacent_intervals_never_create_picks(self):
        p = fixture()
        p.lithology[0] = Lithology("H0", 0, 9.9, "A")
        p.lithology[3:6] = [Lithology("H1", 0, 10, "A"), Lithology("H1", 10, 30, "C")]
        stack = LoggedStrata(p, ["A", "B", "C"])
        self.assertEqual(stack.skipped, {"log_gaps": 1, "non_adjacent": 1})
        self.assertEqual(len(stack.picks[0, 0]), 3)
        self.assertEqual(len(stack.picks[0, 1]), 4)

    def test_repeated_coincident_collinear_and_insufficient_contacts_rejected(self):
        p = fixture()
        p.lithology[2] = Lithology("H0", 20, 30, "A")
        with self.assertRaisesRegex(ValueError, "repeated"):
            LoggedStrata(p, ["A", "B", "C"])
        p = fixture()
        p.collars[-1] = Collar("H4", 0, 0, 30, 30)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            LoggedStrata(p, ["A", "B", "C"])
        p.collars = [Collar(h.hole_id, i, 0, 30, 30) for i, h in enumerate(p.collars)]
        with self.assertRaisesRegex(ValueError, "collinear"):
            LoggedStrata(p, ["A", "B", "C"])
        with self.assertRaisesRegex(ValueError, "edge_limit"):
            LoggedStrata(fixture(), ["A", "B", "C"], max_edge=2)
        for order in (["A", "C"], ["A", "B", "B"], ["A", "B", "Z"]):
            with self.assertRaises(ValueError):
                LoggedStrata(fixture(), order)

    def test_crossings_are_flagged_and_solids_fail_closed(self):
        p = fixture()
        # Reverse the sequence at just one corner. The model must not silently
        # sort horizons and swap the identity of this rock.
        p.lithology[:3] = [Lithology("H0", i*10, i*10+10, code) for i, code in enumerate("CBA")]
        result, report = build_strata(p, recipe(size=[2, 2, 10], estimate=None))
        self.assertGreater(report["status_counts"]["crossed_contacts"], 0)
        for b in result.workspace["block_model"]["blocks"]:
            if b["status"] == "crossed_contacts":
                self.assertIsNone(b["grade"])
                self.assertIsNone(b["domain"])
        with self.assertRaisesRegex(ValueError, "crossing"):
            build_solids(result)

    def test_holdouts_keep_unpredicted_hull_points(self):
        result, _ = build_strata(fixture(slope=.25), recipe())
        summary, rows, logs = validation_report(result)
        self.assertEqual(len(rows), 10)
        self.assertEqual(len(logs), 15)
        self.assertTrue(all(row["status"] == "match" for row in logs))
        for row in summary:
            self.assertEqual((row["tested"], row["predicted"], row["missing"]), (5, 1, 4))
            self.assertAlmostEqual(row["rmse_m"], 0)


class Models(unittest.TestCase):
    def test_nn_idw_kriging_do_not_smear_across_contacts(self):
        for method in ("nearest", "idw", "kriging"):
            p = fixture()
            result, report = build_strata(p, recipe(estimate=dict(
                method=method, composite_length=10, minimum=3, minimum_holes=2)))
            self.assertEqual(report["composites"], 15)
            self.assertEqual(result.workspace["block_model"]["classification"].split()[0], "UNCLASSIFIED")
            for b in result.workspace["block_model"]["blocks"]:
                self.assertAlmostEqual(b["grade"], {"A": 0, "B": 10, "C": 1}[b["domain"]])
                self.assertGreaterEqual(b["distinct_holes"], 2)
                if method == "kriging":
                    self.assertGreaterEqual(b["variance"], 0)
            self.assertEqual(p.workspace, {})

    def test_no_partial_or_mixed_assay_leakage(self):
        p = fixture()
        p.assays = [Assay("H0", 0, 9, 1), Assay("H1", 2, 18, 100),
                    Assay("H2", 20, 30, 0)]
        result, report = build_strata(p, recipe(estimate={"method": "nearest", "minimum": 1,
                                                        "composite_length": 10}))
        self.assertEqual(report["skipped"], {"unlogged_or_mixed_assays": 1, "partial_bins": 1})
        self.assertEqual(report["composites"], 1)
        for b in result.workspace["block_model"]["blocks"]:
            if b["domain"] == "C":
                self.assertEqual(b["grade"], 0)
            else:
                self.assertIsNone(b["grade"])
                self.assertEqual(b["status"], "no_domain_samples")

    def test_fault_barrier_and_unsupported_gap(self):
        p = fixture(centre=False)
        q = fixture(x0=30, centre=False)
        p.collars.extend(Collar("R"+h.hole_id, h.x, h.y, h.z+3, 30) for h in q.collars)
        p.lithology.extend(Lithology("R"+r.hole_id, r.from_m, r.to_m, r.rock) for r in q.lithology)
        p.assays.extend(Assay("R"+a.hole_id, a.from_m, a.to_m, a.grade+100) for a in q.assays)
        p.workspace["faults"] = [dict(name="F1", point=[25, 0, 0], normal=[1, 0, 0])]
        result, report = build_strata(p, recipe(bounds=[0, 0, 0, 50, 20, 30]))
        self.assertEqual(report["status_counts"]["outside_support"], 6)
        for b in result.workspace["block_model"]["blocks"]:
            if b["x"] == 25:
                self.assertIsNone(b["grade"])
            else:
                self.assertEqual(b["fault_zone"], int(b["x"] > 25))
                self.assertAlmostEqual(b["grade"], {"A": 0, "B": 10, "C": 1}[b["domain"]]
                                       + (100 if b["x"] > 25 else 0))
        self.assertEqual(len(build_solids(result)[1]), 6)
        p.workspace["faults"][0]["normal"] = [1, 0, .01]
        with self.assertRaisesRegex(ValueError, "vertical"):
            build_strata(p, recipe())

    def test_adaptive_volume_nulls_mass_and_cutoff(self):
        result, _ = build_strata(fixture(), recipe(size=[20, 20, 20], levels=2))
        model = result.workspace["block_model"]
        self.assertEqual(len(model["blocks"]), 9)
        self.assertEqual(len(set(b["block_id"] for b in model["blocks"])), 9)
        rows = domain_report(model, 9, [0, 5])
        self.assertEqual(sum(r["total_volume_m3"] for r in rows if r["cutoff"] == 0), 12000)
        self.assertEqual(sum(r["tonnes"] for r in rows if r["cutoff"] == 0), 36000)
        self.assertEqual(sum(r["tonnes"] for r in rows if r["cutoff"] == 5), 12000)
        self.assertAlmostEqual(next(r["mean_grade"] for r in rows if r["cutoff"] == 5 and r["domain"] == "B"), 10)
        self.assertTrue(all(r["mean_grade"] is None for r in rows if not r["tonnes"]))

    def test_closed_mesh_balance_on_sloping_units_large_origin(self):
        p = fixture(500000, 5300000, .25)
        result, _ = build_strata(p, recipe(bounds=[500000, 5300000, 0, 500020, 5300020, 30]))
        solid, rows = build_solids(result)
        self.assertEqual(len(solid.workspace["meshes"]), 5)
        for mesh, row, reference in zip(solid.workspace["meshes"][2:], rows, [3000, 4000, 5000]):
            self.assertTrue(mesh_report(mesh)["closed_oriented_topology"])
            self.assertAlmostEqual(row["solid_m3"], reference, places=5)
            self.assertAlmostEqual(row["common_support_m3"], 12000)
        again, _ = build_solids(solid)
        self.assertEqual(len(again.workspace["meshes"]), 5)
        self.assertEqual(len(result.workspace["meshes"]), 2)

    def test_roundtrip_edit_and_rebuild_preserves_independent_layers(self):
        recipe1 = recipe()
        p, _ = build_strata(fixture(), recipe1)
        p, _ = build_solids(p)
        ws = p.workspace
        ws["meshes"].append(dict(name="User", vertices=[[0, 0, 0], [0, 1, 0], [1, 0, 0]], faces=[[0, 1, 2]]))
        ws["layer_styles"] = {"mesh_1": {"opacity": .4}, "mesh_5": {"opacity": .7}}
        ws["schedule"] = {"old": True}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"stack.rmine"
            save_project(path, p)
            loaded = load_project(path)
        sync_strata(loaded)
        link = loaded.workspace["linked_strata"]
        self.assertEqual(link["state"], "current")
        self.assertEqual(link["recipe"], recipe1)
        loaded.assays[0] = Assay("H0", 0, 10, 12)
        sync_strata(loaded)
        self.assertEqual(link["state"], "inputs_changed")
        self.assertNotIn("block_model", loaded.workspace)
        self.assertNotIn("schedule", loaded.workspace)
        self.assertEqual(loaded.workspace["meshes"], ws["meshes"][-1:])
        self.assertEqual(loaded.workspace["layer_styles"], {"mesh_0": {"opacity": .7}})
        rebuilt, _ = build_strata(loaded, link["recipe"])
        self.assertNotEqual(rebuilt.workspace["linked_strata"]["run_sha256"], link["run_sha256"])
        self.assertEqual(len(rebuilt.workspace["meshes"]), 3)

    def test_geology_only_and_replaced_model(self):
        p, _ = build_strata(fixture(), recipe(estimate=None))
        p.assays = []
        sync_strata(p)
        self.assertEqual(p.workspace["linked_strata"]["state"], "current")
        p.workspace["block_model"] = other = {"blocks": []}
        p.lithology = []
        sync_strata(p)
        self.assertIs(p.workspace["block_model"], other)

    def test_workflow_cancel_and_atomic_validation(self):
        p = fixture()
        before = deepcopy(p)
        flow = dict(version=1, steps=[dict(tool="logged_strata", params=recipe())])
        result, log = run_workflow(p, flow)
        self.assertEqual(log[0]["result"]["blocks"], 12)
        self.assertEqual(result.workspace["linked_strata"]["recipe"], recipe())
        with self.assertRaises(RuntimeError):
            build_strata(p, recipe(), cancel=lambda: True)
        with self.assertRaises(RuntimeError):
            build_solids(result, cancel=lambda: True)
        for invalid in [recipe(densities={"A": -1}), recipe(densities={"D": 5}),
                        recipe(estimate={"method": "other"}), recipe(levels=3),
                        recipe(size=[.001]*3), recipe(estimate={"method": "idw", "minimum": 2.8})]:
            with self.assertRaises(ValueError):
                build_strata(p, invalid)
        with patch("rainymine.core.MAX_FILE", 150):
            with self.assertRaisesRegex(ValueError, "32 MB"):
                build_strata(p, recipe())
        self.assertEqual(p, before)


class Plans(unittest.TestCase):
    def test_vertical_and_oblique_intercepts_independent_of_grid_size(self):
        p, _ = build_strata(fixture(), recipe(size=[13, 17, 19]))
        rows = predict_hole(p, Collar("P", 10, 10, 35, 40))
        self.assertEqual([r["predicted_rock"] for r in rows], [None, "A", "B", "C", None])
        np.testing.assert_allclose([r["from_m"] for r in rows], [0, 5, 15, 25, 35])
        p, _ = build_strata(fixture(slope=.25), recipe())
        rows = predict_hole(p, Collar("Q", 1, 10, 30, 22, 90, -60))
        self.assertEqual([r["predicted_rock"] for r in rows], ["A", "B", "C"])
        self.assertAlmostEqual(rows[0]["to_m"], 9.75 / (math.sqrt(3)/2 + .125))
        self.assertAlmostEqual(sum(r["downhole_m"] for r in rows), 22)
        self.assertEqual(len(p.collars), 5)

    def test_plan_enters_missing_support_and_leaves_grid(self):
        p, _ = build_strata(fixture(), recipe(bounds=[-5, 0, 0, 25, 20, 30]))
        rows = predict_hole(p, Collar("Q", -5, 10, 15, 32, 90, 0))
        self.assertEqual([r["status"] for r in rows],
                         ["outside_support", "predicted", "outside_support", "outside_grid"])
        np.testing.assert_allclose([r["downhole_m"] for r in rows], [5, 20, 5, 2])
        p.surveys.append(Survey("H1", 0, 90, -45))
        with self.assertRaisesRegex(ValueError, "Rebuild"):
            predict_hole(p, Collar("P", 10, 10, 30, 30))
