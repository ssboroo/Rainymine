"""Measure a regular hard-domain disk grid from the five-hole analytic project."""
import argparse
import json
from pathlib import Path
import platform
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from rainymine.core import load_project
from rainymine.disk_model import DiskModel
from rainymine.strata_disk import create_strata_store
from rainymine.strata_model import domain_report
from rainymine.strata_solids import build_solids
from rainymine.workflow import run_workflow


def benchmark(side, shape=None):
    counts = list(shape) if shape is not None else [side]*3
    import math
    project = load_project(ROOT / "examples/advanced/strata.rmine")
    # Synthetic grid coordinates for this fixture only. No real survey is relabelled.
    project.crs_code = "EPSG:32648"
    recipe = json.loads((ROOT / "examples/advanced/strata-workflow.json").read_text(encoding="utf-8"))
    project, _ = run_workflow(project, recipe)
    _, volumes = build_solids(project)
    controls = {r["domain"]: r["mean_grade"] for r in domain_report(project.workspace["block_model"])}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "strata.rmdb"
        started = time.perf_counter()
        run = create_strata_store(project, path, counts)
        elapsed = time.perf_counter() - started
        with DiskModel(path) as db:
            # Re-scan three domains instead of sorting tens of millions of rows to temp.
            rows = [(rock, *db.db.execute(
                "SELECT count(*),min(grade),max(grade),sum(dx*dy*dz) FROM blocks WHERE domain=?",
                (rock,)).fetchone()) for rock in sorted(controls)]
            if sum(r[1] for r in rows) != math.prod(counts) or any(not r[1] for r in rows):
                raise RuntimeError("Coverage mismatch")
            picks = db.preview(25000)
            if not 0 < len(picks["xyz"]) <= 25000:
                raise RuntimeError("Invalid bounded preview")
            totals = db.totals()
            if db.db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("SQLite integrity failure")
        if run["estimated"] != math.prod(counts) or abs(totals["volume_m3"]-12000) > .001:
            raise RuntimeError("Unexpected estimated count or total volume")
        results = []
        for rock, n, low, high, volume in rows:
            if max(abs(g-controls[rock]) for g in (low, high)) > 1e-8:
                raise RuntimeError("Cross-domain grade discrepancy")
            reference = next(r["solid_m3"] for r in volumes if r["domain"] == rock)
            results.append(dict(domain=rock, blocks=n, grade=controls[rock], volume_m3=volume,
                                solid_m3=reference, difference_m3=volume-reference))
        peak_rss_kib = None
        if platform.system() == "Linux":
            import resource
            peak_rss_kib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return dict(shape=counts, peak_rss_kib=peak_rss_kib, integrity_check="ok", synthetic=True, platform=platform.system(), python=platform.python_version(),
                    blocks=run["blocks"], grid_and_idw_seconds=round(elapsed, 4),
                    reopened_preview_count=len(picks["xyz"]),
                    total_seconds=round(time.perf_counter()-started, 4),
                    disk_bytes=path.stat().st_size, totals=totals, results=results,
                    scope="Single run, five synthetic holes, regular grid, no GPU measurement")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--side", type=int, default=100)
    parser.add_argument("--shape", type=int, nargs=3, metavar=("NX", "NY", "NZ"),
                        help="Explicit shape overrides --side, up to 50 million cells")
    args = parser.parse_args()
    print(json.dumps(benchmark(args.side, args.shape), indent=2))
