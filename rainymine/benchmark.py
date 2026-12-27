"""Compare a saved model with externally supplied reference CSV; no self-certification."""
import csv
import hashlib
import io
import math
import json
import html
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree
from .core import finite


def _unique_centre_matches(reference, model, tolerance, cancel=None):
    """Return model indices only for isolated pairs within the inclusive radius.

    Check both sides before assigning any row. Even a reference with several
    candidates competes for each of them. Two nearest distances suffice to
    detect ambiguity without materialising all pairs in a dense neighbourhood.
    """
    if cancel and cancel():
        raise RuntimeError("Reference comparison cancelled.")
    distances, indices = cKDTree(model).query(reference, k=2)
    unique = (distances[:, 0] <= tolerance) & (distances[:, 1] > tolerance)
    if cancel and cancel():
        raise RuntimeError("Reference comparison cancelled.")
    reverse, _ = cKDTree(reference).query(model, k=2)
    matches = [None] * len(reference)
    for row in np.flatnonzero(unique):
        index = int(indices[row, 0])
        if reverse[index, 1] > tolerance:
            matches[row] = index
    return matches


class _ReferenceMetadata:
    """Validate optional CSV declarations without guessing or converting units."""

    fields = {"crs", "grade_unit"}

    def __init__(self, fieldnames, model_crs, model_unit):
        present = self.fields.intersection(fieldnames)
        if present and present != self.fields:
            raise ValueError("Reference CSV requires both crs and grade_unit columns")
        self.declared = bool(present)
        self.model_crs = model_crs
        self.model_unit = model_unit
        self.reference = None

    def accept(self, row):
        if not self.declared:
            return
        pair = (row["crs"].strip(), row["grade_unit"].strip())
        if self.reference is not None:
            if pair != self.reference:
                raise ValueError("Reference CRS/grade unit must be consistent on every row")
            return
        if pair[1] not in ("%", "ppm", "g/t") or pair[1] != self.model_unit:
            raise ValueError("Reference grade unit must match the project grade unit")
        if not pair[0] or not self.model_crs or len(pair[0]) > 4096:
            raise ValueError("Reference and project CRS must be explicitly declared")
        from pyproj import CRS
        from pyproj.exceptions import CRSError
        try:
            reference = CRS.from_user_input(pair[0])
            model = CRS.from_user_input(self.model_crs)
        except CRSError as exc:
            raise ValueError("Invalid reference or project CRS") from exc
        if reference != model:
            raise ValueError("Reference CRS must match the project CRS")
        for crs in (reference, model):
            axes = crs.axis_info
            if (not crs.is_projected or len(axes) != 2
                    or any(a.unit_conversion_factor != 1.0 for a in axes)
                    or {a.direction for a in axes} != {"east", "north"}):
                raise ValueError("Reference comparison requires a 2D projected metre CRS")
        self.reference = pair

    def report(self):
        return {
            "status": "matched_declared" if self.reference else "unverified",
            "project_crs": self.model_crs,
            "project_grade_unit": self.model_unit,
            "reference_crs": self.reference[0] if self.reference else None,
            "reference_grade_unit": self.reference[1] if self.reference else None,
        }


def compare_reference(model,path,coordinate_tolerance=.01,grade_absolute=.001,grade_relative=.01,
                      grade_unit=None,density=None,geometry_relative=1e-6,*,cancel=None,model_crs=None):
    finite(coordinate_tolerance,grade_absolute,grade_relative)
    finite(geometry_relative)
    if coordinate_tolerance<=0 or min(grade_absolute,grade_relative,geometry_relative)<0:raise ValueError('Benchmark tolerance буруу.')
    if grade_unit is not None and grade_unit not in ('%','ppm','g/t'):raise ValueError('Grade unit буруу.')
    if density is not None:
        finite(density)
        if density<=0:raise ValueError('Density must be positive')
    path=Path(path)
    if path.stat().st_size>32_000_000:raise ValueError('Reference CSV 32 MB-аас их.')
    raw=path.read_bytes()
    if len(raw)>32_000_000:raise ValueError('Reference CSV 32 MB-аас их.')
    with io.StringIO(raw.decode('utf-8-sig'),newline='') as f:
        reader=csv.DictReader(f)
        if not reader.fieldnames or len(set(reader.fieldnames))!=len(reader.fieldnames) or not {'x','y','z','grade'}<=set(reader.fieldnames):
            raise ValueError('Reference CSV x,y,z,grade баганатай байна.')
        metadata = _ReferenceMetadata(reader.fieldnames, model_crs, grade_unit)
        reference=[]
        for row in reader:
            if None in row or any(v is None for v in row.values()):raise ValueError('Reference CSV баганын тоо зөрсөн.')
            metadata.accept(row)
            values=[float(row[k]) for k in ('x','y','z')];finite(*values)
            grade=None if row['grade'].strip().upper() in ('','NULL','NONE') else float(row['grade'])
            if grade is not None:
                finite(grade)
                if grade<0 or (grade_unit=='%' and grade>100):raise ValueError('Resolve invalid/censored grade before comparison')
            parsed={**row,**dict(zip(('x','y','z'),values)),'grade':grade}
            for key in ('dx','dy','dz','density'):
                if key in row:
                    if key=='density' and row[key].strip().upper() in ('','NULL','NONE'):
                        parsed[key]=None;continue
                    parsed[key]=float(row[key]);finite(parsed[key])
                    if parsed[key]<=0:raise ValueError(key+' must be positive')
            if any(k in row for k in ('dx','dy','dz')) and not all(k in row for k in ('dx','dy','dz')):raise ValueError('All dx/dy/dz required')
            reference.append(parsed)
            if len(reference)>50000:raise ValueError('Reference 50000 мөрөөс их.')
    if not reference or not model['blocks']:raise ValueError('Reference/model өгөгдөлгүй.')
    ref=np.array([[r[k] for k in ('x','y','z')] for r in reference]);xyz=np.array([[b[a] for a in ('x','y','z')] for b in model['blocks']])
    if not np.isfinite(xyz).all():raise ValueError('Model coordinates must be finite')
    if len(np.unique(ref,axis=0))!=len(ref):raise ValueError('Reference coordinate давхардсан.')
    used=set();rows=[]
    matches = _unique_centre_matches(ref, xyz, coordinate_tolerance, cancel)
    for i,r in enumerate(reference):
        if cancel and cancel():
            raise RuntimeError("Reference comparison cancelled")
        index = matches[i]
        if index is None:
            rows.append(dict(reference_row=i+2, status='ambiguous_or_missing_coordinate',
                             x=r['x'], y=r['y'], z=r['z'], expected=r['grade'], passed=False))
            continue
        used.add(index);block=model['blocks'][index];observed=block.get('grade')
        checks={}
        for key in ('dx','dy','dz','density'):
            if key in r:
                if key=='density' and r[key] is None:
                    checks[key]=block.get(key) is None;continue
                actual=block.get(key)
                if actual is None and key=='density':actual=density
                checks[key]=actual is not None and math.isfinite(actual) and abs(actual-r[key])<=geometry_relative*abs(r[key])+1e-9
        if 'domain' in r:checks['domain']=('' if block.get('domain') is None else str(block['domain']))==r['domain']
        if observed is None and r['grade'] is None:
            rows.append({'reference_row':i+2,'model_index':index,'status':'both_unestimated','checks':checks,'passed':all(checks.values())});continue
        if observed is None or r['grade'] is None:
            rows.append(dict(reference_row=i+2, model_index=index, status='unestimated',
                             checks=checks, expected=r['grade'], actual=observed, passed=False))
            continue
        finite(observed)
        if observed<0 or (grade_unit=='%' and observed>100):raise ValueError('Invalid model grade')
        error=observed-r['grade'];tolerance=grade_absolute+grade_relative*abs(r['grade'])
        rows.append({'reference_row':i+2,'status':'compared','model_index':index,'expected':r['grade'],'actual':observed,'error':float(error),'checks':checks,'passed':bool(abs(error)<=tolerance and all(checks.values()))})
    for row, centre in zip(rows, reference):
        for axis in "xyz":
            row[axis] = centre[axis]
    complete=len(used)==len(model['blocks'])==len(ref)
    totals={'reference':block_totals(reference,grade_unit,density),'model':block_totals(model['blocks'],grade_unit,density)}
    differences={k:totals['model'][k]-totals['reference'][k] for k in ('volume_m3','tonnes','contained_metal_tonnes') if totals['model'][k] is not None and totals['reference'][k] is not None}
    errors=[r['error'] for r in rows if 'error' in r]
    domains = compare_domains(reference, model['blocks'], grade_unit, density) if 'domain' in reference[0] else []
    unmatched = [i for i in range(len(xyz)) if i not in used]
    return {'source_name':path.name,'reference_sha256':hashlib.sha256(raw).hexdigest(),'model_run_sha256':model.get('run_sha256'),
            'coordinate_tolerance':coordinate_tolerance,'grade_absolute':grade_absolute,'grade_relative':grade_relative,
            'reference_count':len(ref),'model_count':len(model['blocks']),'complete_coverage':complete,
            'numerical_pass':complete and all(r['passed'] for r in rows),'rows':rows,
            'reference_metadata':metadata.report(),
            'grade_unit':grade_unit,'fallback_density_t_m3':density,'geometry_relative':geometry_relative,
            'checked_fields':['x','y','z','grade']+[k for k in ('dx','dy','dz','density','domain') if k in reference[0]],
            'totals':totals,'total_differences':differences,
            'domain_balance':domains,'unmatched_model_indices':unmatched,
            'grade_error_summary':{'count':len(errors),'bias':sum(errors)/len(errors) if errors else None,'rmse':math.sqrt(sum(e*e for e in errors)/len(errors)) if errors else None,'max_absolute':max(map(abs,errors),default=None)},
            'scope':'Centre, dimensions and optional attributes; not mesh overlap, orientation or geological validity',
            'independent_review_verified':False,'review_status':'PENDING — external provenance, real-deposit authorization and qualified geologist sign-off required'}


def block_totals(blocks,grade_unit=None,density=None):
    volumes=[];tonnes=[];metals=[];unestimated=0;estimated_tonnes=[]
    factor={'%':.01,'ppm':1e-6,'g/t':1e-6}.get(grade_unit)
    for block in blocks:
        dims=[block.get(k) for k in ('dx','dy','dz')]
        volume=math.prod(dims) if all(v is not None and math.isfinite(v) and v>0 for v in dims) else None
        rho=block.get('density') if block.get('density') is not None else density
        weight=volume*rho if volume is not None and rho is not None and math.isfinite(rho) and rho>0 else None
        grade=block.get('grade')
        if grade is None:unestimated+=1
        elif not math.isfinite(grade):raise ValueError('Non-finite grade')
        volumes.append(volume);tonnes.append(weight)
        if grade is not None and weight is not None:
            estimated_tonnes.append(weight)
            if factor is not None:metals.append(weight*grade*factor)
    known_mass = len(estimated_tonnes) == len(blocks)-unestimated
    estimated = math.fsum(estimated_tonnes) if known_mass else None
    mean_grade = None
    if estimated:
        weighted = math.fsum(b["grade"]*w for b,w in zip(blocks,tonnes)
                             if b.get("grade") is not None)
        mean_grade = weighted/estimated
    return {'blocks':len(blocks),'unestimated_blocks':unestimated,
            'volume_m3':math.fsum(volumes) if all(v is not None for v in volumes) else None,
            'tonnes':math.fsum(tonnes) if all(v is not None for v in tonnes) else None,
            'estimated_tonnes':estimated,'mean_grade':mean_grade,
            'contained_metal_tonnes':math.fsum(metals) if factor is not None and len(metals)==len(blocks)-unestimated else None,
            'metal_scope':'estimated blocks only; unestimated material excluded, not assigned zero grade'}


def compare_domains(reference, blocks, unit, density):
    """Independently group the two inventories, including missing and new domains."""
    from collections import defaultdict
    sides = [defaultdict(list), defaultdict(list)]
    for groups, items in zip(sides, (reference, blocks)):
        for block in items:
            code = block.get("domain")
            groups["" if code is None else str(code)].append(block)
    result = []
    for code in sorted(set(sides[0]) | set(sides[1])):
        a, b = [block_totals(groups[code], unit, density) for groups in sides]
        row = {"domain": code}
        for key in ("blocks", "unestimated_blocks", "volume_m3", "tonnes", "estimated_tonnes",
                    "mean_grade", "contained_metal_tonnes"):
            row["reference_"+key] = a[key]
            row["model_"+key] = b[key]
            row["delta_"+key] = None if None in (a[key], b[key]) else b[key]-a[key]
        result.append(row)
    return result


def discrepancy_preview(model, result):
    """Only model-side discrepancies have reviewable block geometry."""
    flags = {idx: 4 for idx in result["unmatched_model_indices"]}
    for row in result["rows"]:
        if row["passed"] or "model_index" not in row:
            continue
        if not all(row["checks"].values()):
            code = 3
        elif row["status"] == "unestimated":
            code = 2
        else:
            code = 0 if row["error"] < 0 else 1
        flags[row["model_index"]] = code
    if not flags:
        return None
    selected = [model["blocks"][i] for i in flags]
    return dict(kind="blocks", source_index=np.asarray(list(flags), dtype=np.int64),
                source_points=len(model["blocks"]), matched_before_sampling=len(flags), stride=1,
                xyz=np.array([[b[k] for k in "xyz"] for b in selected], dtype=float),
                sizes=np.array([[b[k] for k in ("dx", "dy", "dz")] for b in selected], dtype=float),
                grid_angles=model.get("grid_angles", [90, 0, 0]),
                grade=np.asarray(list(flags.values()), dtype=float), scalar_title="Review",
                categories={0:"Low", 1:"High", 2:"NULL", 3:"Attributes", 4:"Unmatched"})


def write_comparison_report(path, result):
    """Self-contained report. Keep all machine-readable precision in JSON."""
    from .core import atomic_write
    if Path(path).suffix.lower() == ".json":
        atomic_write(path, json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return

    def value(v):
        if v is None:
            return "—"
        if isinstance(v, float):
            return f"{v:,.9g}"
        return html.escape(str(v))

    def table(items, fields):
        header = "".join(f"<th>{value(name)}</th>" for _, name in fields)
        parts = [f"<div class='scroll'><table><thead><tr>{header}</tr></thead><tbody>"]
        for row in items:
            state = "bad" if row.get("passed") is False else ""
            cells = "".join(f"<td>{value(row.get(k))}</td>" for k, _ in fields)
            parts.append(f"<tr class='{state}'>{cells}</tr>")
        parts.append("</tbody></table></div>")
        return "".join(parts)

    state = "Хүлцэлд багтсан" if result["numerical_pass"] else "Зөрүүг шалгана уу"
    metadata_status = result.get("reference_metadata", {}).get("status", "unverified")
    metadata_note = ("Зарласан CRS ба агуулгын нэгж тохирсон." if metadata_status == "matched_declared"
                     else "Жишиг CRS ба агуулгын нэгж баталгаажаагүй.")
    unmatched = len(result["unmatched_model_indices"])
    errors = sum(not row["passed"] for row in result["rows"])
    unit = value(result["grade_unit"])
    totals = [dict(source=label, **result["totals"][key])
              for label, key in [("Жишиг", "reference"), ("Загвар", "model")]]
    measures = [("volume_m3", "Эзлэхүүн (м³)"), ("tonnes", "Тонн"),
                ("mean_grade", f"Агуулга ({unit})"), ("contained_metal_tonnes", "Металл (т)")]
    fields = [("source", "Эх үүсвэр"), ("blocks", "Блок"), ("unestimated_blocks", "Үнэлээгүй")]
    body = f"""<!doctype html><html lang="mn"><meta charset="utf-8">
<title>RAINYMINE · Блокийн харьцуулалт</title>
<style>
body{{font:15px/1.55 system-ui,sans-serif;margin:3vw;color:#102b40}}
header{{padding:22px;background:#103448;color:white;border-radius:10px}}
h1{{font-size:24px;margin:8px 0}}h2{{font-size:19px;margin-top:28px}}
small{{color:#a2e3db;letter-spacing:1px}}table{{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}}
td,th{{border-bottom:1px solid #dce6eb;text-align:right;padding:9px;white-space:nowrap}}
th{{background:#ecf4f6;position:sticky;top:0}}td:first-child,th:first-child{{text-align:left}}
.bad{{background:#fff3e7}}.scroll{{overflow:auto;max-height:66vh}}summary{{cursor:pointer;color:#00756b}}
pre{{white-space:pre-wrap;overflow-wrap:anywhere}}@media print{{.scroll{{max-height:none;overflow:visible}}}}
</style><header><small>RAINYMINE · {value(result["source_name"])}</small>
<h1>{state}</h1>Жишиг дэх зөрүүтэй мөр {errors:,} · Загварын хосгүй блок {unmatched:,}</header>
<p>{metadata_note} Эх сурвалж, нэгж, координатын систем, ордын геологийн тайлбарыг хараат бус мэргэжилтэн шалгана.
Агуулгыг үнэлсэн тонноор жигнэв. Хоосон утгыг зураасаар тэмдэглэв.</p>
<h2>Нийт дүн</h2>{table(totals, fields+measures)}"""
    if result["domain_balance"]:
        rows = []
        for row in result["domain_balance"]:
            for prefix, label in (("reference","Жишиг"),("model","Загвар"),("delta","Зөрүү")):
                rows.append(dict(domain=row["domain"], source=label, **{
                    k:row[prefix+"_"+k] for k,_ in fields[1:]+measures}))
        body += "<h2>Домэйн · загвараас жишгийг хассан зөрүү</h2>"
        body += table(rows, [("domain","Домэйн")]+fields+measures)
    meta = {k:v for k,v in result.items() if k not in ("rows","domain_balance","totals")}
    body += "<details><summary>Эх үүсвэр, хүлцэл ба хосгүй блокийн индекс</summary><pre>"
    body += html.escape(json.dumps(meta, ensure_ascii=False, indent=2, allow_nan=False))
    body += "</pre></details><h2>Блок тус бүрийн дүн</h2>"
    body += table(result["rows"], [("reference_row","CSV мөр"),("model_index","Блок"),
                  ("x","X"),("y","Y"),("z","Z"),("status","Төлөв"),("expected","Жишиг"),
                  ("actual","Загвар"),("error","Зөрүү"),("checks","Шалгалт"),("passed","Тэнцсэн")])
    atomic_write(path, body + "</html>")


def compare_block_geometry(model,path,reference_angles,coordinate_tolerance=.001,dimension_tolerance=.001,grade_absolute=.001,grade_relative=.01,cancel=None,*,model_crs=None,grade_unit=None):
    """Compare externally supplied world centres/local dimensions/NULL grades.

    Reference angles use RAINYMINE ENU convention and must be established outside
    this routine. A numerical pass never establishes independent provenance.
    """
    from .spatial import search_basis,model_basis
    finite(coordinate_tolerance,dimension_tolerance,grade_absolute,grade_relative)
    if min(coordinate_tolerance,dimension_tolerance)<=0 or min(grade_absolute,grade_relative)<0:
        raise ValueError('Reference tolerance буруу.')
    angle_basis=search_basis(*reference_angles)
    orientation=bool(np.allclose(model_basis(model),angle_basis,rtol=0,atol=1e-9))
    path=Path(path)
    if path.stat().st_size>32_000_000:raise ValueError('Reference CSV 32 MB-аас их.')
    raw=path.read_bytes()
    if len(raw)>32_000_000:raise ValueError('Reference CSV 32 MB-аас их.')
    reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig'),newline=''))
    keys=('x','y','z','dx','dy','dz','grade')
    if not reader.fieldnames or len(set(reader.fieldnames))!=len(reader.fieldnames) or not set(keys)<=set(reader.fieldnames):
        raise ValueError('Reference нь x,y,z,dx,dy,dz,grade header шаардлагатай.')
    metadata = _ReferenceMetadata(reader.fieldnames, model_crs, grade_unit)
    reference=[]
    for line,row in enumerate(reader,2):
        if cancel and cancel():raise RuntimeError('Reference comparison cancelled.')
        if None in row or any(v is None for v in row.values()):raise ValueError(f'Reference мөр {line}: баганын тоо зөрсөн.')
        metadata.accept(row)
        values=[float(row[k]) for k in keys[:6]];finite(*values)
        if min(values[3:])<=0:raise ValueError('Reference хэмжээ эерэг байна.')
        token=row['grade'].strip()
        grade=None if token.upper() in ('','NULL','NONE','NAN') else float(token)
        if grade is not None:finite(grade)
        reference.append((values,grade))
        if len(reference)>50000:raise ValueError('Reference 50000 мөрөөс их.')
    blocks=model.get('blocks',[])
    if not reference or not blocks or len(blocks)>50000:raise ValueError('Reference/model блокийн тоо буруу.')
    xyz=np.array([[b[k] for k in 'xyz'] for b in blocks])
    ref = np.array([r[0][:3] for r in reference])
    if len(np.unique(ref,axis=0))!=len(reference):
        raise ValueError('Reference төв давхардсан.')
    rows=[];used=set()
    matches = _unique_centre_matches(ref, xyz, coordinate_tolerance, cancel)
    for line, ((values, grade), index) in enumerate(zip(reference, matches), 2):
        if cancel and cancel():raise RuntimeError('Reference comparison cancelled.')
        if index is None:
            rows.append({'reference_row':line,'passed':False,'status':'ambiguous_or_missing_coordinate'});continue
        used.add(index);block=blocks[index]
        size_error=max(abs(block[k]-values[i+3]) for i,k in enumerate(('dx','dy','dz')))
        actual=block.get('grade')
        grade_pass=actual is grade if actual is None or grade is None else abs(actual-grade)<=grade_absolute+grade_relative*abs(grade)
        rows.append({'reference_row':line,'model_index':index,'dimension_max_error_m':size_error,
                     'grade_pass':bool(grade_pass),'passed':bool(size_error<=dimension_tolerance and grade_pass and orientation),
                     'status':'compared'})
    complete=len(used)==len(blocks)==len(reference)
    import json
    model_hash=hashlib.sha256(json.dumps(model,sort_keys=True,allow_nan=False,separators=(',',':')).encode()).hexdigest()
    return {'reference_sha256':hashlib.sha256(raw).hexdigest(),'model_sha256':model_hash,'source_name':path.name,
            'reference_count':len(reference),'model_count':len(blocks),'complete_coverage':complete,
            'orientation_pass':orientation,'reference_angles':list(reference_angles),
            'reference_metadata':metadata.report(),
            'coordinate_tolerance_m':coordinate_tolerance,'dimension_tolerance_m':dimension_tolerance,
            'grade_absolute':grade_absolute,'grade_relative':grade_relative,
            'reference_volume_m3':sum(v[3]*v[4]*v[5] for v,g in reference),
            'model_volume_m3':sum(b['dx']*b['dy']*b['dz'] for b in blocks),
            'numerical_pass':complete and orientation and all(r['passed'] for r in rows),'rows':rows,
            'independent_review_verified':False,'review_status':'PENDING external engineer provenance and sign-off'}
