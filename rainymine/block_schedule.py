"""Mine each physical leaf once. All dimensions are local, centres are world XYZ."""
from collections import defaultdict
import math

import numpy as np

from .core import finite
from .spatial import model_basis


def _edges(values, tol):
    # Collapse noise from the world → grid transform. Do not chain near ties.
    indices = {}
    edge = -math.inf
    index = -1
    for value in sorted(set(values)):
        if value - edge > tol:
            edge = value
            index += 1
        indices[value] = index
    return indices, index


def vertical_links(model, cancel=None):
    """Sweep each parent XY column downwards on its exact footprint partition.

    Track the most recent overlying leaf on *every* exposed rectangle. A gap in
    a sparse model never erases overburden. No inferred slope or dilution.
    """
    blocks = model["blocks"]
    if not 1 <= len(blocks) <= 50_000:
        raise ValueError("Expected 1–50,000 desktop blocks")
    basis = model_basis(model)
    if not np.allclose(basis[:, 2], (0, 0, 1), atol=1e-10, rtol=0):
        raise ValueError("Scheduling needs vertical grid Z (zero dip and roll)")
    xyz = [[b.get(a) for a in "xyz"] for b in blocks]
    dims = [[b.get(a) for a in ("dx", "dy", "dz")] for b in blocks]
    ijk = [[b.get(a) for a in "ijk"] for b in blocks]
    for point, lengths, indices in zip(xyz, dims, ijk):
        finite(*point, *lengths)
        if min(lengths) <= 0 or any(type(v) is not int or not 0 <= v < 2**31 for v in indices):
            raise ValueError("Invalid block size or grid index")
    # Legacy, regular models may only carry a block list.
    size = model.get("size", dims[0])
    origin = model.get("grid_origin", model.get("bounds", [])[:3])
    if not len(origin):
        origin = np.asarray(xyz[0]) - basis @ ((np.asarray(ijk[0]) + .5) * size)
    if len(origin) != 3 or len(size) != 3:
        raise ValueError("Invalid grid geometry")
    finite(*origin, *size)
    if min(size) <= 0:
        raise ValueError("Invalid parent size")
    centre = ((np.asarray(xyz) - origin) @ basis) / size
    half = np.asarray(dims) / size / 2
    low, high = centre - half, centre + half
    tol = 1e-7
    if (not np.isfinite(centre).all() or np.any(low < np.asarray(ijk) - tol)
            or np.any(high > np.asarray(ijk) + 1 + tol) or np.any(high - low <= tol)):
        raise ValueError("Block outside its parent or below geometry tolerance")
    columns = defaultdict(list)
    for i, (x, y, _) in enumerate(ijk):
        columns[x, y].append(i)
    parents = [[] for b in blocks]
    cost = links = 0
    full_width = (np.abs(half[:, :2] - .5) <= tol/2).all(axis=1)
    for column in columns.values():
        if cancel and cancel():
            raise RuntimeError("Schedule cancelled")
        if len(column) == 1:
            continue
        if all(full_width[i] for i in column):
            ordered = sorted(column, key=lambda i: -high[i, 2])
            for top, bottom in zip(ordered, ordered[1:]):
                if low[top, 2] < high[bottom, 2] - tol:
                    raise ValueError("Overlapping blocks")
                parents[bottom] = [str(top)]
            continue
        x, nx = _edges((a[i, 0] for i in column for a in (low, high)), tol)
        y, ny = _edges((a[i, 1] for i in column for a in (low, high)), tol)
        if nx * ny > 1_000_000:
            raise ValueError("Too many distinct leaf edges in one column")
        above = np.full((nx, ny), -1, dtype=np.int32)
        for i in sorted(column, key=lambda i: -high[i, 2]):
            area = above[x[low[i, 0]]:x[high[i, 0]], y[low[i, 1]]:y[high[i, 1]]]
            cost += area.size
            if not area.size or cost > 10_000_000:
                raise ValueError("Footprint below tolerance or partition too complex")
            for j in np.unique(area):
                if j >= 0:
                    if low[j, 2] < high[i, 2] - tol:
                        raise ValueError("Overlapping blocks")
                    parents[i].append(str(j))
            links += len(parents[i])
            if links > 250_000:
                raise ValueError("Too many scheduling dependencies")
            area[:] = i
    return parents


def block_tasks(model, density, cutoff, cancel=None):
    finite(density, cutoff)
    if density <= 0 or cutoff < 0:
        raise ValueError("Density must be positive and cutoff non-negative")
    tasks = []
    links = vertical_links(model, cancel)
    for i, b in enumerate(model["blocks"]):
        fallback = b.get("density") is None
        rho = density if fallback else b["density"]
        grade = b.get("grade")
        finite(rho)
        if grade is not None:
            finite(grade)
        if rho <= 0 or (grade is not None and grade < 0):
            raise ValueError("Invalid block density or grade")
        tonnes = b["dx"] * b["dy"] * b["dz"] * rho
        finite(tonnes)
        ore = grade is not None and grade >= cutoff
        tasks.append(dict(id=str(i), block_id=b.get("block_id", str(i)), grade=grade,
                          density_t_m3=rho, fallback_density=fallback, tonnes=tonnes,
                          process_tonnes=tonnes if ore else 0., value=tonnes*grade if ore else 0.,
                          predecessors=links[i]))
    return tasks


def plan_source(model, unit):
    import hashlib
    import json
    digest = hashlib.sha256()
    keys = ("grid_angles", "grid_origin", "bounds", "size", "run_sha256")
    fields = ("block_id", "x", "y", "z", "dx", "dy", "dz", "i", "j", "k", "grade", "density")
    digest.update(json.dumps([unit, *(model.get(k) for k in keys)], allow_nan=False).encode())
    for block in model["blocks"]:
        digest.update(json.dumps([block.get(k) for k in fields], allow_nan=False).encode())
    return digest.hexdigest()


def sync_schedules(project):
    """Drop only active schedules with a changed source. Keep legacy documents."""
    ws = project.workspace
    current = None
    for key in ("schedule", "optimization", "joint_blend_schedule", "stockpile_plan"):
        plan = ws.get(key)
        if not isinstance(plan, dict) or "plan_source" not in plan:
            continue
        if current is None and ws.get("block_model"):
            current = plan_source(ws["block_model"], project.grade_unit)
        if current != plan["plan_source"]:
            ws.pop(key)


def reconcile(report, tasks, unit, model, periods, mining, processing):
    """Rebuild period totals and verify actual output independently of solver rows."""
    if unit not in ("%", "ppm", "g/t"):
        raise ValueError("Unknown grade unit")
    factor = .01 if unit == "%" else 1e-6
    if any(t["grade"] is not None and t["grade"]*factor > 1 for t in tasks):
        raise ValueError("Grade exceeds 100% metal")
    source = {t["id"]: t for t in tasks}
    assignment = {}
    groups = defaultdict(list)
    for row in report["rows"]:
        key, p = row["id"], row["period"]
        if (key in assignment or key not in source or type(p) is not int or not 1 <= p <= periods
                or any(row.get(field) != value for field, value in source[key].items())):
            raise ValueError("Duplicate or changed schedule row")
        assignment[key] = p
        groups[p].append(source[key])
    for key, p in assignment.items():
        if any(assignment.get(other, p) >= p for other in source[key]["predecessors"]):
            raise ValueError("Schedule violates vertical precedence")
    totals = []
    for p in range(1, periods+1):
        rows = groups[p]
        mined = math.fsum(t["tonnes"] for t in rows)
        feed = math.fsum(t["process_tonnes"] for t in rows)
        unknown = math.fsum(t["tonnes"] for t in rows if t["grade"] is None)
        mass = math.fsum(t["process_tonnes"] * t["grade"] for t in rows if t["process_tonnes"])
        below = math.fsum(t["tonnes"] for t in rows if t["grade"] is not None and not t["process_tonnes"])
        if (mined > mining + 1e-6 or feed > processing + 1e-6
                or not math.isclose(mined, feed + unknown + below, abs_tol=1e-6)):
            raise ValueError("Period capacity or mass balance violation")
        totals.append(dict(period=p, mined_t=mined, feed_t=feed, below_cutoff_t=below,
                           unestimated_t=unknown, feed_grade=mass/feed if feed else None,
                           grade_unit=unit, contained_metal_t=mass*factor))
    report.update(plan_source=plan_source(model, unit), period_balance=totals, grade_unit=unit, model_run_sha256=model.get("run_sha256")
                  or model.get("import_report", {}).get("sha256"),
                  fallback_blocks=sum(t["fallback_density"] for t in tasks),
                  unscheduled_t=math.fsum(t["tonnes"] for k, t in source.items() if k not in assignment),
                  vertical_precedence_checked=True, engineering_review=False)
    return report


def capacity_plan(model, unit, *, density, cutoff, mining, processing, periods, cancel=None):
    from .planning import schedule
    tasks = block_tasks(model, density, cutoff, cancel)
    report = schedule(tasks, mining, processing, periods, cancel=cancel)
    report.update(fallback_density_t_m3=density, cutoff=cutoff)
    return reconcile(report, tasks, unit, model, periods, mining, processing)
