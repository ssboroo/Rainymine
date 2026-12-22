"""Local diagnostics. No project, licence, paths, hostnames or driver dump in the report."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import csv
import json
import math
import os
import platform
import re
import sys
import time

from . import __version__
from .core import atomic_write, load_project, save_project, write_records
from .recovery import RecoveryStore
from .workflow import training_project


def graphics_info(capabilities):
    """Keep only the three documented display strings, never the extensions list."""
    result = {}
    for line in capabilities.splitlines():
        key, _, value = line.partition(":")
        for field in ("vendor", "renderer", "version"):
            if key.strip().lower() == f"opengl {field} string":
                value = " ".join(value.split())
                # Windows renderers often end in /PCIe/SSE2. Suppress paths
                # while preserving these and other GPU product suffixes.
                if value and not re.search(r"[\\@]|(?:^|\s|:)/|/(?:home|Users|tmp)/", value, re.I):
                    result[field] = value[:160]
    return result


def desktop_snapshot(window):
    """Collect only display metadata on the GUI thread, after the first render."""
    import vtk
    from PySide6.QtCore import qVersion
    from .i18n import language
    display = window.screen()
    view = window.scene.window
    info = {}
    if not view.GetNeverRendered() and hasattr(view, "ReportCapabilities"):
        try:
            info = graphics_info(view.ReportCapabilities() or "")
        except (RuntimeError, UnicodeError):
            pass
    return {
        "language": language(), "scale_percent": window.interface_scale,
        "screen_logical": list(display.size().toTuple()) if display else None,
        "device_pixel_ratio": window.devicePixelRatioF(),
        "viewport": list(view.GetSize()), "qt": qVersion(), "vtk": vtk.vtkVersion.GetVTKVersion(),
        "opengl": info,
    }


def memory_gib():
    try:
        if sys.platform == "win32":
            import ctypes
            class MemoryStatus(ctypes.Structure):
                _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                            ("physical", ctypes.c_uint64), ("remaining", ctypes.c_uint64 * 6)]
            status = MemoryStatus()
            status.length = ctypes.sizeof(status)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return None
            total = status.physical
        else:
            total = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
        return round(total / 2**30, 1) if total > 0 else None
    except (OSError, AttributeError, ValueError):
        return None


def native_probe():
    from .native_engine import pseudoflow
    taken, result = pseudoflow([-2., 7., -5.], [(1, 0)])
    if taken.tolist() != [True, True, False] or result["net_value"] != 5:
        raise ValueError("Unexpected native closure")
    return str(result["engine_version"])


def check_sample(project):
    plan = project.workspace["schedule"]
    bodies = project.workspace["linked_strata"]["report"]["solid_balance"]
    periods = plan["period_balance"]
    expected = [3000., 4000., 5000.]
    actual = sorted(r["solid_m3"] for r in bodies)
    if (len(actual) != 3 or any(abs(a-b) > 1e-5 or not math.isfinite(a) for a,b in zip(actual,expected))
            or len(project.collars) != 5 or len(plan["rows"]) != 40 or plan["unscheduled"]
            or not plan["vertical_precedence_checked"] or len(periods) != 8
            or math.fsum(r["mined_t"] for r in periods) != 38000
            or math.fsum(r["feed_t"] for r in periods) != 12000
            or not math.isclose(math.fsum(r["contained_metal_t"] for r in periods), .12)):
        raise ValueError("Unexpected sample balance")
    return "5 · 40 · 12,000 m³ · 38,000 t · 12,000 t"


def project_round_trip(project):
    with TemporaryDirectory() as temp:
        path = Path(temp) / "Туршилтын төсөл 01.rmine"
        save_project(path, project)
        if load_project(path).to_dict() != project.to_dict():
            raise ValueError("Project round trip")
        return f"{path.stat().st_size:,} B"


def recovery_round_trip(project):
    with TemporaryDirectory() as temp:
        store = RecoveryStore(temp)
        path = store.write(project)
        found = RecoveryStore(temp).candidates()
        if len(found) != 1 or store.read(path)[0].to_dict() != project.to_dict():
            raise ValueError("Recovery round trip")
        store.clear()
        if path.exists():
            raise ValueError("Recovery cleanup")
        return "1 / 1"


def csv_round_trip(project):
    with TemporaryDirectory() as temp:
        path = Path(temp) / "Үеийн баланс.csv"
        rows = project.workspace["schedule"]["period_balance"]
        write_records(path, rows, list(rows[0]))
        with path.open(encoding="utf-8-sig", newline="") as stream:
            restored = list(csv.DictReader(stream))
        if restored != [{k:"" if v is None else str(v) for k,v in row.items()} for row in rows]:
            raise ValueError("CSV round trip")
        return f"{len(restored)} / 8"


def run_device_check(display, cancel=None):
    checks = []
    report = {
        "schema": "rainymine.device-check.v1", "version": __version__,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "packaged": bool(getattr(sys, "frozen", False)), "production_approved": False,
        "system": {"os": platform.system(), "release": platform.release(),
                   "build": platform.version()[:80] if sys.platform == "win32" else None,
                   "architecture": platform.machine(), "logical_cpu": os.cpu_count(), "ram_gib": memory_gib()},
        "display": display, "checks": checks,
        "pending": ["real_hardware_review", "installer_upgrade_rollback", "license_lifecycle",
                    "real_deposit_review", "distribution_and_signing"],
    }

    def stop():
        if cancel and cancel():
            raise RuntimeError("Device check cancelled")

    def probe(key, fn):
        stop()
        start = time.perf_counter()
        item = {"key": key}
        checks.append(item)
        if fn is None:
            item.update(status="skipped", detail="sample_failed")
            return
        try:
            item.update(status="passed", detail=fn())
        except Exception as exc:
            # Some external errors contain an absolute path. Only persist the category.
            item.update(status="failed", detail=type(exc).__name__)
        item["elapsed_ms"] = round((time.perf_counter()-start)*1000, 2)
        stop()

    def graphics():
        if not display["opengl"].get("renderer") or not display["opengl"].get("version"):
            raise RuntimeError("No renderer information")
        return display["opengl"]["renderer"]

    def example():
        nonlocal project
        sample = training_project(cancel)
        summary = check_sample(sample)
        project = sample
        return summary

    project = None
    probe("graphics", graphics)
    probe("native", native_probe)
    probe("sample", example)
    for key, fn in (("project", project_round_trip), ("recovery", recovery_round_trip), ("csv", csv_round_trip)):
        probe(key, (lambda: fn(project)) if project is not None else None)
    report["checks_passed"] = all(item["status"] == "passed" for item in checks)
    return report


def save_report(path, report):
    path = Path(path)
    if path.suffix.lower() == ".json":
        content = json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    elif path.suffix.lower() == ".html":
        from .device_ui import report_html
        content = report_html(report)
    else:
        raise ValueError("Select HTML or JSON")
    atomic_write(path, content)
