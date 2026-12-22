"""Build and refresh the desktop drillhole → contact TIN → block workflow."""
from collections import Counter, defaultdict
from copy import copy, deepcopy
import hashlib
import itertools
import json

import numpy as np

from . import __version__
from .core import finite, project_text
from .estimation import Estimator, make_blocks, tonnage_grade
from .srs_tools import lithology_composites
from .strata import LoggedStrata, check_cancel, group_logs

# Only active results are invalidated. Source tables, designs and audit logs stay.
DEPENDENTS = ("tonnage_grade", "stockpile_plan", "schedule", "optimization", "pit_optimization",
              "stope_box_optimization", "joint_blend_schedule", "external_benchmark",
              "block_slice_positions")
DIRECTIONS = np.array(list(itertools.product((-1, 1), repeat=3)))
UNSUPPORTED = {-1: "outside_support", -2: "crossed_contacts"}


def _digest(data):
    payload = json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False,
                         separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def source_id(project, estimate):
    keys = ["collars", "surveys", "lithology"]
    if estimate:
        keys.append("assays")
    return _digest(dict(crs=project.crs_code, grade_unit=project.grade_unit if estimate else None,
                        faults=project.workspace.get("faults", []),
                        tables={k: [vars(row) for row in getattr(project, k)] for k in keys}))


def drop_generated(ws, roles=("logged_contact", "strata_solid")):
    """When a generated mesh vanishes, keep styles on the same user layers."""
    kept = []
    styles = ws.get("layer_styles", {})
    for i, mesh in enumerate(ws.get("meshes", [])):
        style = styles.pop(f"mesh_{i}", None)
        if mesh.get("role") not in roles or not mesh.get("strata_id"):
            if style is not None:
                styles[f"mesh_{len(kept)}"] = style
            kept.append(mesh)
    ws["meshes"] = kept


def _clear_results(ws):
    return [key for key in DEPENDENTS if ws.pop(key, None) is not None]


def sync_strata(project):
    """Invalidate generated products on edit, retaining the rebuild recipe.

    Called on the detached edit / newly loaded project before it is rendered.
    A later unrelated block model must never be removed by this check.
    """
    ws = project.workspace
    link = ws.get("linked_strata")
    if not link or link.get("state") != "current":
        return
    model = ws.get("block_model") or {}
    owned = model.get("strata_id") == link["run_sha256"]
    if source_id(project, bool(link["recipe"].get("estimate"))) != link["input_sha256"]:
        link["state"] = "inputs_changed"
        if owned:
            ws.pop("block_model")
            _clear_results(ws)
    elif not owned or model.get("run_sha256") != link["run_sha256"]:
        link["state"] = "model_changed"
        if owned:
            model.pop("strata_id")
        _clear_results(ws)
    else:
        return
    drop_generated(ws)
    link.pop("report", None)


def _grid(stack, bounds, size, levels, cancel):
    if type(levels) is not int or not 0 <= levels <= 2:
        raise ValueError("Sub-block levels must be 0, 1 or 2")
    parents = make_blocks(bounds, size)
    if len(parents) * 8**levels > 250_000:
        raise ValueError("More than 250,000 finest cells. Increase size or reduce subdivision.")
    # Evaluate all levels in batches. Collapse only homogeneous sibling sets
    # whose centre has the same domain AND fault membership as the children.
    xyz = np.array([[p[k] for k in "xyz"] for p in parents])
    dims = np.array([[p[k] for k in ("dx", "dy", "dz")] for p in parents])
    centres, ranks, zones = [], [], []
    for level in range(levels + 1):
        if level:
            offset = dims[:, None, :] * DIRECTIONS / 4
            xyz = (xyz[:, None, :] + offset).reshape(-1, 3)
            dims = np.repeat(dims / 2, 8, axis=0)
        codes, regions = stack.classify(xyz, cancel)
        centres.append(xyz)
        ranks.append(codes)
        zones.append(regions)
    merge = [None] * levels + [np.ones(len(xyz), dtype=bool)]
    for level in reversed(range(levels)):
        same = merge[level+1].reshape(-1, 8).all(axis=1)
        for values in (ranks, zones):
            same &= (values[level+1].reshape(-1, 8) == values[level][:, None]).all(axis=1)
        merge[level] = same
    blocks = []

    def visit(parent, level, index, path):
        if not merge[level][index]:
            for child in range(8):
                visit(parent, level+1, index*8+child, path+str(child))
            return
        b = parents[parent].copy()
        if levels:
            b.update(zip("xyz", centres[level][index].tolist()))
            for key in ("dx", "dy", "dz"):
                b[key] /= 2**level
            b.update(parent_id=parent, block_id=f"{parent}:{path or 'P'}", subblock_level=level)
        code = int(ranks[level][index])
        rock = stack.order[code] if code >= 0 else None
        b.update(domain=rock, lithology=rock, fault_zone=int(zones[level][index]),
                 status=UNSUPPORTED.get(code, "unestimated"))
        blocks.append(b)
        if len(blocks) > 50_000:
            raise ValueError("More than 50,000 output cells. Increase block size.")

    for index in range(len(parents)):
        if index % 200 == 0:
            check_cancel(cancel)
        visit(index, 0, index, "")
    if not any(b["domain"] is not None for b in blocks):
        raise ValueError("No supported grid centres. Check limits, spacing and contact order.")
    return blocks


def _samples(project, stack, length, cancel):
    """Do not distribute a mixed assay across two lithologies or a logging gap."""
    source = copy(project)
    source.assays = []
    skipped = Counter()
    for hole, assays in group_logs(project.assays).items():
        check_cancel(cancel)
        logs = stack.logs.get(hole, [])
        i = 0
        for assay in assays:
            while i < len(logs) and logs[i].to_m <= assay.from_m:
                i += 1
            if (i == len(logs) or logs[i].from_m > assay.from_m or logs[i].to_m < assay.to_m):
                skipped["unlogged_or_mixed_assays"] += 1
            else:
                source.assays.append(assay)
    grouped = defaultdict(list)
    for row in lithology_composites(source, length, cancel=cancel):
        check_cancel(cancel)
        if row["coverage"] < 1 - 1e-9:
            skipped["partial_bins"] += 1
            continue
        trace = stack.traces[row["hole_id"]]
        start, stop = row["from_m"], row["to_m"]
        xyz = trace.at((start + stop) / 2)
        zone = stack.network.zone(xyz) if stack.network.fields else 0
        if stack.network.fields and any(stack.network.zone(trace.at(d)) != zone
                                        for d in (start, stop)):
            skipped["fault_straddling_bins"] += 1
            continue
        grouped[row["lithology"], zone].append(dict(row, xyz=xyz))
    if not grouped:
        raise ValueError("No fully assayed bins within logged intervals. Review interval coverage.")
    return grouped, dict(skipped)


def _estimate(project, stack, blocks, settings, cancel, progress):
    allowed = {"method", "radii", "neighbors", "minimum", "power", "minimum_holes",
               "max_per_hole", "composite_length", "nugget", "partial_sill", "range_m",
               "variogram_model", "top_cut", "search_angles", "variogram_ranges", "variogram_angles"}
    if (not isinstance(settings, dict) or set(settings) - allowed or
            settings.get("method") not in ("nearest", "idw", "kriging")):
        raise ValueError("Choose nearest, idw or kriging with supported point-search settings")
    for k in ("minimum", "neighbors", "max_per_hole", "minimum_holes"):
        if k in settings and type(settings[k]) is not int:
            raise ValueError(f"{k} must be an integer")
    groups, skipped = _samples(project, stack, settings.get("composite_length", 5), cancel)
    estimators = {key: Estimator(rows, settings) for key, rows in groups.items()}
    for i, b in enumerate(blocks):
        check_cancel(cancel)
        if progress and i % 50 == 0:
            progress(i, len(blocks))
        if b["domain"] is None:
            continue
        estimator = estimators.get((b["domain"], b["fault_zone"]))
        if estimator is None:
            b["status"] = "no_domain_samples"
            continue
        prediction = estimator.predict([b[k] for k in "xyz"])
        grade = prediction["grade"]
        if grade is not None and (grade < 0 or (project.grade_unit == "%" and grade > 100)):
            prediction.update(grade=None, status="outside_grade_range")
        b.update(prediction)
    return (sum(map(len, groups.values())), sum(e.capped_count for e in estimators.values()),
            skipped)


def domain_report(model, density=2.7, cutoffs=(0,)):
    """Sum actual leaf volumes. NULL volumes never get a zero grade."""
    groups = defaultdict(list)
    for block in model["blocks"]:
        groups[block.get("domain")].append(block)
    rows = []
    for domain, blocks in groups.items():
        for row in tonnage_grade({"blocks": blocks}, density, cutoffs):
            rows.append(dict(domain=domain, blocks=len(blocks), **row))
    return rows


def build_strata(project, recipe, cancel=None, progress=None):
    """Return a detached, saveable project. No partial results on error or cancel."""
    if (not isinstance(recipe, dict) or set(recipe) - {"order", "max_edge", "bounds", "size",
                                                      "levels", "estimate", "densities"}
            or not {"order", "bounds", "size"} <= set(recipe)):
        raise ValueError("Specify order, bounds and size in the contact model recipe")
    settings = recipe.get("estimate")
    stack = LoggedStrata(project, recipe["order"], recipe.get("max_edge", 0), cancel)
    densities = recipe.get("densities", {})
    if not isinstance(densities, dict) or set(densities) - set(stack.order):
        raise ValueError("Density requires a logged rock code")
    for value in densities.values():
        finite(value)
        if value <= 0:
            raise ValueError("Density must be positive, t/m³")
    levels = recipe.get("levels", 0)
    bounds, size = recipe["bounds"], recipe["size"]
    blocks = _grid(stack, bounds, size, levels, cancel)
    for block in blocks:
        if block["domain"] in densities:
            block["density"] = densities[block["domain"]]
    samples, capped, skipped = 0, 0, {}
    if settings is not None:
        samples, capped, skipped = _estimate(project, stack, blocks, settings, cancel, progress)
    check_cancel(cancel)
    source = source_id(project, settings is not None)
    run = _digest({"algorithm": "logged_tin_v1", "version": __version__,
                   "source": source, "recipe": recipe})
    candidate = deepcopy(project)
    ws = candidate.workspace
    drop_generated(ws)
    removed = _clear_results(ws)
    ws["meshes"].extend(dict(mesh, strata_id=run) for mesh in stack.meshes)
    ws["block_display"] = "slices"
    status = dict(Counter(b["status"] for b in blocks))
    ws["block_model"] = dict(blocks=blocks, bounds=list(bounds), size=list(size),
                             grid_origin=list(bounds[:3]), grid_angles=[90., 0., 0.],
                             subblock_levels=levels, strata_id=run, input_sha256=source,
                             run_sha256=run, software_version=__version__, status_counts=status,
                             faults=deepcopy(ws.get("faults", [])), sample_count=samples,
                             capped_sample_count=capped, params=deepcopy(settings or {}),
                             discretization=[1, 1, 1], support="point at leaf centre",
                             classification="UNCLASSIFIED — geological review pending")
    report = dict(contacts=stack.diagnostics, skipped={**stack.skipped, **skipped},
                  status_counts=status, blocks=len(blocks), composites=samples,
                  cleared_results=removed, independent_review=False)
    ws["linked_strata"] = dict(recipe=deepcopy(recipe), run_sha256=run, input_sha256=source,
                               state="current", report=report)
    # Verify the v3 byte ceiling before the user loses the old active model.
    project_text(candidate)
    check_cancel(cancel)
    if progress:
        progress(len(blocks), len(blocks))
    return candidate, report
