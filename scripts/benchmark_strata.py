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


def benchmark(side):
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
        run = create_strata_store(project, path, [side]*3)
        elapsed = time.perf_counter() - started
        with DiskModel(path) as db:
            rows = db.db.execute("""SELECT domain,count(*),min(grade),max(grade),sum(dx*dy*dz)
                                     FROM blocks GROUP BY domain""").fetchall()
            totals = db.totals()
            if db.db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("SQLite integrity failure")
        if run["estimated"] != side**3 or abs(totals["volume_m3"]-12000) > .001:
            raise RuntimeError("Unexpected estimated count or total volume")
        results = []
        for rock, n, low, high, volume in rows:
            if max(abs(g-controls[rock]) for g in (low, high)) > 1e-8:
                raise RuntimeError("Cross-domain grade discrepancy")
            reference = next(r["solid_m3"] for r in volumes if r["domain"] == rock)
            results.append(dict(domain=rock, blocks=n, grade=controls[rock], volume_m3=volume,
                                solid_m3=reference, difference_m3=volume-reference))
        return dict(synthetic=True, platform=platform.system(), python=platform.python_version(),
                    blocks=run["blocks"], grid_and_idw_seconds=round(elapsed, 4),
                    disk_bytes=path.stat().st_size, totals=totals, results=results,
                    scope="Single run, five synthetic holes, regular grid, no GPU measurement")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--side", type=int, default=100)
    args = parser.parse_args()
    print(json.dumps(benchmark(args.side), indent=2))
