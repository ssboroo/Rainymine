"""Review a fixed estimation recipe within each logged lithology and fault region."""
import math

from .core import finite
from .estimation import Estimator, experimental_variogram
from .strata import check_cancel
from .strata_analysis import current_stack
from .strata_model import _samples


def mean(values):
    return math.fsum(values) / len(values) if values else None


def rms(values):
    return math.sqrt(mean([x*x for x in values])) if values else None


def grade_review(project, lag_width, lags, cancel=None):
    """Hold out each hole's grades, retaining the geometry and the fixed variogram."""
    finite(lag_width)
    if lag_width <= 0 or type(lags) is not int or not 1 <= lags <= 100:
        raise ValueError("Lag width > 0, 1–100 lags")
    stack = current_stack(project, cancel)
    params = project.workspace["linked_strata"]["recipe"].get("estimate")
    if not params:
        raise ValueError("Эхлээд агуулга тооцно уу. / Estimate grades first.")
    groups, skipped = _samples(project, stack, params.get("composite_length", 5), cancel)
    if sum(map(len, groups.values())) > 10000:
        raise ValueError("Maximum 10000 composites for the full hole holdout review")
    summaries, lags_table, checks = [], [], []
    for (rock, zone), rows in sorted(groups.items()):
        check_cancel(cancel)
        est = Estimator(rows, params)
        key = dict(domain=rock, fault_zone=zone)
        if len(rows) >= 2:
            capped = [dict(r, grade=float(g)) for r, g in zip(rows, est.values)]
            variogram = experimental_variogram(capped, lag_width, lags)
            for lag in variogram["rows"]:
                lags_table.append(dict(**key, **lag))
        errors, standardized = [], []
        for i, row in enumerate(rows):
            check_cancel(cancel)
            hold = est.predict(row["xyz"], exclude_hole=row["hole_id"])
            grade = hold["grade"]
            status = hold["status"]
            if grade is not None and (grade < 0 or (project.grade_unit == "%" and grade > 100)):
                grade, status = None, "outside_grade_range"
            observed = float(est.values[i])
            se = error = z = None
            if grade is not None:
                error = grade - observed
                errors.append(error)
                if hold["variance"] is not None:
                    se = math.sqrt(hold["variance"])
                    if se > 0:
                        z = error / se
                        standardized.append(z)
            checks.append(dict(**key, hole_id=row["hole_id"], from_m=row["from_m"], to_m=row["to_m"],
                               raw_grade=row["grade"], observed=observed, predicted=grade,
                               error=error, kriging_se=se, standardized_error=z,
                               training_holes=hold["distinct_holes"], status=status))
        summaries.append(dict(**key, method=est.method, holes=len({s["hole_id"] for s in rows}),
                              tested=len(rows), predicted=len(errors), missing=len(rows)-len(errors),
                              top_cut_count=est.capped_count, bias=mean(errors), rmse=rms(errors),
                              mae=mean(list(map(abs, errors))), standardized_n=len(standardized),
                              mean_standardized=mean(standardized), rms_standardized=rms(standardized),
                              within_1_96_se_fraction=mean([abs(z) <= 1.96 for z in standardized])))
    return dict(summary=summaries, lags=lags_table, checks=checks, skipped=skipped,
                lag_width=lag_width, lag_count=lags, grade_unit=project.grade_unit,
                run_sha256=project.workspace["linked_strata"]["run_sha256"],
                independent_review=False)
