"""Inspection of linked surfaces and straight planned holes in world metres."""
from collections import defaultdict
import math

import numpy as np

from .core import Project, direction
from .strata import LoggedStrata, check_cancel
from .strata_model import UNSUPPORTED, source_id


def current_stack(project, cancel=None):
    link = project.workspace.get("linked_strata") or {}
    if (link.get("state") != "current" or
            link["run_sha256"] != project.workspace.get("block_model", {}).get("run_sha256") or
            source_id(project, bool(link["recipe"].get("estimate"))) != link["input_sha256"]):
        raise ValueError("Давхаргын загвараа шинэчилнэ үү. / Rebuild the linked strata model first.")
    recipe = link["recipe"]
    return LoggedStrata(project, recipe["order"], recipe.get("max_edge", 0), cancel)


def validation_report(project, cancel=None):
    stack = current_stack(project, cancel)
    contacts = stack.contact_validation(cancel)
    summary = []
    by_surface = defaultdict(list)
    for row in contacts:
        by_surface[row["fault_zone"], row["above"], row["below"]].append(row["error_m"])
    for (zone, top, bottom), errors in by_surface.items():
        valid = [e for e in errors if e is not None]
        n = len(valid)
        summary.append(dict(fault_zone=zone, above=top, below=bottom, tested=len(errors),
                            predicted=n, missing=len(errors)-n,
                            bias_m=sum(valid)/n if n else None,
                            mae_m=sum(map(abs, valid))/n if n else None,
                            rmse_m=math.sqrt(sum(x*x for x in valid)/n) if n else None))
    # A separate in-sample diagnostic. Test every logged interval midpoint
    # against the full model, including unassigned regions.
    matches = []
    for start in range(0, len(project.lithology), 4096):
        check_cancel(cancel)
        logs = project.lithology[start:start+4096]
        points = [stack.traces[r.hole_id].at((r.from_m+r.to_m)/2) for r in logs]
        codes, zones = stack.classify(points, cancel)
        for log, code, zone in zip(logs, codes, zones):
            predicted = stack.order[code] if code >= 0 else None
            status = UNSUPPORTED.get(code, "match" if log.rock == predicted else "mismatch")
            matches.append(dict(hole_id=log.hole_id, from_m=log.from_m, to_m=log.to_m,
                                fault_zone=int(zone), logged=log.rock, predicted=predicted,
                                status=status))
    return summary, contacts, matches


def _edge_intersections(surface, origin, vector):
    """MD at every projected TIN edge. Collinear travel changes at other edges."""
    faces = surface.tin.simplices[surface.valid]
    start = surface.points[faces, :2].reshape(-1, 2)
    edge = surface.points[np.roll(faces, 1, axis=1), :2].reshape(-1, 2) - start
    delta = start - origin[:2]

    def cross(a, b):
        return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]

    determinant = cross(vector[:2], edge)
    valid = np.abs(determinant) > 1e-14
    t = cross(delta[valid], vector[:2]) / determinant[valid]
    distance = cross(delta[valid], edge[valid]) / determinant[valid]
    return distance[(t >= -1e-9) & (t <= 1 + 1e-9)]


def _breaks(values, depth):
    inner = np.sort(np.asarray([x for x in values if 1e-7 < x < depth-1e-7]))
    if len(inner):
        inner = inner[np.r_[True, np.diff(inner) > 1e-7]]
    return np.r_[0., inner, depth]


def _linear_roots(a, b, y1, y2):
    """Linear zeros using interior quarter points to avoid edge tie ambiguity."""
    valid = np.isfinite(y1) & np.isfinite(y2) & (np.abs(y2-y1) > 1e-12)
    fraction = .25 - .5 * y1[valid] / (y2[valid]-y1[valid])
    inside = (fraction > 0) & (fraction < 1)
    return (a[valid] + fraction * (b[valid] - a[valid]))[inside]


def predict_hole(project, collar, cancel=None):
    """Partition a straight path at grid, fault, triangle and contact boundaries.

    Within a projected triangle every elevation varies linearly with measured
    depth. Intersect the path with the TINs directly, independent of cell size.
    """
    Project(collars=[collar]).validate()
    stack = current_stack(project, cancel)
    bounds = np.asarray(project.workspace["block_model"]["bounds"])
    origin = np.array([collar.x, collar.y, collar.z], dtype=float)
    vector = np.array(direction(collar.azimuth, collar.dip))
    vector[np.abs(vector) < 1e-14] = 0

    def at(depth):
        return origin + np.asarray(depth)[..., None] * vector

    candidates = []
    for axis in range(3):
        if vector[axis]:
            candidates.extend((bounds[axis::3]-origin[axis]) / vector[axis])
    for _, point, normal in stack.network.fields:
        slope = vector @ normal
        if abs(slope) > 1e-14:
            candidates.append(((point-origin) @ normal - 1e-9) / slope)
    for surfaces in stack.surfaces.values():
        for surface in surfaces:
            check_cancel(cancel)
            if np.any(vector[:2]):
                candidates.extend(_edge_intersections(surface, origin, vector))
    edges = _breaks(candidates, collar.depth)
    if len(edges) > 100_000:
        raise ValueError("Too many triangle intersections. Reduce planned depth.")
    zones = stack.network.classify(at((edges[1:]+edges[:-1])/2), cancel)
    for zone, surfaces in stack.surfaces.items():
        mask = zones == zone
        if not mask.any():
            continue
        a, b = edges[:-1][mask], edges[1:][mask]
        p, q = at(.75*a+.25*b), at(.25*a+.75*b)
        prev = None
        for surface in surfaces:
            check_cancel(cancel)
            z1, z2 = surface.height(p[:, :2]), surface.height(q[:, :2])
            candidates.extend(_linear_roots(a, b, z1-p[:, 2], z2-q[:, 2]))
            if prev is not None:
                candidates.extend(_linear_roots(a, b, prev[0]-z1, prev[1]-z2))
            prev = (z1, z2)

    edges = _breaks(candidates, collar.depth)
    centres = at((edges[1:]+edges[:-1])/2)
    ranks, zones = stack.classify(centres, cancel)
    outside = np.any((centres < bounds[:3]) | (centres > bounds[3:]), axis=1)
    intervals = []
    for i, (code, zone) in enumerate(zip(ranks, zones)):
        status = "outside_grid" if outside[i] else UNSUPPORTED.get(code, "predicted")
        domain = stack.order[code] if status == "predicted" else None
        key = (domain, int(zone), status)
        if intervals and intervals[-1][2] == key:
            intervals[-1][1] = float(edges[i+1])
        else:
            intervals.append([float(edges[i]), float(edges[i+1]), key])
    return [dict(hole_id=collar.hole_id, from_m=a, to_m=b, downhole_m=b-a,
                 predicted_rock=rock, fault_zone=zone, status=status,
                 **dict(zip(("from_x", "from_y", "from_z"), at(a).tolist())),
                 **dict(zip(("to_x", "to_y", "to_z"), at(b).tolist())),
                 azimuth=collar.azimuth, dip=collar.dip,
                 run_sha256=project.workspace["linked_strata"]["run_sha256"])
            for a, b, (rock, zone, status) in intervals]
