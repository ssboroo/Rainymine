"""Declarative replay only. No Python, shell or arbitrary function execution."""
from copy import deepcopy
from .estimation import estimate_model,sample_support
from .geostat_tools import cap_analysis,cell_decluster,propose_classes

TOOLS={'validate','composite','estimate','cap_analysis','decluster','classification_proposal','contact_rbf','logged_strata','stockpile_plan','capacity_schedule','report'}


def validate_recipe(recipe):
    if not isinstance(recipe,dict) or set(recipe)-{'version','name','steps'} or recipe.get('version')!=1:raise ValueError('Workflow version 1 required')
    steps=recipe.get('steps',[])
    if not isinstance(steps,list) or not 1<=len(steps)<=20:raise ValueError('Workflow requires 1–20 steps')
    for i,step in enumerate(steps):
        if not isinstance(step,dict) or set(step)!={'tool','params'} or step['tool'] not in TOOLS or not isinstance(step['params'],dict):raise ValueError('Unsupported workflow step')
        if step['tool']=='report' and i!=len(steps)-1:raise ValueError('Report may only be the final step')
    return deepcopy(recipe)


def run_workflow(project,recipe,report_destination=None,cancel=None,progress=None):
    recipe=validate_recipe(recipe);candidate=deepcopy(project);log=[]
    for index,step in enumerate(recipe['steps']):
        if cancel and cancel():raise RuntimeError('Workflow cancelled; original project unchanged')
        tool,p=step['tool'],deepcopy(step['params'])
        if tool=='validate':candidate.validate();result={'valid':True}
        elif tool=='composite':result={'samples':len(sample_support(candidate,**p))}
        elif tool=='estimate':
            from .strata_model import sync_strata
            if set(p)-{'bounds','size','params','domain'}:raise ValueError('Unsupported estimate parameters')
            for key in ('schedule', 'optimization', 'joint_blend_schedule', 'stockpile_plan'):
                candidate.workspace.pop(key, None)
            model=estimate_model(candidate,**p,cancel=cancel);candidate.workspace['block_model']=model;result={'blocks':len(model['blocks'])}
            sync_strata(candidate)
        elif tool=='logged_strata':
            from .strata_model import build_strata
            candidate,result=build_strata(candidate,p,cancel=cancel)
        elif tool=='stockpile_plan':
            from .stockpile_plan import stockpile_plan
            from .core import project_text
            model = candidate.workspace.get("block_model")
            if not model:
                raise ValueError("Stockpile scheduling requires a current block model")
            plan = stockpile_plan(model, candidate.grade_unit, cancel=cancel, **p)
            candidate.workspace["stockpile_plan"] = plan
            project_text(candidate)
            result = {k:plan[k] for k in ("closing_t", "discounted_operating_cash_flow",
                                         "tonnage_balance_error", "metal_balance_error_t")}
        elif tool=='capacity_schedule':
            from .block_schedule import capacity_plan
            from .core import project_text
            from .strata_model import sync_strata
            sync_strata(candidate)
            model = candidate.workspace.get('block_model')
            if not model or set(p) != {'density', 'cutoff', 'mining', 'processing', 'periods'}:
                raise ValueError('Capacity schedule requires a current model and all five inputs')
            plan = capacity_plan(model, candidate.grade_unit, cancel=cancel, **p)
            candidate.workspace['schedule'] = plan
            project_text(candidate)
            result = dict(scheduled=len(plan['rows']), unscheduled=len(plan['unscheduled']),
                          unscheduled_t=plan['unscheduled_t'], period_balance=plan['period_balance'])
        elif tool=='cap_analysis':
            result=cap_analysis(sample_support(candidate,p.pop('composite_length',5)),**p)
        elif tool=='decluster':
            result=cell_decluster(sample_support(candidate,p.pop('composite_length',5)),**p)
        elif tool=='classification_proposal':
            model,result=propose_classes(candidate.workspace.get('block_model',{}),**p);candidate.workspace['block_model']=model
        elif tool=='contact_rbf':
            from .implicit_domains import contact_surface
            controls=candidate.workspace.get('contact_controls',[])
            mesh,result=contact_surface(controls,**p,cancel=cancel);mesh['contact_guide_surface']=True
            candidate.workspace['meshes']=[m for m in candidate.workspace.get('meshes',[]) if not m.get('contact_guide_surface')]+[mesh]
        else:
            if report_destination is None:raise ValueError('Report output folder must be selected outside the workflow recipe')
            from .ebmz_report import export_pack
            candidate.validate();result={'path':export_pack(candidate,p,report_destination,cancel or (lambda:False))}
        log.append({'step':index+1,'tool':tool,'result':result})
        if progress:progress(index+1,len(recipe['steps']))
    from .block_schedule import sync_schedules
    sync_schedules(candidate)
    candidate.validate()
    return candidate,log

def training_project(cancel=None):
    """Run the bundled numerical example on a detached project, never on user data."""
    import json
    import sys
    from pathlib import Path
    from .core import load_project, project_text
    from .strata_solids import build_solids
    root = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
    folder = root / "examples" / "advanced"
    recipe = json.loads((folder / "strata-workflow.json").read_text(encoding="utf-8"))
    if [s["tool"] for s in validate_recipe(recipe)["steps"]] != ["validate", "logged_strata", "capacity_schedule"]:
        raise ValueError("Unexpected sample workflow")
    project, _ = run_workflow(load_project(folder / "strata.rmine"), recipe, cancel=cancel)
    project, _ = build_solids(project, cancel=cancel)
    project_text(project)
    return project
