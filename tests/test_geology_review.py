"""Synthetic controls for structural interpolation, validation, mine flow and recovery."""
import json
import math
from pathlib import Path
import tempfile
import unittest

import numpy as np

from rainymine.benchmark import compare_reference, discrepancy_preview
from rainymine.block_schedule import sync_schedules
from rainymine.core import Assay, Collar, Lithology, Project, load_project, save_project
from rainymine.estimation import experimental_variogram
from rainymine.implicit_domains import contact_surface, lithology_constraints, logged_surface, unfold
from rainymine.large_view import model_preview, pick_blocks_ray, preview_polydata
from rainymine.recovery import RecoveryStore
from rainymine.stockpile_plan import stockpile_plan
from rainymine.strata_model import build_strata
from rainymine.strata_review import grade_review
from rainymine.update_check import release_notice, MAX_BYTES
from rainymine.workflow import run_workflow
from tests.test_strata import fixture, recipe


class StructuralTests(unittest.TestCase):
    def test_contact_controls_only_at_shared_target_boundaries(self):
        p = Project(collars=[Collar("D", 0, 0, 21, 21)], lithology=[
            Lithology("D", a, b, v) for a,b,v in [
                (0, 5, "Host"), (5, 6, "Vein"), (6, 10, "Host"),
                (11, 15, "Vein"), (15, 16, "Host"), (16, 20, "Other")]])
        def picks():
            return sorted(round(r["z"], 6) for r in lithology_constraints(
                p, "Vein", 10, contacts=True) if r["value"] == 0)
        self.assertEqual(picks(), [6, 15, 16])
        p.workspace["faults"] = [dict(name="F", point=[0,0,15], normal=[0,0,1])]
        self.assertEqual(picks(), [6, 16])

    def test_folded_contact_exact_profile_in_mine_coordinates(self):
        origin = np.array([500000., 5300000., 0])
        fold = dict(amplitude=2, wavelength=20, azimuth=90, phase=0)
        controls = []
        for x in (0,5,10,15,20):
            for y in (0,20):
                for v in (-3,0,3):
                    xyz = origin + [x, y, 10+2*math.sin(x*math.pi/10)+v]
                    self.assertAlmostEqual(unfold(xyz,origin,fold)[2], 10+v)
                    controls.append(dict(zip("xyz", xyz), value=v))
        bounds = [*origin, *(origin+20)]
        mesh, report = contact_surface(controls, bounds, fold=fold, resolution=21)
        self.assertEqual(report["fold"], fold)
        self.assertFalse(report["geological_review"])
        # Marching tetrahedra interpolate the field along grid edges.
        grid = np.arange(21)
        profile = 10 + 2*np.sin(grid*math.pi/10)
        for point in mesh["vertices"]:
            expected = np.interp(point[0]-origin[0], grid, profile)
            self.assertAlmostEqual(point[2], expected, places=4)
            self.assertLess(abs(unfold(point,origin,fold)[2]-10), .025)
        with self.assertRaises(ValueError):
            contact_surface(controls, bounds, fold=dict(fold, wavelength=0))

    def test_radius_trims_extrapolation_and_cancel(self):
        p = fixture()
        opts = dict(kernel="linear", resolution=17, support_m=14)
        mesh, result = logged_surface(p, "B", [0,0,0,50,20,30], **opts)
        self.assertEqual(result["contact_count"], 10)
        self.assertLess(max(v[0] for v in mesh["vertices"]), 35)
        self.assertLess(result["fault_zone_counts"][0]["supported_nodes"], 17**3)
        with self.assertRaises(RuntimeError):
            logged_surface(p, "B", recipe()["bounds"], cancel=lambda:True, **opts)

    def test_kriging_holds_out_entire_hole_with_capped_observations(self):
        p = fixture()
        p.assays[1] = Assay("H0", 10, 20, 100)
        params = dict(method="kriging", minimum=3, minimum_holes=2, composite_length=5,
                      top_cut=15, variogram_ranges=[40,30,10], variogram_angles=[90,0,0])
        linked, _ = build_strata(p, recipe(estimate=params))
        review = grade_review(linked, 5, 10)
        held = [r for r in review["checks"] if r["domain"]=="B" and r["hole_id"]=="H0"]
        self.assertEqual(len(held), 2)
        for row in held:
            self.assertEqual(row["observed"], 15)
            self.assertEqual(row["raw_grade"], 100)
            self.assertAlmostEqual(row["predicted"], 10)
            self.assertAlmostEqual(row["standardized_error"], -5/row["kriging_se"])
            self.assertEqual(row["training_holes"], 4)
        self.assertEqual(sum(r["pairs"] for r in review["lags"]), 3*45)
        self.assertFalse(review["independent_review"])
        with self.assertRaises(RuntimeError):
            grade_review(linked, 1, 10, cancel=lambda:True)

    def test_holdout_insufficient_holes_not_zero(self):
        linked,_ = build_strata(fixture(), recipe(estimate=dict(method="idw",minimum_holes=5)))
        report = grade_review(linked, 5, 10)
        for group in report["summary"]:
            self.assertEqual(group["missing"],group["tested"])
            self.assertIsNone(group["rmse"])
            self.assertIsNone(group["within_1_96_se_fraction"])
        with self.assertRaises(ValueError):
            grade_review(linked, 5, 101)
        linked.assays.pop()
        with self.assertRaises(ValueError):
            grade_review(linked, 5, 10)

    def test_pair_sampling_includes_late_holes(self):
        rows = [dict(grade=float(i>=900), xyz=[i,0,0]) for i in range(1000)]
        result = experimental_variogram(rows, 1001, 1)
        self.assertEqual(result["pair_count"],250000)
        self.assertAlmostEqual(result["rows"][0]["semivariance"], .09, delta=.003)
        self.assertEqual(result,experimental_variogram(rows,1001,1))


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"ref.csv"

    def test_grade_weighting_null_mass_and_preview_ids(self):
        self.path.write_text("x,y,z,grade,dx,dy,dz,density,domain\n"
                             "1,0,0,1,1,1,1,2,A\n2,0,0,3,1,1,1,6,A\n"
                             "3,0,0,,1,1,1,4,B\n4,0,0,7,1,1,1,2,C\n")
        blocks = [dict(x=i,y=0,z=0,dx=1,dy=1,dz=1,grade=g,density=d,domain=r)
                  for i,g,d,r in [(1,1,2,"A"), (2,2,6,"A"), (3,0,4,"B"),
                                  (4,7,None,"D"), (5,2,1,"E")]]
        result = compare_reference({"blocks":blocks},self.path,grade_unit="%")
        domains = {r["domain"]:r for r in result["domain_balance"]}
        self.assertAlmostEqual(domains["A"]["reference_mean_grade"],2.5)
        self.assertAlmostEqual(domains["A"]["delta_mean_grade"],-.75)
        self.assertIsNone(domains["B"]["reference_mean_grade"])
        self.assertEqual(domains["B"]["model_mean_grade"],0)
        self.assertEqual(domains["C"]["delta_tonnes"],-2)
        self.assertIsNone(domains["D"]["model_estimated_tonnes"])
        payload = discrepancy_preview({"blocks":blocks},result)
        self.assertEqual(dict(zip(payload["source_index"],payload["grade"])),{1:0,2:2,3:3,4:4})
        self.assertEqual(preview_polydata(payload)[0].GetNumberOfPoints(),4)
        self.assertFalse(result["numerical_pass"])
        self.assertFalse(result["independent_review_verified"])

    def test_both_claimants_ambiguous_and_missing_reference_has_xyz(self):
        self.path.write_text("x,y,z,grade\n1,2,3,0\n1.001,2,3,0\n")
        model = dict(blocks=[dict(x=1,y=2,z=3,grade=0)])
        result = compare_reference(model,self.path)
        self.assertEqual(result["unmatched_model_indices"], [0])
        self.assertTrue(all(not row["passed"] and row["y"]==2 for row in result["rows"]))
        self.assertEqual(result["domain_balance"],[])
        with self.assertRaises(RuntimeError):
            compare_reference(model,self.path,cancel=lambda: True)

    def test_snapshot_keeps_mine_coordinates_null_and_pick(self):
        project,_ = build_strata(fixture(), recipe(estimate=None))
        payload = model_preview(project.workspace["block_model"], "g/t")
        self.assertTrue(np.isnan(payload["grade"]).all())
        picked = pick_blocks_ray([5,5,100],[0,0,-1],payload)
        np.testing.assert_allclose(payload["xyz"][picked["position"]], [5,5,25])
        self.assertEqual(picked["position"],picked["source_index"])


def scenario(**changes):
    params = dict(density=2.7,cutoff=5,mining=20000,processing=5000,periods=6,
                  haul=20000,storage=14000,reclaim=4000,price=100000, recovery=.9,
                  mining_cost=2,milling_cost=3,haul_cost=.5,discount=.1)
    return dict(params,**changes)


class MineAndStorageTests(unittest.TestCase):
    def test_reclaim_balance_cash_and_reopening(self):
        project,_ = build_strata(fixture(),recipe())
        result, _ = run_workflow(project, dict(version=1,steps=[dict(tool="stockpile_plan",params=scenario())]))
        plan = result.workspace["stockpile_plan"]
        periods = plan["period_balance"]
        self.assertAlmostEqual(sum(r["mined_t"] for r in periods),36000)
        self.assertAlmostEqual(sum(r["feed_t"] for r in periods),12000)
        self.assertAlmostEqual(sum(r["hauled_t"] for r in periods),48000)
        self.assertAlmostEqual(sum(r["recovered_metal_t"] for r in periods), .108)
        self.assertTrue(plan["all_ore_processed"])
        self.assertAlmostEqual(plan["metal_balance_error_t"], 0)
        self.assertAlmostEqual(plan["tonnage_balance_error"], 0)
        self.assertAlmostEqual(sum(r["cash_flow"] for r in periods), 10800-72000-36000-24000)
        self.assertAlmostEqual(plan["discounted_operating_cash_flow"],
                               sum(r["cash_flow"]/(1.1**r["period"]) for r in periods))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"test.rmine"
            save_project(path, result)
            reopened = load_project(path)
            self.assertEqual(reopened.workspace["stockpile_plan"],plan)
            reopened.workspace["block_model"]["blocks"][0]["density"] = 1
            sync_schedules(reopened)
            self.assertNotIn("stockpile_plan",reopened.workspace)
        self.assertNotIn("stockpile_plan",project.workspace)

    def test_fleet_and_storage_limits_are_binding(self):
        project,_ = build_strata(fixture(), recipe())
        model = project.workspace["block_model"]
        plan = stockpile_plan(model,"g/t",**scenario(haul=12000, periods=2))
        self.assertEqual(plan["closing_t"],12000)
        self.assertFalse(plan["all_ore_processed"])
        self.assertTrue(all(r["hauled_t"]<=12000 for r in plan["period_balance"]))
        with self.assertRaisesRegex(ValueError,"stockpile"):
            stockpile_plan(model,"g/t",**scenario(storage=8000))
        with self.assertRaises(ValueError):
            stockpile_plan(model,"g/t",**scenario(recovery=1.1))

    def test_two_generation_recovery_keeps_last_valid_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = RecoveryStore(tmp, "first")
            a.write(Project(name="Older"))
            a.write(Project(name="Newer"))
            b = RecoveryStore(tmp, "next")
            self.assertEqual({v["name"] for v in b.candidates()}, {"Older","Newer"})
            self.assertFalse(a.candidates())
            a.path.write_bytes(b"{")
            self.assertEqual([v["name"] for v in b.candidates()],["Older"])
            a.write(Project(name="Restored"))
            self.assertEqual(a.read(a.previous)[0].name, "Older")
            a.clear()
            self.assertFalse(b.candidates())

    def test_release_check_ignores_preview_and_remote_links(self):
        def inspect(tag, **kw):
            data = dict(tag_name=tag, draft=False, prerelease=False, html_url="https://example.invalid")
            return release_notice(json.dumps(dict(data,**kw)).encode(),"1.2.3-rc.1")
        self.assertEqual(inspect("v1.2.3"),"v1.2.3")
        self.assertEqual(inspect("v1.10.0"),"v1.10.0")
        self.assertIsNone(inspect("1.2.2"))
        self.assertIsNone(inspect("1.4.0",draft=True))
        self.assertIsNone(inspect("1.3.0",prerelease=True))
        with self.assertRaises(ValueError):
            inspect("v1.2.4/other")
        with self.assertRaises(ValueError):
            release_notice(b"x"*(MAX_BYTES+1))


class DesignQuantityTests(unittest.TestCase):
    def test_polygonal_pit_bench_and_zero_berm(self):
        from rainymine.planning import pit_benches
        from rainymine.geometry import mesh_report
        mesh, strings, report = pit_benches([0,0],10,0,10,2,45,0,8)
        self.assertEqual(len(strings),3)
        self.assertEqual(mesh_report(mesh)["degenerate_faces"], 0)
        self.assertEqual(len(report["bench_quantities"]), 2)
        self.assertAlmostEqual(report["excavation_m3"], 8*math.sin(math.pi/4)/2*20*(100+300+900)/3)
        self.assertFalse(report["engineering_review"])

    def test_inclined_drive_matches_mesh_volume_and_ramp_segments(self):
        from rainymine.planning import underground_drive
        from rainymine.mine_design import spiral_ramp
        from rainymine.geometry import mesh_report
        mesh, report = underground_drive([0,0,0],[30,40,10],5,4)
        self.assertAlmostEqual(report["excavation_m3"], 1000)
        self.assertAlmostEqual(abs(mesh_report(mesh)["signed_volume_m3"]),1000)
        self.assertAlmostEqual(report["gradient_percent"],20)
        ramp,line,r = spiral_ramp([500000,5300000], 0,30,30,8,10,2,2)
        self.assertEqual(r["segments"],len(line["points"])-1)
        self.assertAlmostEqual(r["max_segment_gradient_percent"],10,places=5)
        self.assertGreater(r["rise_per_full_turn_m_min"],18)
        self.assertFalse(r["pit_wall_collision_checked"])

    def test_pit_optimizes_variable_mass_with_explicit_fallback(self):
        from rainymine.optimization import economic_pit, nested_pits
        model = {"blocks":[dict(x=i,y=0,z=0,i=i,j=0,k=0,dx=1,dy=1,dz=1,
                                grade=g,density=d) for i,(g,d) in enumerate([(10,4),(4,None)])]}
        result = economic_pit(model,1,1,1,2,1)
        self.assertEqual(result["mined_tonnes"],5)
        self.assertEqual(result["fallback_blocks"],1)
        self.assertAlmostEqual(result["mean_feed_grade"],8.8)
        self.assertEqual(result["net_value"],29)
        scenario = nested_pits(model,1,1,1,2,1,rf_start=1,rf_end=1)["scenarios"][0]
        self.assertEqual(scenario["base_price_net_value"],29)
        model["blocks"][0]["density"] = 0
        with self.assertRaises(ValueError):
            economic_pit(model,1,1,1,2,1)


class BundledWorkflowTests(unittest.TestCase):
    def test_replay_matches_shipped_mine_project_and_usable_holdouts(self):
        folder = Path(__file__).resolve().parents[1] / "examples" / "advanced"
        workflow = json.loads((folder/"kriging-stockpile.json").read_text(encoding="utf-8"))
        source = load_project(folder/"strata.rmine")
        project,_ = run_workflow(source, workflow)
        saved = load_project(folder/"kriging-stockpile.rmine")
        for p in (project,saved):
            self.assertEqual(len(p.workspace["block_model"]["blocks"]),40)
            report = grade_review(p, 5, 10)
            self.assertEqual(sum(r["predicted"] for r in report["summary"]),15)
            plan = p.workspace["stockpile_plan"]
            self.assertTrue(plan["all_ore_processed"])
            self.assertAlmostEqual(sum(r["mined_t"] for r in plan["period_balance"]),38000)
            self.assertAlmostEqual(sum(r["feed_t"] for r in plan["period_balance"]),12000)
            self.assertAlmostEqual(sum(r["recovered_metal_t"] for r in plan["period_balance"]),.108)
            self.assertAlmostEqual(plan["closing_t"],0)
