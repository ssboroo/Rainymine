"""Stream a denser regular grid over a reviewed contact stack to a NEW .rmdb."""
from collections import Counter
import json
import math
import os
from pathlib import Path
import tempfile

import numpy as np

from .disk_model import DiskModel
from .estimation import Estimator
from .strata import check_cancel
from .strata_analysis import current_stack
from .strata_model import _samples


class BatchIDW:
    """Same neighbourhood and metre weights as the desktop IDW estimator.

    A capped hole may push the last usable sample beyond the query window.
    Resolve those rows, ties at the selection boundary and range-edge cases
    with the scalar reference estimator rather than dropping useful samples.
    """
    def __init__(self, samples, settings):
        if settings.get("method") != "idw":
            raise ValueError("Streaming requires IDW")
        self.est = Estimator(samples, settings)
        _, self.holes = np.unique([s["hole_id"] for s in samples], return_inverse=True)

    def predict(self, points, cancel=None):
        est = self.est
        count = len(est.samples)
        k = min(count, est.k)
        width = min(count, 2*k+1)
        ranks = list(range(1, width+1))
        grades = np.full(len(points), np.nan)
        for start in range(0, len(points), 2048):
            check_cancel(cancel)
            target = points[start:start+2048]
            local = ((target-est.origin) @ est.basis) / est.radii
            distance, ids = est.tree.query(local, k=ranks, distance_upper_bound=1+1e-12)
            valid = distance <= 1
            ids = np.minimum(ids, count-1)
            holes = self.holes[ids]
            # Stable hole grouping gives the within-hole rank in search order.
            if est.max_per_hole < k:
                by_hole = np.argsort(holes, axis=1, kind="stable")
                grouped = np.take_along_axis(holes, by_hole, axis=1)
                order = np.arange(width)
                first = np.zeros_like(grouped)
                first[:, 1:] = np.where(np.diff(grouped, axis=1) != 0, order[1:], 0)
                in_group = order - np.maximum.accumulate(first, axis=1)
                np.put_along_axis(first, by_hole, in_group, axis=1)
                valid &= first < est.max_per_hole

            selected = valid & (np.cumsum(valid, axis=1) <= k)
            n = selected.sum(axis=1)
            last = np.max(np.where(selected, np.arange(width), -1), axis=1)
            fallback = (np.abs(distance-1) <= 1e-12).any(axis=1)
            if count > width:
                fallback |= (distance[:, -1] <= 1) & ((n < k) | (last == width-1))
            if width > 1:
                # A tie can also change the effect of a per-hole cap.
                ties = np.isclose(distance[:, 1:], distance[:, :-1], atol=1e-13, rtol=1e-13)
                fallback |= (ties & (distance[:, 1:] <= 1) &
                             (np.arange(width-1) <= last[:, None]) &
                             (selected[:, 1:] != selected[:, :-1])).any(axis=1)
            unique = np.sort(np.where(selected, holes, -1), axis=1)
            distinct = (unique[:, 0] >= 0).astype(int) + (np.diff(unique, axis=1) > 0).sum(axis=1)
            enough = (n >= est.minimum) & (distinct >= est.minimum_holes)
            metres = np.linalg.norm(est.xyz[ids]-target[:, None, :], axis=2)
            metres[~selected] = np.inf
            nearest = np.min(metres, axis=1)
            exact = enough & (nearest < 1e-9)
            fallback |= exact
            ok = enough & ~fallback
            result = grades[start:start+len(target)]
            if ok.any():
                weights = (nearest[ok, None] / metres[ok]) ** est.power
                values = est.values[ids[ok]]
                mean = (weights * values).sum(axis=1) / weights.sum(axis=1)
                low = np.where(selected[ok], values, np.inf).min(axis=1)
                high = np.where(selected[ok], values, -np.inf).max(axis=1)
                result[ok] = np.clip(mean, low, high)
            for i in np.flatnonzero(fallback):
                check_cancel(cancel)
                value = est.predict(target[i])["grade"]
                if value is not None:
                    result[i] = value
        return grades


def create_strata_store(project, destination, counts, cancel=None, progress=None):
    """Stream a snapshot on the linked extent, leaving the active grid alone."""
    path = Path(destination)
    if path.suffix.lower() != ".rmdb" or path.exists():
        raise ValueError("Choose a new .rmdb file")
    if (len(counts) != 3 or any(type(n) is not int or n < 1 for n in counts)
            or math.prod(counts) > 10_000_000):
        raise ValueError("Expected three positive counts and at most 10 million cells")
    if not project.crs_code:
        raise ValueError("A projected metre CRS is required")
    stack = current_stack(project, cancel)
    link = project.workspace["linked_strata"]
    recipe = link["recipe"]
    bounds = recipe["bounds"]
    size = [(bounds[i+3] - bounds[i]) / counts[i] for i in range(3)]
    settings = recipe.get("estimate")
    if settings and settings.get("method") != "idw":
        raise ValueError("Rebuild using IDW or geology only for a large regular grid.")
    engines = {}
    if settings:
        samples, _ = _samples(project, stack, settings.get("composite_length", 5), cancel)
        engines = {key: BatchIDW(rows, settings) for key, rows in samples.items()}
    density = recipe.get("densities", {})
    total = math.prod(counts)
    assigned, estimated = 0, 0
    stats = Counter()
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".rainymine-strata-") as tmp:
        stage = Path(tmp) / "grid.rmdb"
        DiskModel.create(stage, bounds[:3], counts, size, project.crs_code,
                         project.grade_unit, cancel=cancel)
        with DiskModel(stage) as store:
            db = store.db
            for start in range(0, total, 8192):
                check_cancel(cancel)
                rows = db.execute("SELECT x,y,z FROM blocks WHERE id >= ? ORDER BY id LIMIT 8192",
                                  (start,)).fetchall()
                xyz = np.asarray(rows, float)
                codes, zones = stack.classify(xyz, cancel)
                values = np.full(len(rows), np.nan)
                # Negative ranks stay NULL, even if neighbouring samples exist.
                for code in np.unique(codes[codes >= 0]):
                    name = stack.order[code]
                    selected = codes == code
                    stats[name] += int(selected.sum())
                    for zone in np.unique(zones[selected]):
                        engine = engines.get((name, int(zone)))
                        if engine:
                            ids = selected & (zones == zone)
                            values[ids] = engine.predict(xyz[ids], cancel)
                if project.grade_unit == "%":
                    values[values > 100] = np.nan
                updates = []
                for i in np.flatnonzero(codes >= 0):
                    rock = stack.order[codes[i]]
                    value = float(values[i]) if np.isfinite(values[i]) else None
                    updates.append((rock, density.get(rock), value, start+int(i)))
                assigned += len(updates)
                estimated += int(np.isfinite(values).sum())
                db.executemany("UPDATE blocks SET domain=?,density=?,grade=? WHERE id=?", updates)
                if progress:
                    progress(start + len(rows), total)
            if not assigned:
                raise ValueError("No supported centres in the selected grid")
            frozen = dict(source_run=link["run_sha256"], input_sha256=link["input_sha256"],
                          source_recipe=recipe, support="regular cell centres, no sub-blocking",
                          assigned=assigned, estimated=estimated, domain_counts=dict(stats))
            store.meta["strata_snapshot"] = frozen
            db.execute("UPDATE metadata SET value=? WHERE key='model'",
                       (json.dumps(store.meta, allow_nan=False),))
            db.commit()
            if store.count() != total or db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("Incomplete strata store")
        check_cancel(cancel)
        # Publish only a completed snapshot. Refuse a racing destination on both OSes.
        if os.name == "nt":
            os.rename(stage, path)
        else:
            os.link(stage, path)
    return dict(path=str(path), blocks=total, assigned=assigned, estimated=estimated,
                unsupported=total-assigned, source_run=link["run_sha256"], classification="UNCLASSIFIED")
