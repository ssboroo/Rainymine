"""Bounded solids from the stack's original triangles, independent of block size."""
from collections import defaultdict
from copy import deepcopy
import math

import numpy as np

from .core import project_text
from .geometry import mesh_report
from .strata import check_cancel
from .strata_analysis import current_stack
from .strata_model import drop_generated


def _checked(solid):
    import manifold3d as md
    if solid.status() != md.Error.NoError:
        raise ValueError("Invalid TIN solid: " + str(solid.status()))
    return solid


def _column(surface, origin, floor, ceiling=None):
    """Extrude oriented CCW triangles downward, closing only boundary edges."""
    import manifold3d as md
    upper = surface.points - origin
    if ceiling is not None:
        upper[:, 2] = ceiling
    lower = upper.copy()
    lower[:, 2] = floor
    n = len(upper)
    top = surface.tin.simplices[surface.valid]
    faces = top.tolist() + (top[:, ::-1] + n).tolist()
    edges = set()
    for a, b, c in top.tolist():
        for u, v in ((a, b), (b, c), (c, a)):
            if (v, u) in edges:
                edges.remove((v, u))
            else:
                edges.add((u, v))
    for u, v in sorted(edges):
        faces.extend([[u, u+n, v+n], [u, v+n, v]])
    vertices = np.ascontiguousarray(np.vstack([upper, lower]), dtype=np.float64)
    return _checked(md.Manifold(md.Mesh64(vertices, np.asarray(faces, dtype=np.uint64))))


def _mesh(body, origin, zone, rock, run):
    output = body.to_mesh64()
    mesh = dict(name=f"{rock} · F{zone} · Solid", role="strata_solid", domain=rock,
                strata_id=run, fault_zone=zone,
                vertices=(np.asarray(output.vert_properties)[:, :3]+origin).tolist(),
                faces=np.asarray(output.tri_verts, dtype=np.int64).tolist())
    report = mesh_report(mesh)
    if not report["closed_oriented_topology"] or not math.isclose(
            report["signed_volume_m3"], body.volume(), rel_tol=1e-7, abs_tol=1e-6):
        raise ValueError(f"{rock} · F{zone}: topology or volume check failed")
    return mesh


def build_solids(project, cancel=None):
    """Intersect common XY coverage with the grid envelope and consecutive TINs."""
    import manifold3d as md
    stack = current_stack(project, cancel)
    model = project.workspace["block_model"]
    bounds = np.asarray(model["bounds"], float)
    origin = bounds[:3]
    size = bounds[3:]-origin
    extent = md.Manifold.cube(tuple(size))
    blocks = defaultdict(float)
    for block in model["blocks"]:
        if block["domain"] is not None:
            blocks[block["fault_zone"], block["domain"]] += block["dx"]*block["dy"]*block["dz"]
    rows, meshes = [], []
    for zone, surfaces in stack.surfaces.items():
        floor = min(0., min(s.points[:, 2].min() for s in surfaces)-origin[2]) - 1.
        envelope = extent
        for surface in surfaces:
            check_cancel(cancel)
            prism = _column(surface, origin, floor, size[2]+1)
            envelope = _checked(envelope ^ prism)
        if envelope.is_empty():
            continue
        if envelope.volume() <= 0:
            raise ValueError(f"F{zone}: no positive volume inside grid")
        total = 0.
        remaining = envelope
        for index, rock in enumerate(stack.order):
            check_cancel(cancel)
            if index == len(surfaces):
                body = remaining
            else:
                below = _checked(envelope ^ _column(surfaces[index], origin, floor))
                if index and _checked(below - remaining).volume() > 1e-7:
                    raise ValueError(f"F{zone}: crossing contact surfaces near {rock}")
                body = _checked(remaining - below)
                remaining = below
            volume = 0. if body.is_empty() else float(body.volume())
            if not body.is_empty():
                if volume <= 0:
                    raise ValueError(f"F{zone}: zero or inverted volume near {rock}")
                meshes.append(_mesh(body, origin, zone, rock, model["strata_id"]))
            total += volume
            sampled = blocks[zone, rock]
            rows.append(dict(domain=rock, fault_zone=zone, solid_m3=volume, grid_m3=sampled,
                             grid_minus_solid_m3=sampled-volume,
                             difference_pct=100*(sampled-volume)/volume if volume else None,
                             common_support_m3=float(envelope.volume()), geological_review=False))
        if not math.isclose(total, envelope.volume(), rel_tol=1e-8, abs_tol=1e-6):
            raise ValueError(f"F{zone}: solids do not balance against the common prism")
    if not meshes:
        raise ValueError("No positive common solid within grid limits.")
    candidate = deepcopy(project)
    drop_generated(candidate.workspace, {"strata_solid"})
    candidate.workspace["meshes"].extend(meshes)
    candidate.workspace["linked_strata"]["report"]["solid_balance"] = rows
    project_text(candidate)
    check_cancel(cancel)
    return candidate, rows
