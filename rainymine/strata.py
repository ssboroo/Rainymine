"""Logged contacts and fault-separated, piecewise linear elevation surfaces.

One height per XY and contact in each fault region. All surfaces must support
a column. Missing data and conflicts are never filled by a nearest rock.
"""
from collections import Counter, defaultdict
from itertools import pairwise
import math

import numpy as np
from scipy.spatial import Delaunay, QhullError

from .core import Trajectory, finite
from .fault_network import FaultNetwork


def check_cancel(cancel):
    if cancel and cancel():
        raise RuntimeError("Stratigraphy cancelled")


def group_logs(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row.hole_id].append(row)
    for group in groups.values():
        group.sort(key=lambda r: r.from_m)
    return groups


def traces(project):
    surveys = defaultdict(list)
    for station in project.surveys:
        surveys[station.hole_id].append(station)
    return {h.hole_id: Trajectory(h, surveys[h.hole_id]) for h in project.collars}


class Horizon:
    """Local XY coordinates keep barycentric calculations stable in mine grids."""

    def __init__(self, points, max_edge):
        self.points = np.asarray(points, dtype=float)
        self.origin = self.points[0, :2]
        xy = self.points[:, :2] - self.origin
        if len(np.unique(xy, axis=0)) != len(xy):
            raise ValueError("Duplicate XY on a contact. Check coincident or repeated holes.")
        self.tin = Delaunay(xy)
        faces = self.tin.simplices
        if len(np.unique(faces)) != len(xy) or not np.isfinite(self.tin.transform).all():
            raise ValueError("Unstable contact triangles. Check clustered or collinear picks.")
        self.valid = np.ones(len(faces), dtype=bool)
        if max_edge:
            edges = xy[faces] - xy[np.roll(faces, 1, axis=1)]
            self.valid = np.max(np.linalg.norm(edges, axis=2), axis=1) <= max_edge
        self.elevations = self.points[faces, 2]

    def height(self, xy):
        local = xy - self.origin
        simplex = self.tin.find_simplex(local, tol=1e-10)
        result = np.full(len(xy), np.nan)
        ok = (simplex >= 0) & self.valid[simplex]
        indices = simplex[ok]
        transform = self.tin.transform[indices]
        uv = np.einsum("ijk,ik->ij", transform[:, :2], local[ok] - transform[:, 2])
        heights = self.elevations[indices]
        result[ok] = heights[:, 2] + np.sum(uv * (heights[:, :2] - heights[:, 2:]), axis=1)
        return result

    def mesh(self, name, index, zone):
        return dict(name=name, role="logged_contact", horizon=index, fault_zone=zone,
                    vertices=self.points.tolist(), faces=self.tin.simplices[self.valid].tolist())


class LoggedStrata:
    """Order is explicit, from the top down. The lower unit owns the contact."""

    def __init__(self, project, order, max_edge=0, cancel=None):
        check_cancel(cancel)
        project.validate()
        finite(max_edge)
        if max_edge < 0:
            raise ValueError("Maximum triangle edge must be non-negative")
        if (not isinstance(order, list) or not 2 <= len(order) <= 32
                or any(not isinstance(code, str) for code in order)
                or len(set(order)) != len(order)
                or set(order) != {row.rock for row in project.lithology}):
            raise ValueError("Order must list all 2–32 rock codes exactly once, top to bottom.")
        self.order = list(order)
        self.logs = group_logs(project.lithology)
        self.traces = traces(project)
        faults = project.workspace.get("faults", [])
        self.network = FaultNetwork(faults)
        # Only vertical planes give the same convex zone at every elevation.
        if any(field[0] != "plane" or field[2][2] != 0 for field in self.network.fields):
            raise ValueError("Surface stacks support vertical plane barriers only.")
        self.max_edge = max_edge
        self.picks = defaultdict(list)
        self.surfaces = {}
        self.meshes = []
        self.diagnostics = []
        self.skipped = Counter()
        self._contacts(cancel)
        self._fit(cancel)

    def _contacts(self, cancel):
        rank = {name: i for i, name in enumerate(self.order)}
        for hole, logs in sorted(self.logs.items()):
            check_cancel(cancel)
            seen = set()
            for a, b in pairwise(logs):
                if a.to_m != b.from_m:
                    self.skipped["log_gaps"] += 1
                    continue
                i, j = sorted([rank[a.rock], rank[b.rock]])
                if i == j:
                    continue
                if j != i + 1:
                    self.skipped["non_adjacent"] += 1
                    continue
                xyz = self.traces[hole].at(a.to_m)
                zone = self.network.zone(xyz)
                if (zone, i) in seen:
                    raise ValueError(f"{hole}: repeated {self.order[i]} / {self.order[j]} contact")
                seen.add((zone, i))
                self.picks[zone, i].append((hole, a.to_m, xyz))

    def _fit(self, cancel):
        for zone in sorted({key[0] for key in self.picks}):
            stack = []
            for index, (above, below) in enumerate(pairwise(self.order)):
                check_cancel(cancel)
                rows = self.picks.get((zone, index), [])
                diag = dict(fault_zone=zone, above=above, below=below, picks=len(rows),
                            triangles=0, status="insufficient_picks")
                self.diagnostics.append(diag)
                if len(rows) < 3:
                    continue
                try:
                    surface = Horizon([r[2] for r in rows], self.max_edge)
                except QhullError:
                    diag["status"] = "collinear"
                    continue
                diag["triangles"] = int(surface.valid.sum())
                if not diag["triangles"]:
                    diag["status"] = "edge_limit"
                    continue
                diag["status"] = "ok"
                stack.append(surface)
                name = f"{above} / {below} · F{zone}"
                self.meshes.append(dict(surface.mesh(name, index, zone), above=above, below=below))
            if len(stack) == len(self.order) - 1:
                self.surfaces[zone] = stack
        if not self.surfaces:
            missing = next((f"{d['above']} / {d['below']} (F{d['fault_zone']}, {d['status']})"
                            for d in self.diagnostics if d["status"] != "ok"), "no adjacent contacts")
            raise ValueError(f"{missing}. Need ≥3 non-collinear picks per contact in one fault zone.")

    def classify(self, xyz, cancel=None):
        """Return rank (−1 outside support, −2 crossing) and fault zone."""
        xyz = np.asarray(xyz, dtype=float)
        if xyz.ndim != 2 or xyz.shape[1] != 3 or not np.isfinite(xyz).all():
            raise ValueError("Finite XYZ required")
        zones = self.network.classify(xyz, cancel)
        codes = np.full(len(xyz), -1, dtype=int)
        for zone in np.unique(zones):
            stack = self.surfaces.get(zone)
            if not stack:
                continue
            indices = np.flatnonzero(zones == zone)
            for start in range(0, len(indices), 4096):
                check_cancel(cancel)
                ids = indices[start:start+4096]
                z = np.column_stack([s.height(xyz[ids, :2]) for s in stack])
                supported = np.isfinite(z).all(axis=1)
                crossing = (np.diff(z, axis=1) >= -1e-8).any(axis=1)
                rank = (xyz[ids, 2:3] <= z + 1e-8).sum(axis=1)
                codes[ids] = np.where(supported, np.where(crossing, -2, rank), -1)
        return codes, zones

    def contact_validation(self, cancel=None, limit=250):
        """Leave an entire hole out of its boundary fit, including hull failures."""
        groups = sorted(self.picks.items())
        rows = []
        # Systematic sampling avoids a bias towards
        # the first names when an input exceeds the interactive diagnostic cap.
        total = sum(len(picks) for _, picks in groups)
        stride = max(1, math.ceil(total / limit))
        offset = 0
        for (zone, index), picks in groups:
            for i in range((-offset) % stride, len(picks), stride):
                check_cancel(cancel)
                hole, depth, point = picks[i]
                rest = [r[2] for r in picks if r[0] != hole]
                predicted = None
                if len(rest) >= 3:
                    try:
                        model = Horizon(rest, self.max_edge)
                        value = model.height(np.asarray([point[:2]]))[0]
                        if math.isfinite(value):
                            predicted = float(value)
                    except QhullError:
                        pass
                rows.append(dict(hole_id=hole, fault_zone=zone, above=self.order[index],
                                 below=self.order[index+1], depth_m=depth, x=point[0], y=point[1],
                                 logged_z=point[2], predicted_z=predicted,
                                 error_m=None if predicted is None else predicted-point[2],
                                 status="outside_support" if predicted is None else "predicted",
                                 total_contacts=total, stride=stride))
            offset += len(picks)
        return rows
