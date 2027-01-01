"""Point-support fold controls. Run as a module for the synthetic timing check."""
import math
from pathlib import Path
from statistics import median
import tempfile
from time import perf_counter
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from rainymine.core import Assay, Collar, Project, load_project, save_project
from rainymine.estimation import cross_validate


FAULT = dict(name='F', point=[0, 0, 0], normal=[1, 0, 0])
PARAMS = dict(method='kriging', minimum=1, neighbors=4, range_m=2, faults=[FAULT])


def sample(hole, x, grade):
    return dict(hole_id=hole, xyz=[x, 0, 0], grade=grade)


class FoldTests(unittest.TestCase):
    def test_cap_and_zone_apply_to_observed_and_training_mean(self):
        points = [sample('A', -2, 100), sample('B', -1, 10), sample('C', 1, 2), sample('D', 2, 2)]
        result = cross_validate(points, dict(PARAMS, top_cut=10))
        self.assertEqual(result['predicted'], 4)
        self.assertEqual(result['rmse'], 0)
        self.assertEqual(result['baseline_rmse'], 0)
        self.assertEqual(result['raw_rmse'], 45)
        self.assertEqual(points[0]['grade'], 100)
        self.assertEqual(result['rows'][0]['raw_grade'], 100)
        self.assertEqual(result['rows'][0]['observed'], 10)
        self.assertEqual([r['baseline_grade'] for r in result['rows']], [10, 10, 2, 2])
        self.assertFalse(result['independent_geologist_review'])

    def test_whole_hole_excluded_and_unsupported_zone_retained(self):
        points = [sample('A', -3, 100), sample('A', -2, 90), sample('B', -1, 4), sample('C', 1, 60)]
        result = cross_validate(points, PARAMS)
        self.assertEqual((result['predicted'], result['unestimated']), (3, 1))
        for r in result['rows'][:2]:
            self.assertEqual((r['training_holes'], r['estimated'], r['baseline_grade']), (1, 4, 4))
        self.assertEqual(result['rows'][2]['baseline_grade'], 95)
        empty = next(z for z in result['by_fault_zone'] if not z['predicted'])
        self.assertEqual((empty['attempted'], empty['unestimated'], empty['standardized_n']), (1, 1, 0))
        for key in ('bias', 'rmse', 'baseline_rmse', 'rms_standardized'):
            self.assertIsNone(empty[key])

    def test_spherical_one_neighbor_standardized_error(self):
        result = cross_validate([sample('A', 1, 2), sample('B', 2, 6)], PARAMS)
        # At half range, gamma = 0.6875. Ordinary kriging variance is 2 * gamma.
        se = math.sqrt(1.375)
        self.assertAlmostEqual(result['rows'][0]['kriging_se'], se)
        self.assertAlmostEqual(result['rows'][0]['standardized_error'], 4/se)
        zone, = result['by_fault_zone']
        self.assertEqual(zone['standardized_n'], 2)
        self.assertAlmostEqual(zone['mean_standardized'], 0)
        self.assertAlmostEqual(zone['rms_standardized'], 4/se)

    def test_sample_mode_keeps_other_samples_and_no_fake_variance(self):
        points = [sample('A', 1, 2), sample('A', 2, 6)]
        result = cross_validate(points, dict(method='nearest', minimum=1), mode='sample')
        self.assertEqual(result['rmse'], 4)
        self.assertEqual(result['baseline_rmse'], 4)
        self.assertEqual(result['standardized_n'], 0)
        self.assertIsNone(result['rows'][0]['standardized_error'])
        self.assertIsNone(result['rms_standardized'])

    def test_missing_hole_cannot_disable_exclusion(self):
        for invalid in (None, '  '):
            with self.assertRaisesRegex(ValueError, 'hole_id'):
                cross_validate([sample(invalid, 1, 2), sample(invalid, 2, 6)], PARAMS)

    def test_workbench_tables_and_saved_project(self):
        from rainymine.workbench import Workbench
        project = Project(collars=[Collar(h, x, 0, 0, 5) for h, x in zip('ABC', (-2, -1, 1))],
                          assays=[Assay(h, 0, 5, g) for h, g in zip('ABC', (12, 10, 2))])
        params = dict(PARAMS, composite_length=5, minimum_coverage=1, top_cut=10)
        ui = SimpleNamespace(project=project, estimator_params=lambda: params, guard=lambda run: run(),
                             launch_task=lambda title, work, apply, **kw: apply(work(None, None)),
                             commit=Mock(), chart=Mock(), show_rows=Mock())
        with patch('rainymine.workbench.QMessageBox.information'):
            Workbench.cross_validation(ui)
        saved = ui.commit.call_args.args[0]
        result = saved.workspace['cross_validation']
        self.assertEqual([c.args[1] for c in ui.show_rows.call_args_list],
                         [result['by_fault_zone'], result['rows']])
        self.assertEqual(result['unestimated'], 1)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'zones.rmine'
            save_project(path, saved)
            self.assertEqual(load_project(path).workspace['cross_validation'], result)


if __name__ == '__main__':
    points = [sample(str(i), i-5000, 2 if i < 5000 else 8) for i in range(10000)]
    times = []
    for _ in range(3):
        start = perf_counter()
        report = cross_validate(points, dict(PARAMS, radii=[3, 3, 3]))
        times.append(perf_counter()-start)
        if (report['predicted'] != 1000 or report['baseline_rmse'] != 0
                or len(report['by_fault_zone']) != 2 or report['rmse'] > 1e-10):
            raise AssertionError('Unexpected fault holdout result')
    print('10000 samples, 1000 targets, 2 zones, median seconds:', median(times))
