"""VTK 3D scene; all coordinates are shifted around the local origin."""
import math
import colorsys
import os
from pathlib import Path
import vtk
import numpy as np
from .spatial import model_basis
from .core import Trajectory


def rock_color(index):
    """Stable categorical palette shared with the section and logs."""
    palette = ((.12, .48, .49), (.90, .57, .20), (.43, .41, .68), (.73, .34, .25),
               (.36, .61, .34), (.17, .46, .68), (.72, .39, .61), (.55, .40, .28))
    if index < len(palette):
        return palette[index]
    return colorsys.hsv_to_rgb((index * .618034) % 1, .55, .79)


def readable_text(prop):
    """Use an installed Unicode font for Mongolian Ө/Ү in VTK annotations."""
    candidates = (Path(os.environ.get('WINDIR', 'C:/Windows'))/'Fonts'/'segoeui.ttf',
                  Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
                  Path('/System/Library/Fonts/Supplemental/Arial Unicode.ttf'))
    for font in candidates:
        if font.is_file():
            prop.SetFontFamily(vtk.VTK_FONT_FILE)
            prop.SetFontFile(str(font))
            break
    prop.SetColor(.09, .16, .23)
    prop.ShadowOff()
class Scene:
    def __init__(self,window):
        self.window=window;self.renderer=vtk.vtkRenderer();window.AddRenderer(self.renderer)
        self.renderer.SetBackground(.035,.055,.09);self.renderer.SetBackground2(.10,.15,.22);self.renderer.GradientBackgroundOn()
        self.block_highlight=None;self.selected_hole=None;self.cell_holes=[];self.mode='assay';self.project=None;self.origin=(0,0,0);self.sources={};self.actors={};self.labels=[]
        self.base_properties={};self.selection_pipeline=[];self.section=None;self.pipeline=[];self.paths={};self.grade_max=1
        light=vtk.vtkLight();light.SetLightTypeToHeadlight();self.renderer.AddLight(light)
        self.renderer.GetActiveCamera().ParallelProjectionOn()
        self.lut=vtk.vtkLookupTable();self.lut.SetNumberOfTableValues(256);self.lut.SetNanColor(.45,.5,.6,1)
        self.lut.SetBelowRangeColor(.4,.45,.55,1);self.lut.UseBelowRangeColorOn()
        for i in range(256):
            t=i/255
            self.lut.SetTableValue(i,*colorsys.hsv_to_rgb((1-t)*2/3,.85,.95),1)
        self.lut.Build()
        self.grade_lut = self.lut
        self.legend=vtk.vtkScalarBarActor();self.legend.SetLookupTable(self.lut);self.legend.SetNumberOfLabels(5)
        self.legend.SetWidth(.11);self.legend.SetHeight(.35);self.legend.SetPosition(.85,.12)
        self.legend.SetUnconstrainedFontSize(True)
        self.legend.GetTitleTextProperty().SetFontSize(14)
        self.legend.GetLabelTextProperty().SetFontSize(12)
        self.legend.GetTitleTextProperty().ItalicOff()
        self.legend.GetLabelTextProperty().ItalicOff()
        self.legend.GetLabelTextProperty().SetColor(.8,.86,.94)
        self.legend.GetTitleTextProperty().SetColor(.8,.86,.94)
        self.renderer.AddActor2D(self.legend)
        self.marker=None;self.cutaway=False;self.cutaway_pipeline=[];self.coordinate_grid=None;self.presentation_enabled=False;self.coordinate_text=None
        self.disk_overlay=None

    def local(self,p):return tuple(p[i]-self.origin[i] for i in range(3))

    def polyline(self,points,lines,scalars,trajectory,start,end,value):
        samples=trajectory.sample(start,end,step=max(5,trajectory.collar.depth/80))
        for (_,p),(_,q) in zip(samples,samples[1:]):
            a=points.InsertNextPoint(*self.local(p));b=points.InsertNextPoint(*self.local(q))
            lines.InsertNextCell(2);lines.InsertCellPoint(a);lines.InsertCellPoint(b);scalars.InsertNextValue(value);self.cell_holes.append(trajectory.collar.hole_id)

    def load(self,project):
        project.validate();self.clear_disk_overlay(render=False);self.project=project;self.cell_holes=[]
        if self.block_highlight:self.renderer.RemoveActor(self.block_highlight);self.block_highlight=None
        self.selected_hole=None
        for actor in self.actors.values():self.renderer.RemoveActor(actor)
        for actor in self.labels:self.renderer.RemoveActor(actor)
        self.actors={};self.sources={};self.labels=[];self.paths={}
        coords=[(h.x,h.y,h.z) for h in project.collars]+[tuple(p) for p in project.surface]
        if not coords:
            coords=[(b['x'],b['y'],b['z']) for b in project.workspace.get('block_model',{}).get('blocks',[])]
            coords.extend(p for mesh in project.workspace.get('meshes',[]) for p in mesh['vertices'])
            coords.extend(p for string in project.workspace.get('strings',[]) for p in string['points'])
        self.origin=tuple(sum(p[i] for p in coords)/len(coords) for i in range(3)) if coords else (0,0,0)
        rocks = {a.rock for a in project.lithology}
        rocks.update(b["lithology"] for b in project.workspace.get("block_model", {}).get("blocks", [])
                     if isinstance(b.get("lithology"), str))
        rock_codes={name:i+1 for i,name in enumerate(sorted(rocks))}
        self.rock_codes = rock_codes
        if not rock_codes and self.mode == "lithology":
            self.mode = "assay"
        self.lut = self.grade_lut
        if self.mode == "lithology" and rock_codes:
            self.lut = vtk.vtkLookupTable()
            self.lut.SetNumberOfTableValues(len(rock_codes))
            self.lut.IndexedLookupOn()
            self.lut.SetNanColor(.72, .77, .81, 1)
            for name, code in rock_codes.items():
                self.lut.SetTableValue(code-1, *rock_color(code-1), 1)
                self.lut.SetAnnotation(vtk.vtkVariant(float(code)), name)
            self.lut.Build()
            readable_text(self.legend.GetAnnotationTextProperty())
        self.legend.SetLookupTable(self.lut)
        block_grades=[b['grade'] for b in project.workspace.get('block_model',{}).get('blocks',[]) if b.get('grade') is not None]
        self.grade_max=max(1,len(rock_codes)) if self.mode=='lithology' else max(1,max((a.grade for a in project.assays),default=1),max(block_grades,default=1))
        self.lut.SetTableRange(0,self.grade_max);self.legend.SetTitle('Lithology' if self.mode=='lithology' else project.grade_unit)
        points=vtk.vtkPoints();points.SetDataTypeToDouble();lines=vtk.vtkCellArray();scalars=vtk.vtkFloatArray()
        scalars.SetName('rock_code' if self.mode == "lithology" else 'grade')
        collars=vtk.vtkPoints();collars.SetDataTypeToDouble()
        assays={};surveys={}
        for station in project.surveys:surveys.setdefault(station.hole_id,[]).append(station)
        for a in (project.lithology if self.mode=='lithology' else project.assays):assays.setdefault(a.hole_id,[]).append(a)
        for h in project.collars:
            tr=Trajectory(h,surveys.get(h.hole_id,[]));self.paths[h.hole_id]=tr
            collars.InsertNextPoint(*self.local((h.x,h.y,h.z)))
            previous=0
            for a in sorted(assays.get(h.hole_id,[]),key=lambda a:a.from_m):
                if a.from_m>previous:self.polyline(points,lines,scalars,tr,previous,a.from_m,-1)
                self.polyline(points,lines,scalars,tr,a.from_m,a.to_m,rock_codes[a.rock] if self.mode=='lithology' else a.grade);previous=a.to_m
            if previous<h.depth:self.polyline(points,lines,scalars,tr,previous,h.depth,-1)
        poly=vtk.vtkPolyData();poly.SetPoints(points);poly.SetLines(lines);poly.GetCellData().SetScalars(scalars)
        hole_indices=vtk.vtkIntArray();hole_indices.SetName('hole_index');lookup={h.hole_id:i for i,h in enumerate(project.collars)}
        for name in self.cell_holes:hole_indices.InsertNextValue(lookup[name])
        poly.GetCellData().AddArray(hole_indices)
        self.sources['holes']=poly
        mapper=vtk.vtkPolyDataMapper();mapper.SetInputData(poly);mapper.SetLookupTable(self.lut);mapper.SetScalarRange(0,self.grade_max);mapper.SetScalarModeToUseCellData()
        actor=vtk.vtkActor();actor.SetMapper(mapper);actor.GetProperty().SetLineWidth(4)
        self.renderer.AddActor(actor);self.actors['holes']=actor
        cp=vtk.vtkPolyData();cp.SetPoints(collars)
        vertices=vtk.vtkVertexGlyphFilter();vertices.SetInputData(cp);vertices.Update()
        collar_ids=vtk.vtkIntArray();collar_ids.SetName('hole_index')
        for i in range(len(project.collars)):collar_ids.InsertNextValue(i)
        vertices.GetOutput().GetCellData().AddArray(collar_ids)
        self.sources['collars']=vertices.GetOutput()
        cm=vtk.vtkPolyDataMapper();cm.SetInputData(vertices.GetOutput())
        ca=vtk.vtkActor();ca.SetMapper(cm);ca.GetProperty().SetColor(.8,.9,1);ca.GetProperty().SetPointSize(7)
        self.renderer.AddActor(ca);self.actors['collars']=ca
        if len(project.collars)<=200:
            for h in project.collars:
                text=vtk.vtkBillboardTextActor3D();text.SetInput(h.hole_id);p=self.local((h.x,h.y,h.z));text.SetPosition(p[0],p[1],p[2]+4)
                text.GetTextProperty().SetFontSize(13);readable_text(text.GetTextProperty());text.GetTextProperty().SetOrientation(90)
                text.GetTextProperty().SetBackgroundColor(.96,.98,1.)
                text.GetTextProperty().SetBackgroundOpacity(.8)
                self.renderer.AddActor(text);self.labels.append(text)
        if project.surface:
            sp=vtk.vtkPoints();sp.SetDataTypeToDouble()
            for p in project.surface:sp.InsertNextPoint(*self.local(p))
            surf=vtk.vtkPolyData();surf.SetPoints(sp)
            delaunay=vtk.vtkDelaunay2D();delaunay.SetInputData(surf);delaunay.SetTolerance(0.00001);delaunay.Update()
            self.sources['surface']=delaunay.GetOutput()
            sm=vtk.vtkPolyDataMapper();sm.SetInputData(delaunay.GetOutput());sm.ScalarVisibilityOff()
            sa=vtk.vtkActor();sa.SetMapper(sm);sa.GetProperty().SetColor(.33,.47,.39);sa.GetProperty().SetOpacity(.4)
            sa.GetProperty().EdgeVisibilityOn();sa.GetProperty().SetEdgeColor(.17,.27,.23)
            self.renderer.AddActor(sa);self.actors['surface']=sa
        self.add_workspace(project.workspace)
        if self.marker:self.marker.EnabledOff();self.marker=None
        if self.window.GetInteractor():
            axes=vtk.vtkAxesActor();self.marker=vtk.vtkOrientationMarkerWidget();self.marker.SetOrientationMarker(axes)
            self.marker.SetInteractor(self.window.GetInteractor());self.marker.SetViewport(0,0,.18,.18);self.marker.EnabledOn();self.marker.InteractiveOff()
        self.base_properties={key:{'color':list(actor.GetProperty().GetColor()),'opacity':actor.GetProperty().GetOpacity()} for key,actor in self.actors.items()}
        self.set_section(None,render=False);self.apply_styles();self.update_presentation();self.reset();self.apply_render_controls()

    def add_workspace(self,workspace):
        for index,s in enumerate(workspace.get('strings',[])):
            pts=vtk.vtkPoints();pts.SetDataTypeToDouble();lines=vtk.vtkCellArray();pp=s['points']+(s['points'][:1] if s.get('closed') else [])
            lines.InsertNextCell(len(pp))
            for p in pp:lines.InsertCellPoint(pts.InsertNextPoint(*self.local(p)))
            poly=vtk.vtkPolyData();poly.SetPoints(pts);poly.SetLines(lines)
            self.add_poly('string_'+str(index),poly,(.84,.1,.42) if s.get("planned_hole") else (.95,.75,.3),line=True)
        for index,m in enumerate(workspace.get('meshes',[])):
            pts=vtk.vtkPoints();pts.SetDataTypeToDouble();faces=vtk.vtkCellArray()
            for p in m['vertices']:pts.InsertNextPoint(*self.local(p))
            for face in m['faces']:
                faces.InsertNextCell(3)
                for i in face:faces.InsertCellPoint(i)
            poly=vtk.vtkPolyData();poly.SetPoints(pts);poly.SetPolys(faces)
            color = (.92,.24,.42) if m.get('role')=='fault_guide' else (.52,.65,.83)
            if m.get("role") == "logged_contact":
                color = rock_color(self.rock_codes.get(m.get("below"), 1)-1)
            if m.get("role") == "strata_solid":
                color = rock_color(self.rock_codes.get(m.get("domain"), 1)-1)
            self.add_poly('mesh_'+str(index),poly,color,opacity=.25 if m.get('role')=='fault_guide' else .45)
        model=workspace.get('block_model')
        if model:
            basis=model_basis(model);pivot=np.asarray(model.get('grid_origin',model['bounds'][:3]))
            pts=vtk.vtkPoints();pts.SetDataTypeToDouble();faces=vtk.vtkCellArray();values=vtk.vtkFloatArray()
            values.SetName('rock_code' if self.mode == "lithology" else 'grade')
            block_ids=vtk.vtkIntArray();block_ids.SetName('block_index')
            exposed=None
            if self.mode != 'lithology' and workspace.get('block_display')=='exposed':
                from .engineering import exposed_block_faces
                exposed=exposed_block_faces(model['blocks'])
            for block_index,b in enumerate(model['blocks']):
                value = self.rock_codes.get(b.get("lithology")) if self.mode == "lithology" else b.get("grade")
                if (value is None and not workspace.get('render_options',{}).get('show_null_blocks',False)) or (exposed is not None and not exposed[block_index]):continue
                scalar = float("nan") if value is None else value
                world=np.array([b['x'],b['y'],b['z']]);grid_center=pivot+(world-pivot)@basis
                center=self.local(world);dims=[b['dx'],b['dy'],b['dz']]
                if workspace.get('block_display','slices')=='slices':
                    bounds=model['bounds'];planes=workspace.get('block_slice_positions',[(bounds[i]+bounds[i+3])/2 for i in range(3)])
                    for axis in range(3):
                        if not grid_center[axis]-dims[axis]/2<=planes[axis]<grid_center[axis]+dims[axis]/2:continue
                        axes=[i for i in range(3) if i!=axis];start=pts.GetNumberOfPoints()
                        for u,v in ((-1,-1),(1,-1),(1,1),(-1,1)):
                            p=list(grid_center);p[axis]=planes[axis];p[axes[0]]+=u*dims[axes[0]]/2;p[axes[1]]+=v*dims[axes[1]]/2;pts.InsertNextPoint(*self.local(pivot+(np.asarray(p)-pivot)@basis.T))
                        faces.InsertNextCell(4)
                        for i in range(4):faces.InsertCellPoint(start+i)
                        values.InsertNextValue(scalar);block_ids.InsertNextValue(block_index)
                else:
                    start=pts.GetNumberOfPoints()
                    for x,y,z in ((-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),(-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)):
                        offset=np.array([x*b['dx']/2,y*b['dy']/2,z*b['dz']/2])@basis.T
                        pts.InsertNextPoint(*(np.asarray(center)+offset))
                    for face_index,face in enumerate(((0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7))):
                        if exposed is not None and face_index not in exposed[block_index]:continue
                        faces.InsertNextCell(4)
                        for i in face:faces.InsertCellPoint(start+i)
                        values.InsertNextValue(scalar);block_ids.InsertNextValue(block_index)
            poly=vtk.vtkPolyData();poly.SetPoints(pts);poly.SetPolys(faces);poly.GetCellData().SetScalars(values);poly.GetCellData().AddArray(block_ids)
            self.add_poly('blocks',poly,(.4,.8,.7),opacity=1.,scalar=True)

    def highlight_blocks(self,indices,maximum=2000):
        if self.block_highlight:self.renderer.RemoveActor(self.block_highlight);self.block_highlight=None
        blocks=self.project.workspace.get('block_model',{}).get('blocks',[])
        if type(maximum) is not int or maximum<1:raise ValueError('Positive highlight budget required')
        selected=list(dict.fromkeys(indices))[:maximum]
        if not selected:self.window.Render();return 0
        if any(type(i) is not int or not 0<=i<len(blocks) for i in selected):raise ValueError('Invalid selection source index')
        basis=model_basis(self.project.workspace['block_model']);points=vtk.vtkPoints();points.SetDataTypeToDouble();lines=vtk.vtkCellArray()
        signs=[(-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),(-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)]
        for index in selected:
            b=blocks[index];offset=points.GetNumberOfPoints();size=np.array([b[k] for k in ('dx','dy','dz')]);centre=np.array(self.local([b[k] for k in 'xyz']))
            for sign in signs:points.InsertNextPoint(*(centre+(np.array(sign)*size/2)@basis.T))
            for a,c in ((0,1),(1,2),(2,3),(3,0),(4,5),(5,6),(6,7),(7,4),(0,4),(1,5),(2,6),(3,7)):
                lines.InsertNextCell(2);lines.InsertCellPoint(offset+a);lines.InsertCellPoint(offset+c)
        poly=vtk.vtkPolyData();poly.SetPoints(points);poly.SetLines(lines);mapper=vtk.vtkPolyDataMapper();mapper.SetInputData(poly)
        if self.section:mapper.SetInputConnection(self.clip_poly(poly,self.section,selection=True).GetOutputPort())
        actor=vtk.vtkActor();actor.SetMapper(mapper);actor.PickableOff();actor.GetProperty().SetColor(.95,.1,.45);actor.GetProperty().SetLineWidth(3)
        from .render_controls import clip_actor
        clip_actor(self,actor);self.renderer.AddActor(actor);self.block_highlight=actor;self.window.Render();return len(selected)

    def show_disk_overlay(self, payload, name, hidden_note, *, reset_camera=True):
        from pyproj import CRS
        from .large_view import DiskWorkspaceOverlay
        if self.project is None or not self.project.crs_code:
            raise ValueError('Projected metre project CRS required for disk overlay')
        reference = CRS.from_user_input(self.project.crs_code)
        if (not reference.is_projected
                or any(abs(a.unit_conversion_factor - 1) > 1e-9 for a in reference.axis_info[:2])
                or CRS.from_user_input(payload['crs']) != reference
                or payload['grade_unit'] != self.project.grade_unit):
            raise ValueError('Disk overlay CRS / grade unit must match project settings')
        # Construct first; a rejected or failed read must leave the prior view.
        overlay = DiskWorkspaceOverlay(payload, self.origin, name, hidden_note)
        self.clear_disk_overlay(render=False)
        overlay.attach(self.renderer)
        self.disk_overlay = overlay
        self.sync_disk_overlay()
        if reset_camera:
            self.reset()
        else:
            self.window.Render()

    def bind_disk_camera_lod(self, style):
        """Observe actual camera motion, not a button press used for picking."""
        def moving(obj, event):
            if self.disk_overlay is not None and self.disk_overlay.set_motion(True):
                self.window.Render()

        def stopped(obj, event):
            if self.disk_overlay is not None and self.disk_overlay.set_motion(False):
                self.window.Render()

        style.AddObserver('InteractionEvent', moving)
        style.AddObserver('EndInteractionEvent', stopped)

    def clear_disk_overlay(self, render=True):
        if self.disk_overlay is not None:
            self.disk_overlay.detach(self.renderer)
            self.disk_overlay = None
            if render:
                self.reset()

    def sync_disk_overlay(self):
        # Clipping a glyph-centre polydata as if it contained block faces
        # would give misleading sections. Hide the snapshot while clipping.
        if self.disk_overlay is not None:
            from .render_controls import options
            clipped = (self.section is not None or self.cutaway
                       or options(self.project.workspace)['clip_bounds'] is not None)
            self.disk_overlay.set_visible(not clipped)

    def apply_render_controls(self):
        from .render_controls import apply_render_options
        apply_render_options(self)
        self.sync_disk_overlay()

    def add_poly(self,key,poly,color,opacity=1.,line=False,scalar=False):
        mapper=vtk.vtkPolyDataMapper();mapper.SetInputData(poly)
        if scalar:mapper.SetLookupTable(self.lut);mapper.SetScalarRange(0,self.grade_max);mapper.SetScalarModeToUseCellData()
        else:mapper.ScalarVisibilityOff()
        actor=vtk.vtkActor();actor.SetMapper(mapper);actor.GetProperty().SetColor(*color);actor.GetProperty().SetOpacity(opacity);actor.GetProperty().SetAmbient(.6);actor.GetProperty().SetDiffuse(.4)
        if line:actor.GetProperty().SetLineWidth(3)
        self.sources[key]=poly;self.actors[key]=actor;self.renderer.AddActor(actor)

    def reset(self):
        camera=self.renderer.GetActiveCamera();camera.SetPosition(1,-1,1);camera.SetFocalPoint(0,0,0);camera.SetViewUp(0,0,1)
        self.fit_geometry();self.renderer.ResetCameraClippingRange();self.window.Render()

    def view(self,name):
        camera=self.renderer.GetActiveCamera();focus=camera.GetFocalPoint();distance=max(1,camera.GetDistance())
        direction={'top':(0,0,1),'north':(0,-1,0),'east':(1,0,0)}.get(name,(1,-1,1))
        camera.SetPosition(*(focus[i]+direction[i]*distance for i in range(3)))
        camera.SetViewUp(*( (0,1,0) if name=='top' else (0,0,1)))
        self.fit_geometry();self.window.Render()

    def set_section(self,section,render=True):
        """Clip to a true vertical slab. Angle is normal azimuth north clockwise."""
        self.section=section;self.pipeline=[]
        for label in self.labels:label.SetVisibility(section is None and self.actors['holes'].GetVisibility())
        for name,poly in self.sources.items():
            mapper=self.actors[name].GetMapper()
            if section is None:mapper.SetInputData(poly);continue
            mapper.SetInputConnection(self.clip_poly(poly,section).GetOutputPort())
        self.apply_cutaway()
        self.apply_render_controls()
        self.select(self.selected_hole,render=False)
        if render:self.window.Render()

    def visible(self,name,value):
        if name in self.actors:self.actors[name].SetVisibility(value)
        if name=='holes':
            if 'selected' in self.actors:self.actors['selected'].SetVisibility(value)
            for label in self.labels:label.SetVisibility(value and self.section is None)
        self.update_legend()
        self.window.Render()

    def select(self,hole_id,render=True):
        self.selected_hole=hole_id
        if 'selected' in self.actors:self.renderer.RemoveActor(self.actors.pop('selected'))
        self.selection_pipeline=[]
        if hole_id in self.paths:
            pts=vtk.vtkPoints();pts.SetDataTypeToDouble();cells=vtk.vtkCellArray();tr=self.paths[hole_id];samples=tr.sample()
            cells.InsertNextCell(len(samples))
            for _,p in samples:cells.InsertCellPoint(pts.InsertNextPoint(*self.local(p)))
            poly=vtk.vtkPolyData();poly.SetPoints(pts);poly.SetLines(cells)
            mapper=vtk.vtkPolyDataMapper()
            if self.section:mapper.SetInputConnection(self.clip_poly(poly,self.section,selection=True).GetOutputPort())
            else:mapper.SetInputData(poly)
            a=vtk.vtkActor();a.SetMapper(mapper);a.GetProperty().SetColor(.95,.12,.45);a.GetProperty().SetLineWidth(7)
            # Selection uses the same slab and layer visibility as its source.
            a.PickableOff();a.SetVisibility(self.actors['holes'].GetVisibility());self.renderer.AddActor(a);self.actors['selected']=a
        if 'selected' in self.actors:
            from .render_controls import clip_actor
            clip_actor(self,self.actors['selected'])
        if render:self.window.Render()

    def clip_poly(self,poly,section,selection=False):
        az,offset,width=section;normal=(math.sin(math.radians(az)),math.cos(math.radians(az)),0);pipeline=poly
        for sign in (1,-1):
            plane=vtk.vtkPlane();plane.SetNormal(*(sign*n for n in normal));plane.SetOrigin(*(n*(offset-sign*width/2) for n in normal))
            clip=vtk.vtkClipPolyData();clip.SetClipFunction(plane);clip.SetValue(0)
            if isinstance(pipeline,vtk.vtkPolyData):clip.SetInputData(pipeline)
            else:clip.SetInputConnection(pipeline.GetOutputPort())
            (self.selection_pipeline if selection else self.pipeline).extend([plane,clip]);pipeline=clip
        return pipeline

    def apply_styles(self):
        for key,style in self.project.workspace.get('layer_styles',{}).items():
            if key not in self.actors:continue
            actor=self.actors[key];prop=actor.GetProperty();self.visible(key,style.get('visible',True))
            prop.SetOpacity(style.get('opacity',self.base_properties.get(key,{}).get('opacity',1.)))
            mode=style.get('representation','surface')
            {'surface':prop.SetRepresentationToSurface,'wireframe':prop.SetRepresentationToWireframe,'points':prop.SetRepresentationToPoints}[mode]()
            color=style.get('color')
            actor.GetMapper().SetScalarVisibility(color is None and key in ('holes','blocks'))
            prop.SetColor(*(color if color is not None else self.base_properties.get(key,{}).get('color',[.5,.6,.8])))
        self.update_legend()

    def update_legend(self):
        self.legend.SetVisibility(any(self.actors[k].GetVisibility() and self.actors[k].GetMapper().GetScalarVisibility() for k in ('holes','blocks') if k in self.actors))

    def identify(self,actor,cell_id):
        if cell_id<0:return None
        key=next((k for k,a in self.actors.items() if a==actor),None)
        if key is None or key=='selected':return None
        mapper=actor.GetMapper();mapper.Update();poly=mapper.GetInput()
        if cell_id>=poly.GetNumberOfCells():return None
        data=poly.GetCellData();hole=data.GetArray('hole_index');block=data.GetArray('block_index')
        if hole is not None:
            index=int(hole.GetTuple1(cell_id))
            return {'layer':key,'hole_id':self.project.collars[index].hole_id}
        if block is not None:
            index=int(block.GetTuple1(cell_id));return {'layer':key,'block_index':index,**self.project.workspace['block_model']['blocks'][index]}
        return {'layer':key,'cell_id':cell_id}

    def screenshot(self,path):
        self.window.Render();capture=vtk.vtkWindowToImageFilter();capture.SetInput(self.window);capture.ReadFrontBufferOff();capture.Update()
        writer=vtk.vtkPNGWriter();writer.SetFileName(str(path));writer.SetInputConnection(capture.GetOutputPort());writer.Write()

    def export_vtp(self,path):
        writer=vtk.vtkXMLPolyDataWriter();writer.SetFileName(str(path));writer.SetInputData(self.sources['holes'])
        if writer.Write()!=1:raise OSError('VTP файл бичиж чадсангүй.')

    def configure_presentation(self, enabled=True):
        """Rendering preferences only: source geometry and estimation results are untouched."""
        self.presentation_enabled = enabled
        self.update_presentation()

    def update_presentation(self):
        if not self.presentation_enabled:
            return
        self.renderer.SetBackground(.85, .91, .95)
        self.renderer.SetBackground2(.98, .99, 1.)
        self.renderer.GradientBackgroundOn()
        for prop in (self.legend.GetLabelTextProperty(), self.legend.GetTitleTextProperty()):
            readable_text(prop)
            prop.SetColor(.08, .16, .25)
        self.legend.SetPosition(.86, .62)
        self.legend.SetWidth(.12)
        self.legend.SetHeight(.30)
        blocks = self.actors.get('blocks')
        if blocks:
            blocks.GetProperty().EdgeVisibilityOn()
            blocks.GetProperty().SetEdgeColor(.25, .48, .52)
            blocks.GetProperty().SetLineWidth(.5)
        surface = self.actors.get('surface')
        if surface:
            surface.GetProperty().SetColor(.64, .72, .78)
            surface.GetProperty().SetOpacity(.20)
            surface.GetProperty().EdgeVisibilityOn()
            surface.GetProperty().SetEdgeColor(.79, .85, .89)
        if self.coordinate_grid:
            self.renderer.RemoveActor(self.coordinate_grid)
            self.coordinate_grid = None
        if self.coordinate_text:
            self.renderer.RemoveActor2D(self.coordinate_text)
            self.coordinate_text = None
        if not self.sources:
            return
        bounds = [poly.GetBounds() for poly in self.sources.values() if poly.GetNumberOfPoints()]
        if not bounds:
            return
        extent = [min(b[i] for b in bounds) if i % 2 == 0 else max(b[i] for b in bounds) for i in range(6)]
        grid = vtk.vtkCubeAxesActor()
        grid.SetBounds(*extent)
        grid.SetCamera(self.renderer.GetActiveCamera())
        grid.SetFlyModeToFurthestTriad()
        grid.SetUse2DMode(True)
        grid.XAxisLabelVisibilityOff();grid.YAxisLabelVisibilityOff();grid.ZAxisLabelVisibilityOff()
        # vtkAxisActor can pass an empty title to vtkVectorText even if
        # numeric tick labels are hidden. Use real coordinate names.
        grid.SetXTitle('E')
        grid.SetYTitle('N')
        grid.SetZTitle('Z')
        for axis, (low, high) in enumerate(((0,1),(2,3),(4,5))):
            getattr(grid, ('SetXAxisRange','SetYAxisRange','SetZAxisRange')[axis])(
                extent[low]+self.origin[axis], extent[high]+self.origin[axis])
            grid.GetTitleTextProperty(axis).SetColor(.19,.28,.38)
            grid.GetLabelTextProperty(axis).SetColor(.24,.33,.43)
            grid.GetTitleTextProperty(axis).SetFontSize(12)
            grid.GetLabelTextProperty(axis).SetFontSize(10)
            getattr(grid, ('GetXAxesGridlinesProperty','GetYAxesGridlinesProperty','GetZAxesGridlinesProperty')[axis])().SetColor(.73,.81,.86)
        grid.DrawXGridlinesOn();grid.DrawYGridlinesOn();grid.DrawZGridlinesOff()
        grid.XAxisMinorTickVisibilityOff();grid.YAxisMinorTickVisibilityOff();grid.ZAxisMinorTickVisibilityOff()
        grid.PickableOff()
        self.coordinate_grid = grid
        self.renderer.AddActor(grid)
        hud = vtk.vtkTextActor()
        hud.SetInput('\n'.join(
            f'{axis}: {extent[i]+self.origin[j]:,.0f} … {extent[i+1]+self.origin[j]:,.0f} m'
            for j,(axis,i) in enumerate((('E',0),('N',2),('Z',4)))))
        hud.GetPositionCoordinate().SetCoordinateSystemToNormalizedViewport()
        hud.SetPosition(.02,.96)
        hud.GetTextProperty().SetVerticalJustificationToTop()
        hud.GetTextProperty().SetFontSize(11)
        hud.GetTextProperty().SetColor(.19,.28,.38)
        hud.PickableOff()
        self.coordinate_text = hud
        self.renderer.AddActor2D(hud)
        self.apply_render_controls()

    def fit_geometry(self):
        if not self.presentation_enabled:
            self.renderer.ResetCamera()
            return
        bounds = [poly.GetBounds() for key,poly in self.sources.items()
                  if poly.GetNumberOfPoints() and self.actors[key].GetVisibility()]
        overlay_bounds = self.disk_overlay.bounds() if self.disk_overlay is not None else None
        if overlay_bounds is not None:
            bounds.append(overlay_bounds)
        if not bounds:
            return
        extent = [min(b[i] for b in bounds) if i%2==0 else max(b[i] for b in bounds) for i in range(6)]
        self.renderer.ResetCamera(extent)
        # Fit the projected bounding box in the actual view. The same fixed
        # zoom can crop tall deposits and narrow, side-by-side viewports.
        camera = self.renderer.GetActiveCamera()
        if not camera.GetParallelProjection():
            return
        aspect = self.renderer.GetTiledAspectRatio()
        if not math.isfinite(aspect) or aspect <= 0:
            return
        camera.OrthogonalizeViewUp()
        up = np.asarray(camera.GetViewUp())
        right = np.cross(camera.GetDirectionOfProjection(), up)
        spans = np.subtract(extent[1::2], extent[::2])
        half_height = .5 * float(np.abs(up) @ spans)
        half_width = .5 * float(np.abs(right) @ spans)
        scale = max(half_height / .90, half_width / (.82 * aspect))
        if math.isfinite(scale) and scale > 0:
            camera.SetParallelScale(scale)

    def set_cutaway(self, enabled):
        self.cutaway = bool(enabled)
        self.set_section(self.section)

    def apply_cutaway(self):
        self.cutaway_pipeline = []
        if not self.cutaway or 'blocks' not in self.actors or not self.sources['blocks'].GetNumberOfCells():
            return
        mapper = self.actors['blocks'].GetMapper()
        bounds = self.sources['blocks'].GetBounds()
        dx,dy,dz = [bounds[i+1]-bounds[i] for i in (0,2,4)]
        if min(dx,dy,dz) <= 0:
            return
        box = vtk.vtkBox()
        # Excise a front upper quadrant so the interior becomes inspectable.
        box.SetBounds((bounds[0]+bounds[1])/2, bounds[1]+dx,
                      bounds[2]-dy, (bounds[2]+bounds[3])/2,
                      (bounds[4]+bounds[5])/2, bounds[5]+dz)
        clipped = vtk.vtkClipPolyData();clipped.SetClipFunction(box)
        connection = mapper.GetInputConnection(0,0)
        # Retain an existing section pipeline when one is active.
        if self.section and connection:
            clipped.SetInputConnection(connection)
        else:
            clipped.SetInputData(self.sources['blocks'])
        clipped.InsideOutOff();clipped.SetValue(0)
        mapper.SetInputConnection(clipped.GetOutputPort())
        self.cutaway_pipeline = [box, clipped]
