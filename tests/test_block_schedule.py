"""Analytic scheduling controls plus the bundled drill-to-plan workflow."""
from copy import deepcopy
import math
from pathlib import Path
import tempfile
import unittest

from rainymine.advanced_estimation import blend_schedule
from rainymine.block_csv import read_block_csv, KEYS
from rainymine.block_schedule import capacity_plan, reconcile, vertical_links
from rainymine.core import save_project, load_project, Project
from rainymine.estimation import make_blocks
from rainymine.planning import tasks_from_blocks, economic_tasks, optimize_schedule
from rainymine.strata_model import sync_strata
from rainymine.workflow import run_workflow, training_project


def control_grid():
    return dict(size=[2, 2, 2], grid_origin=[0, 0, 0], blocks=[
        dict(x=1, y=1, z=1, dx=2, dy=2, dz=2, i=0, j=0, k=0, density=3, grade=2),
        dict(x=.5, y=1, z=3, dx=1, dy=2, dz=2, i=0, j=0, k=1, density=2, grade=None),
        dict(x=1.5, y=1, z=3, dx=1, dy=2, dz=2, i=0, j=0, k=1, grade=0),
        dict(x=1, y=1, z=7, dx=2, dy=2, dz=2, i=0, j=0, k=3, density=1, grade=.1)])


class BlockScheduleTests(unittest.TestCase):
    def test_horizontal_rotation_clipped_boundary_and_separate_columns(self):
        angles = [37, 0, 0]
        bounds = [500000, 5300000, 0, 500003, 5300002, 3]
        model = dict(bounds=bounds, grid_angles=angles, size=[2, 2, 2],
                     blocks=make_blocks(bounds, [2, 2, 2], grid_angles=angles))
        tasks = tasks_from_blocks(model, 2, 1)
        self.assertEqual([t["predecessors"] for t in tasks], [["2"], ["3"], [], []])
        self.assertEqual([t["tonnes"] for t in tasks], [16, 8, 8, 4])
        for angles in ([75, 1, 0], [90, 0, 5]):
            with self.assertRaises(ValueError):
                vertical_links(dict(model, grid_angles=angles))

    def test_freeform_csv_join_split_gap_and_edge_only_contact(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "блок.csv"
            path.write_text("x,y,z,dx,dy,dz,grade\n1,1,1,2,2,2,2\n"
                            ".5,1,3,1,2,2,NULL\n1.5,1,3,1,2,2,0\n1,1,7,2,2,2,0.1\n")
            model, _ = read_block_csv(path, {k:k for k in KEYS}, "EPSG:32648", "%",
                                      geometry=dict(origin=[0]*3, parent_size=[2]*3, angles=[90,0,0]))
        self.assertEqual(vertical_links(model), [["1", "2"], ["3"], ["3"], []])
        model["blocks"].pop(1)
        self.assertEqual(vertical_links(model), [["1", "2"], ["2"], []])

    def test_shuffled_order_partial_cover_and_missing_grades(self):
        m = control_grid()
        m["blocks"].reverse()
        plan = capacity_plan(m, "%", density=1, cutoff=1, mining=24, processing=24, periods=3)
        self.assertFalse(plan["unscheduled"])
        self.assertEqual(plan["fallback_blocks"], 1)
        self.assertEqual([r["mined_t"] for r in plan["period_balance"]], [8, 12, 24])
        self.assertEqual(plan["period_balance"][1]["unestimated_t"], 8)
        self.assertEqual(plan["period_balance"][1]["below_cutoff_t"], 4)
        self.assertIsNone(plan["period_balance"][1]["feed_grade"])
        self.assertAlmostEqual(plan["period_balance"][2]["contained_metal_t"], .48)

    def test_unknown_grade_has_no_revenue_but_incurs_cost(self):
        m = control_grid()
        tasks = economic_tasks(m, 1, 1, "%", 10000, 1, 2, .9, 2)
        self.assertIsNone(tasks[1]["grade"])
        self.assertEqual(tasks[1]["value"], -24)
        self.assertEqual(tasks[0]["value"], 24*(180-5))
        opt = optimize_schedule(tasks, 24, 24, 3)
        blend = blend_schedule(tasks, 24, 24, 3, 1, 3)
        for result in (opt, blend):
            reconcile(result, tasks, "%", m, 3, 24, 24)
            self.assertEqual(len(result["rows"]), 4)
            self.assertEqual(result["period_balance"][1]["unestimated_t"], 8)
            self.assertEqual(result["period_balance"][2]["feed_grade"], 2)
        self.assertTrue(blend["feasibility_audit"]["passed"])

    def test_incomplete_plan_and_changed_solver_rows(self):
        m = control_grid()
        tasks = tasks_from_blocks(m, 1, 1)
        plan = capacity_plan(m, "%", density=1, cutoff=1, mining=20, processing=24, periods=5)
        self.assertEqual(plan["unscheduled_t"], 24)
        self.assertEqual(plan["unscheduled"][0]["reason"], "capacity_per_task")
        for updates in ({"period":1}, {"tonnes":8.5}, {"period":7}):
            broken = deepcopy(plan)
            broken["rows"][-1].update(updates)
            with self.assertRaises(ValueError):
                reconcile(broken, tasks, "%", m, 5, 20, 24)

    def test_invalid_geometry_units_and_attributes_fail_closed(self):
        for changes in ({"density":0}, {"grade":math.nan}, {"dx":-1},
                        {"i":1}, {"k":-1}, {"dz":3}, {"grade":-1}, {"x":math.inf}):
            m = control_grid()
            m["blocks"][0].update(changes)
            with self.assertRaises(ValueError):
                tasks_from_blocks(m, 2, 1)
        m = control_grid()
        m["blocks"][2]["x"] = .6
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            tasks_from_blocks(m, 2, 1)
        with self.assertRaises(ValueError):
            capacity_plan(control_grid(), "%", density=2, cutoff=.1, mining=50, processing=40, periods=True)

    def test_training_project_roundtrip_and_invalidation(self):
        candidate = training_project()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Туршилтын төсөл.rmine"
            save_project(path, candidate)
            restored = load_project(path)
        plan = restored.workspace["schedule"]
        self.assertEqual(len(plan["rows"]), 40)
        self.assertEqual(sum(r["mined_t"] for r in plan["period_balance"]), 38000)
        self.assertEqual(sum(r["feed_t"] for r in plan["period_balance"]), 12000)
        self.assertAlmostEqual(sum(r["contained_metal_t"] for r in plan["period_balance"]), .12)
        self.assertEqual(plan["model_run_sha256"], restored.workspace["block_model"]["run_sha256"])
        self.assertFalse(plan["engineering_review"])
        restored.assays.pop()
        sync_strata(restored)
        self.assertNotIn("schedule", restored.workspace)

    def test_replay_errors_do_not_modify_input(self):
        m = control_grid()
        project = Project()
        project.workspace["block_model"] = m
        before = deepcopy(project)
        with self.assertRaises(RuntimeError):
            capacity_plan(m, "%", density=1, cutoff=1, mining=20, processing=24, periods=5, cancel=lambda:True)
        with self.assertRaises(ValueError):
            run_workflow(project, {"version":1, "steps":[{"tool":"capacity_schedule","params":{"periods":2}}]})
        self.assertEqual(project, before)

    def test_density_grade_and_unit_changes_retire_active_plan(self):
        from rainymine.block_schedule import sync_schedules
        sample = training_project()
        for field, value in (("grade", 13), ("density", 20), ("x", 5)):
            edited = deepcopy(sample)
            edited.workspace["block_model"]["blocks"][1][field] = value
            sync_schedules(edited)
            self.assertNotIn("schedule", edited.workspace)
        sync_schedules(sample)
        self.assertIn("schedule", sample.workspace)
        sample.grade_unit = "ppm"
        sync_schedules(sample)
        self.assertNotIn("schedule", sample.workspace)
