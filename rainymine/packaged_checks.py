"""Exercise offline dependency data and project I/O inside the frozen executable."""
from pathlib import Path
from tempfile import TemporaryDirectory
from .core import Project,Collar,save_project,load_project
from .data_tools import transform_project
from .geometry import write_dxf,read_dxf
from .estimation import Estimator,estimate_model
from .planning import optimize_schedule,haul_route,haul_capacity
from .benchmark import compare_reference

def verify_licensing():
    # Ephemeral test key only: never trusted by the application's public registry.
    import base64
    import hashlib
    import json
    import re
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    from .licensing import LicenseManager, StateStore, TRIAL_SECONDS, canonical
    from .license_ui import LicenseDialog
    from PySide6.QtWidgets import QDialog
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    now = [1800000000]
    with TemporaryDirectory() as folder:
        # Load the same registry that the installed app will use. Do not
        # activate a trial or touch the real user's license or registry.
        shipped = LicenseManager(StateStore(Path(folder)/'bundled', False),
                                 device='smoke-device', clock=lambda: now[0])
        assert shipped.keys and 'smoke' not in shipped.keys
        for name, encoded in shipped.keys.items():
            raw = base64.b64decode(encoded, validate=True)
            Ed25519PublicKey.from_public_bytes(raw)
            if re.fullmatch(r'rainy-[0-9a-f]{20}', name):
                assert name == 'rainy-' + hashlib.sha256(raw).hexdigest()[:20]
        manager = LicenseManager(StateStore(Path(folder), False), {'smoke': base64.b64encode(public).decode()}, 'smoke-device', lambda: now[0])
        assert manager.status().kind == 'not_started'
        assert manager.status(True).allowed
        now[0] += TRIAL_SECONDS
        assert not manager.status().allowed
        dialog = LicenseDialog(manager)
        assert not dialog.proceed.isEnabled()
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
        dialog.close()
        payload = {'schema': 1, 'product': 'RAINYMINE', 'key_id': 'smoke', 'license_id': 'packaged-smoke', 'customer': 'Smoke', 'device_id': manager.device, 'not_before': now[0], 'expires_at': now[0] + 86400}
        path = Path(folder) / 'smoke.rainylic'
        path.write_text(json.dumps({'payload': payload, 'signature': base64.b64encode(private.sign(canonical(payload))).decode()}))
        try:
            shipped.activate(path)
        except ValueError:
            assert shipped.status().kind == 'not_started'
        else:
            raise AssertionError('Bundled registry trusted an ephemeral test license')
        assert manager.activate(path).kind == 'licensed'
        assert manager.status().allowed
        # Exercise replacement and restart in an isolated test store.
        now[0] += 3600
        end = now[0] + 30*86400
        payload.update(license_id="packaged-renewal", not_before=now[0], expires_at=end)
        path.write_text(json.dumps(dict(payload=payload,
            signature=base64.b64encode(private.sign(canonical(payload))).decode())), encoding="utf-8")
        assert manager.activate(path).expires == end
        reopened = LicenseManager(StateStore(Path(folder), False), manager.keys,
                                  manager.device, clock=lambda: now[0])
        assert reopened.status().expires == end


def verify(project):
    verify_licensing()
    verify_native_kernels()
    verify_foundations()
    verify_linked_strata()
    from .cad import boolean_mesh
    from .mine_design import spiral_ramp,drill_ring
    from .formats import las_preview,read_dem
    from .large_view import preview_polydata
    import manifold3d as md
    import numpy as np
    def solid(position):
        output=md.Manifold.cube([2,2,2]).translate(position).to_mesh64()
        return {'name':'Smoke cube','vertices':np.asarray(output.vert_properties)[:,:3].tolist(),'faces':np.asarray(output.tri_verts).tolist()}
    union,report=boolean_mesh(solid([500000,5300000,1400]),solid([500001,5300000,1400]),'union')
    assert abs(report['volume_m3']-12)<1e-8
    ramp,line,ramp_info=spiral_ramp([500000,5300000],1400,1405,50,10,10)
    assert abs(line['points'][-1][2]-1405)<1e-8
    assert len(drill_ring([0,0,0],90,0,-60,60,5,20))==5
    with TemporaryDirectory() as folder:
        import laspy
        import rasterio
        from rasterio.transform import from_origin
        header=laspy.LasHeader(point_format=3,version='1.2');header.offsets=[500000,5300000,1400];header.scales=[.001]*3
        cloud=laspy.LasData(header);cloud.x=np.arange(8)+500000.;cloud.y=np.zeros(8)+5300000.;cloud.z=np.zeros(8)+1400.
        path=Path(folder)/'Монгол.laz';cloud.write(path);preview=las_preview(path,maximum=8)
        poly,origin=preview_polydata(preview);assert poly.GetNumberOfPoints()==8
        image=Path(folder)/'Монгол.tif'
        with rasterio.open(image,'w',driver='GTiff',width=3,height=3,count=1,dtype='float32',crs='EPSG:32648',transform=from_origin(500000,5300030,10,10)) as dataset:
            dataset.write(np.arange(9,dtype=np.float32).reshape(3,3),1)
        terrain,terrain_info=read_dem(image);assert len(terrain['faces'])==8
    from .open_exchange import write_omf,write_geopackage,read_geopackage,write_exchange_bundle
    from copy import deepcopy
    exchange_fixture=deepcopy(project);exchange_fixture.crs_code='EPSG:32648'  # Test-only synthetic CRS; never relabel the user's project.
    with TemporaryDirectory() as folder:
        root=Path(folder)
        assert write_omf(root/'Монгол.omf',exchange_fixture)['elements']>0
        assert write_geopackage(root/'Монгол.gpkg',exchange_fixture)['features']>0
        assert read_geopackage(root/'Монгол.gpkg','collars')['points']
        assert write_exchange_bundle(root/'Монгол.zip',exchange_fixture)['files']>=8
    from .dh_import import scan_sources,project_from_bundle,source_bytes
    with TemporaryDirectory() as folder:
        root=Path(folder);collar=root/'dh_collar.csv';assay=root/'dh_assay.csv'
        collar.write_text('id,companyholeid,easting,northing,elevation,maxdepth,azimuth,dip,datum,projection,zone,height_datum\n1,TEST,400000,6500000,100,10,360,-90,GDA94,UTM,51,EGM96\n',encoding='utf-8')
        assay.write_text('companyholeid,fromdepth,todepth,attributecolumn,attributevalue,units,dsc\nTEST,0,1,Au,-0.1,PPM,LDL\nTEST,1,2,Au,0,PPM,\n',encoding='utf-8')
        archive=scan_sources([collar,assay]);imported,report=project_from_bundle(archive,('dh_assay.csv','Au','PPM'))
        save_project(root/'dh.rmine',imported);restored=load_project(root/'dh.rmine')
        assert len(restored.assays)==1 and restored.assays[0].grade==0 and restored.collars[0].azimuth==0
        assert source_bytes(restored.workspace['dh_bundle'],'dh_assay.csv')==assay.read_bytes()
    from .engineering import rtc_buffer,morton_codes,oriented_core,density_composites
    from .block_store import write_block_parquet,read_block_model,scan_block_batches
    from .validation import validate_tables
    assert abs(float(rtc_buffer([[500000.001,5300000.001,1400]],[500000,5300000,1400])[0,0])-.001)<1e-8
    assert int(morton_codes([[1,1,1]])[0])==7
    assert abs(oriented_core(0,-90,45,0)['dip']-45)<1e-8
    assert density_composites([{'from_m':0,'to_m':1,'grade':2,'density':3}],1)[0]['grade']==2
    assert isinstance(validate_tables({}),list)
    with TemporaryDirectory() as folder:
        store=Path(folder)/'Монгол.parquet'
        write_block_parquet(store,project.workspace['block_model'],project.crs_code,project.grade_unit)
        restored,info=read_block_model(store)
        assert len(restored['blocks'])==len(project.workspace['block_model']['blocks'])
        assert sum(batch.num_rows for batch in scan_block_batches(store,columns=['row_id']))==len(restored['blocks'])
    from .srs_tools import blend_materials,lithology_composites,swath_rows,survey_doglegs
    blend=blend_materials([{'id':'low','tonnes':100,'grade':1,'cost_per_tonne':1},
                           {'id':'high','tonnes':100,'grade':3,'cost_per_tonne':5}],100,2,2)
    assert blend['feasible'] and abs(blend['total_cost']-300)<1e-6
    assert lithology_composites(project,10)
    assert survey_doglegs(project)
    assert swath_rows([{'xyz':[0,0,0],'grade':2,'support_m':1}],{'blocks':[]})[0]['sample_grade']==2
    from .implicit import implicit_surface
    from .optimization import economic_pit,pit_mesh
    from .estimation import make_blocks
    from .exchange import xlsx_to_csv,read_stl,write_stl
    import sys
    if sys.platform=='win32':
        import pyodbc
        assert isinstance(pyodbc.drivers(),list)
    samples=[{'xyz':[500000+x,5300000+y,1200+z],'grade':x/100}
             for x in (0,100) for y in (0,100) for z in (0,100)]
    implicit,metadata=implicit_surface(samples,[500000,5300000,1200,500100,5300100,1300],.5,9)
    assert implicit['faces'] and metadata['sample_count']==8
    blocks=make_blocks([500200,5300000,1200,500220,5300020,1240],[20,20,20])
    for b in blocks:b['grade']=10 if b['k']==0 else 0
    pit=economic_pit({'blocks':blocks},2.7,100,.9,3,12)
    assert pit['selected_indices']==[0,1]
    envelope=pit_mesh({'blocks':blocks},pit['selected_indices'])
    p=transform_project(Project(collars=[Collar('CONTROL',105,0,100,10)]),'EPSG:4326','EPSG:32648')
    assert abs(p.collars[0].x-500000)<1e-5
    with TemporaryDirectory() as folder:
        root=Path(folder);save_project(root/'蒙古.rmine',project);restored=load_project(root/'蒙古.rmine')
        assert len(restored.workspace['block_model']['blocks'])==len(project.workspace['block_model']['blocks'])
        geometry={'strings':[{'name':'TEST','closed':True,'points':[[0,0,0],[10,0,0],[10,10,0],[0,10,0]]}]}
        write_dxf(root/'roundtrip.dxf',geometry);result,_=read_dxf(root/'roundtrip.dxf');assert len(result['strings'])==1
        write_stl(root/'implicit.stl',implicit);assert len(read_stl(root/'implicit.stl')['faces'])==len(implicit['faces'])
        from openpyxl import Workbook
        wb=Workbook();wb.active.append(['x','y','z']);wb.active.append([1,2,3]);wb.save(root/'values.xlsx');wb.close()
        xlsx_to_csv(root/'values.xlsx',root/'values.csv','Sheet');assert '1,2,3' in (root/'values.csv').read_text(encoding='utf-8-sig')
    samples=[{'hole_id':'A','xyz':[-1,0,0],'grade':0},{'hole_id':'B','xyz':[1,0,0],'grade':2}]
    r=Estimator(samples,{'method':'kriging','minimum':2,'neighbors':2}).predict([0,0,0]);assert abs(r['grade']-1)<1e-9
    advanced=estimate_model(project,[500000,5300000,1200,500040,5300040,1240],[20,20,20],
        {'method':'kriging','minimum':2,'neighbors':4,'radii':[1000,1000,1000],
         'variogram_ranges':[300,200,100],'variogram_angles':[35,-10,15],
         'grid_angles':[35,-10,15],'discretization':[2,2,2],'composite_length':20})
    assert all(b['grade'] is not None for b in advanced['blocks'])
    assert advanced['discretization']==[2,2,2]
    extension=estimate_model(project,[500000,5300000,1200,500040,5300040,1240],[40,40,40],
        {'minimum':1,'neighbors':4,'radii':[1000]*3,'composite_length':20,'subblock_levels':1,
         'faults':[{'name':'SMOKE','point':[500020,5300000,1200],'normal':[1,0,0]}]})
    assert len(extension['blocks'])==8
    optimized=optimize_schedule([{'id':'A','tonnes':1,'process_tonnes':1,'value':10,'predecessors':[]}],1,1,1)
    assert optimized['optimal'] and len(optimized['rows'])==1
    assert haul_capacity(haul_route([[0,0,0],[1000,0,0]],10),40,2,20,30,3,1,1,8,.8)['fleet_tonnes_per_shift']==3072
    with TemporaryDirectory() as folder:
        reference=Path(folder)/'reference.csv';reference.write_text('x,y,z,grade\n0,0,0,1\n')
        comparison=compare_reference({'blocks':[{'x':0,'y':0,'z':0,'grade':1}]},reference)
        assert comparison['numerical_pass'] and not comparison['independent_review_verified']
    from PySide6.QtCharts import QChart,QChartView,QScatterSeries
    chart=QChart();series=QScatterSeries();series.append(0,1);chart.addSeries(series);chart.createDefaultAxes();view=QChartView(chart);view.resize(200,100);view.show();view.close()

    from .local_support import answer,render_selection,candidates,OUT_OF_SCOPE
    from .local_engine import LocalEngine,default_paths
    assert render_selection('{"topic_ids":["import"]}',candidates('CSV импорт'))[1]=='import'
    import os
    model=os.environ.get('RAINYMINE_AI_SMOKE_MODEL')
    if model:
        engine=LocalEngine(default_paths()[0],model)
        try:
            engine.start()
            text,topic=answer('CSV импортын алдааг яаж засах вэ?',engine)
            assert topic=='import' and 'CSV UTF-8' in text
            assert answer('Rainymine ашиглаад хайрын шүлэг бич',engine)==(OUT_OF_SCOPE,None)
        finally:engine.stop()
    return [implicit,envelope]


def verify_foundations():
    from .disk_model import DiskModel
    from .recovery import RecoveryStore
    from .acceptance_tools import stockpile_ledger,restore_planar_slip
    with TemporaryDirectory() as directory:
        root=Path(directory);recovery=RecoveryStore(root/'recovery','packaged')
        recovery.write(Project(name='Хадгалаагүй'))
        restored,_=recovery.read(recovery.path);assert restored.name=='Хадгалаагүй'
        path=root/'blocks.rmdb';DiskModel.create(path,[500000,5300000,1400],[2,2,2],[10,10,10],'EPSG:32648','%',2.7)
        with DiskModel(path) as store:
            result=store.estimate_idw([[500005,5300005,1405,2]],100,1,1)
            assert result['estimated']==8
            assert abs(store.totals()['contained_metal_tonnes']-432)<1e-8
            store.edit(0,1,2.7,'smoke');assert store.undo();assert store.undo(True)
            store.export_bundle(root/'blocks.zip')
        from .project_pack import export_project_pack,import_project_pack
        project=Project(name='Portable smoke',crs_code='EPSG:32648',grade_unit='%')
        project.workspace['disk_block_stores']=[str(path)]
        export_project_pack(root/'portable.rmpack',project)
        portable,project_path,_=import_project_pack(root/'portable.rmpack',root/'restored')
        with DiskModel(portable.workspace['disk_block_stores'][0]) as store:assert store.count()==8
        assert project_path.is_file()
    ledger=stockpile_ledger([dict(period=1,pile='A',received_t=100,received_grade=2,reclaimed_t=50,capacity_t=200)],'%',100,200)
    assert abs(ledger['metal_balance_error_t'])<1e-10
    restored=restore_planar_slip([[1,0,20]],[dict(point=[0,0,0],normal=[1,0,0],slip=[0,0,10])])
    assert restored[0,2]==10


def verify_linked_strata():
    """Check SciPy triangulation, clipped solids and planned-hole picks in the EXE."""
    from .core import Lithology
    from .strata_analysis import predict_hole
    from .strata_model import build_strata
    from .strata_solids import build_solids
    sample = Project()
    for i, (x, y) in enumerate(((0, 0), (10, 0), (0, 10), (10, 10))):
        name = str(i)
        sample.collars.append(Collar(name, x, y, 10, 10))
        sample.lithology.extend([Lithology(name, 0, 4, "A"), Lithology(name, 4, 10, "B")])
    model, _ = build_strata(sample, dict(order=["A", "B"], bounds=[0, 0, 0, 10, 10, 10],
                                          size=[5, 5, 2]))
    solid, rows = build_solids(model)
    assert abs(rows[0]["solid_m3"]-400) < 1e-7
    assert abs(rows[1]["solid_m3"]-600) < 1e-7
    intervals = predict_hole(solid, Collar("plan", 5, 5, 10, 10))
    assert len(intervals) == 2 and abs(intervals[0]["to_m"]-4) < 1e-7


def verify_professional_ui(window):
    """Real native renderer/box-widget checks, including frozen and installed EXEs."""
    import vtk
    import numpy as np
    from PySide6.QtWidgets import QApplication
    from .large_view import LargePreviewFactory
    from .ribbon import RibbonButton
    from .workflow import training_project
    from .schedule_ui import ScheduleDialog
    for index in range(window.ribbon.count()):
        commands = window.ribbon.widget(index).findChildren(RibbonButton)
        assert commands and all(b.property("iconKind") and not b.icon().isNull() for b in commands)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "Давхарга ба хуваарь.rmine"
        save_project(path, training_project())
        from .strata_review import grade_review
        from .implicit_domains import logged_surface
        from .stockpile_plan import stockpile_plan
        sample = load_project(path)
        plan = sample.workspace["schedule"]
        review = grade_review(sample, 5, 10)
        assert len(review["summary"]) == 3
        assert all(row["predicted"] for row in review["summary"])
        model = sample.workspace["block_model"]
        mesh, report = logged_surface(sample, "Хүдэржилт", model["bounds"], kernel="linear",
                                      support_m=30, resolution=13)
        assert report["contact_count"] and mesh["faces"]
        rom = stockpile_plan(model, sample.grade_unit, density=2.7, cutoff=5, mining=20000,
                             processing=5000, periods=8, haul=30000, storage=15000, reclaim=4000,
                             price=100000, recovery=.9, mining_cost=2, milling_cost=3,
                             haul_cost=.5, discount=.1)
        assert rom["all_ore_processed"] and abs(rom["metal_balance_error_t"]) < 1e-8
        assert len(plan["rows"]) == 40 and not plan["unscheduled"]
        assert sum(r["mined_t"] for r in plan["period_balance"]) == 38000
        assert sum(r["feed_t"] for r in plan["period_balance"]) == 12000
        report = ScheduleDialog(window, plan)
        report.show()
        QApplication.processEvents()
        assert report.tabs.widget(0).model().rowCount() == 8
        report.close()
        report.deleteLater()
        from .device_check import desktop_snapshot, run_device_check, save_report
        from .device_ui import DeviceDialog
        import json
        diagnostics = run_device_check(desktop_snapshot(window))
        assert len(diagnostics["checks"]) == 6
        assert all(c["status"] == "passed" for c in diagnostics["checks"] if c["key"] != "graphics")
        if diagnostics["display"]["opengl"].get("renderer") and diagnostics["display"]["opengl"].get("version"):
            assert diagnostics["checks_passed"]
        assert not diagnostics["production_approved"]
        save_report(Path(folder) / "device.json", diagnostics)
        save_report(Path(folder) / "device.html", diagnostics)
        assert json.loads((Path(folder) / "device.json").read_text(encoding="utf-8")) == diagnostics
        dialog = DeviceDialog(window, diagnostics)
        dialog.show()
        QApplication.processEvents()
        assert "38,000 t" in dialog.preview.toPlainText()
        dialog.close()
        dialog.deleteLater()
    payload={'kind':'blocks','xyz':np.array([[500000.,5300000.,1400.],[500020.,5300000.,1400.]]),
             'sizes':np.array([[10.,10.,10.],[10.,10.,10.]]),'grade':np.array([1.,2.]),
             'source_index':np.array([100,200],dtype=np.int64),'source_points':2,'matched_before_sampling':2,
             'stride':1,'grid_angles':[35.,-10.,15.]}
    dialog=LargePreviewFactory.show(window,payload,'Smoke native GPU instancing')
    try:
        QApplication.processEvents()
        poly,origin,renderer,mapper,actor,widget,data,lookup,legend=dialog.pipeline
        assert isinstance(mapper,vtk.vtkGlyph3DMapper) and mapper.GetUseSelectionIds()
        assert mapper.GetLookupTable() == lookup and legend.GetLookupTable() == lookup
        widget.GetRenderWindow().Render()
        capture=vtk.vtkWindowToImageFilter();capture.SetInput(widget.GetRenderWindow());capture.ReadFrontBufferOff();capture.Update()
        assert capture.GetOutput().GetNumberOfPoints()>0
    finally:
        dialog.close()
        QApplication.processEvents()
    assert not window._preview_dialogs
    previous=window.active_layer
    key=next((key for key in window.scene.actors if key.startswith('mesh_')),None)
    if key:
        window.active_layer=key;window.start_gizmo();QApplication.processEvents()
        box,representation,controls,mesh_actor=window._gizmo
        transform=vtk.vtkTransform();transform.Translate(3.,0.,0.);representation.SetTransform(transform);box.InvokeEvent('InteractionEvent')
        assert mesh_actor.GetUserTransform() is not None
        assert abs(mesh_actor.GetUserTransform().GetPosition()[0]-3)<1e-7
        controls.close();QApplication.processEvents();assert window._gizmo is None
    window.active_layer=previous


def verify_native_kernels():
    import numpy as np
    from .native_engine import pseudoflow,rust_predictions
    from .fault_network import FaultNetwork
    selected,report=pseudoflow([5.,-2.],[(0,1)])
    assert selected.tolist()==[True,True] and report['net_value']==3.
    samples=[{'xyz':[float(i),0.,0.],'grade':2.,'hole_id':str(i)} for i in range(4)]
    estimator=Estimator(samples,{'method':'kriging','minimum':2,'neighbors':4})
    actual=rust_predictions(estimator,[[1.5,1.,0.]])[0]
    reference=estimator.predict([1.5,1.,0.])
    assert abs(actual['grade']-reference['grade'])<1e-9
    assert abs(actual['variance']-reference['variance'])<1e-9
    assert FaultNetwork([{'name':'Smoke','point':[0,0,0],'normal':[1,0,0]}]).classify([[-1,0,0],[1,0,0]]).tolist()==[0,1]
