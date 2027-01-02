"""Bounded external-data previews using native GPU glyph/point mappers and RTC."""
import math
import numpy as np
from .block_store import scan_block_batches,block_metadata


def parquet_preview(path,maximum=250000,bounds=None,cutoff=None,cancel=None,memory_budget_mib=512):
    import pyarrow.parquet as pq
    if type(maximum) is not int or not 1<=maximum<=10000000:raise ValueError('Preview limit 1…10000000 байна.')
    if cutoff is not None and not math.isfinite(cutoff):raise ValueError('Cutoff буруу.')
    metadata=block_metadata(path);count=pq.ParquetFile(path).metadata.num_rows;stride=max(1,math.ceil(count/maximum))
    admitted=min(count,maximum)*256
    if not math.isfinite(memory_budget_mib) or memory_budget_mib<=0 or admitted>memory_budget_mib*1024**2:raise ValueError('Preview allocation estimate exceeds selected RAM budget (256 bytes/displayed block)')
    xyz=[];sizes=[];grades=[];ids=[];matched=0
    for batch in scan_block_batches(path,bounds,columns=['row_id','xc','yc','zc','dx','dy','dz','grade']):
        if cancel and cancel():raise RuntimeError('Parquet preview cancelled.')
        column=lambda name:batch.column(batch.schema.get_field_index(name)).to_numpy(zero_copy_only=False)
        row=np.asarray(column('row_id'),dtype=np.int64);grade=np.asarray(column('grade'),dtype=float)
        valid=np.ones(len(grade),dtype=bool)
        if cutoff is not None:valid&=grade>=cutoff
        matched+=int(valid.sum());valid&=row%stride==0
        xyz.append(np.column_stack([column(k) for k in ('xc','yc','zc')])[valid]+metadata['origin'])
        sizes.append(np.column_stack([column(k) for k in ('dx','dy','dz')])[valid]);grades.append(grade[valid]);ids.append(row[valid])
    return {'xyz':np.concatenate(xyz) if xyz else np.empty((0,3)), 'sizes':np.concatenate(sizes) if sizes else np.empty((0,3)),
            'grade':np.concatenate(grades) if grades else np.empty(0),'source_index':np.concatenate(ids) if ids else np.empty(0,dtype=np.int64),
            'source_points':count,'matched_before_sampling':matched,'stride':stride,'crs':metadata.get('crs'),
            'grid_angles':metadata['model'].get('grid_angles',[90,0,0]),'kind':'blocks','grade_unit':metadata.get('grade_unit',''),
            'allocation_admission_bytes':admitted,'memory_budget_mib':memory_budget_mib,
            'null_rendering':'NaN grade shown grey; never assigned zero grade'}


def model_preview(model, unit):
    """Independent, local-origin GPU glyph view of a desktop block snapshot."""
    blocks = model["blocks"]
    if not 1 <= len(blocks) <= 50000:
        raise ValueError("Expected 1–50000 desktop blocks")
    return dict(kind="blocks", source_index=np.arange(len(blocks), dtype=np.int64),
                xyz=np.array([[b[k] for k in "xyz"] for b in blocks], dtype=float),
                sizes=np.array([[b[k] for k in ("dx", "dy", "dz")] for b in blocks], dtype=float),
                grade=np.array([b.get("grade") for b in blocks], dtype=float),
                grid_angles=model.get("grid_angles", [90, 0, 0]), grade_unit=unit,
                source_points=len(blocks), matched_before_sampling=len(blocks), stride=1)


def preview_polydata(payload, *, origin=None):
    import vtk
    from vtk.util.numpy_support import numpy_to_vtk,numpy_to_vtkIdTypeArray
    xyz=np.asarray(payload['xyz'],dtype=float);ids=np.asarray(payload['source_index'],dtype=np.int64)
    if xyz.ndim!=2 or xyz.shape[1]!=3 or len(xyz)!=len(ids) or not len(xyz) or not np.isfinite(xyz).all():raise ValueError('Preview-д finite цэг алга.')
    if origin is None:
        origin = (xyz.min(axis=0)+xyz.max(axis=0))/2
    local=np.asarray(xyz-origin,dtype=np.float32)
    points=vtk.vtkPoints();points.SetData(numpy_to_vtk(local,deep=False));poly=vtk.vtkPolyData();poly.SetPoints(points)
    identifier=numpy_to_vtkIdTypeArray(ids,deep=False);identifier.SetName('source_index');poly.GetPointData().AddArray(identifier)
    if payload.get('kind')=='blocks':
        sizes=np.asarray(payload['sizes'],dtype=np.float32)
        if sizes.shape!=xyz.shape or not np.isfinite(sizes).all() or np.any(sizes<=0):raise ValueError('Preview block хэмжээ буруу.')
        scales=numpy_to_vtk(sizes,deep=False);scales.SetName('size');poly.GetPointData().AddArray(scales)
        values=np.asarray(payload['grade'],dtype=np.float32)
    else:values=np.asarray(payload.get('intensity',xyz[:,2]),dtype=np.float32)
    if values.shape!=(len(xyz),) or np.isinf(values).any() or (payload.get('kind')!='blocks' and not np.isfinite(values).all()):raise ValueError('Preview scalar буруу.')
    scalar=numpy_to_vtk(values,deep=False);scalar.SetName('value');poly.GetPointData().SetScalars(scalar)
    # Keep every backing array alive for the full native VTK dataset lifetime.
    poly._numpy_buffers=(local,ids,values)+((sizes,) if payload.get('kind')=='blocks' else ())
    return poly,origin


def preview_mapper(poly,payload):
    """Native display pipeline shared by the interactive viewer and regression tests."""
    import vtk
    from .spatial import search_basis
    if payload.get('kind')=='blocks':
        source=vtk.vtkCubeSource();source.Update()
        basis=search_basis(*payload.get('grid_angles',[90,0,0]))
        # Per-instance dimensions scale before source rotation. Source rotation
        # is only correct for equal XYZ scales, so use orientation per instance.
        mapper=vtk.vtkGlyph3DMapper();mapper.SetSourceConnection(source.GetOutputPort());mapper.SetInputData(poly);mapper.SetScaleArray('size');mapper.SetScaleModeToScaleByVectorComponents();mapper.SetScaleFactor(1);mapper.OrientOff();mapper.SetSelectionIdArray('source_index');mapper.UseSelectionIdsOn()
        if not np.allclose(basis,np.eye(3),atol=1e-8):
            # VTK accepts per-instance quaternion orientations, scalar first.
            from scipy.spatial.transform import Rotation
            from vtk.util.numpy_support import numpy_to_vtk
            q=Rotation.from_matrix(basis).as_quat();quaternions=np.tile([q[3],q[0],q[1],q[2]],(poly.GetNumberOfPoints(),1));array=numpy_to_vtk(quaternions,deep=False);array.SetName('orientation');poly.GetPointData().AddArray(array)
            poly._numpy_buffers += (quaternions,)
            mapper.SetOrientationArray('orientation');mapper.SetOrientationModeToQuaternion();mapper.OrientOn()
    else:
        mapper=vtk.vtkPointGaussianMapper();mapper.SetInputData(poly);mapper.SetScaleFactor(0);mapper.EmissiveOff()
    return mapper


def source_outline(payload, origin):
    """Non-pickable full-source envelope (only when the payload knows it)."""
    if "source_bounds" not in payload:
        return None
    import vtk
    bounds = np.asarray(payload["source_bounds"], dtype=float)
    if bounds.shape != (6,) or not np.isfinite(bounds).all() or np.any(bounds[1::2] < bounds[::2]):
        raise ValueError("Invalid source bounds")
    local = bounds - np.repeat(origin, 2)
    outline = vtk.vtkOutlineSource()
    outline.SetBounds(*local)
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(outline.GetOutputPort())
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(.18, .30, .38)
    actor.GetProperty().SetOpacity(.65)
    actor.GetProperty().SetLineWidth(1.5)
    actor.PickableOff()
    return actor


def pick_blocks_ray(ray_origin,ray_direction,payload,max_distance=float('inf')):
    """Vectorised world-space ray/oriented-box test, returning original source ID."""
    from .spatial import search_basis
    origin=np.asarray(ray_origin,dtype=float);direction=np.asarray(ray_direction,dtype=float)
    if origin.shape!=(3,) or direction.shape!=(3,) or not np.isfinite(origin).all() or not np.isfinite(direction).all():
        raise ValueError('Picking ray буруу.')
    norm=float(np.linalg.norm(direction));max_distance=float(max_distance)
    if not math.isfinite(norm) or norm<1e-12 or math.isnan(max_distance) or max_distance<0:
        raise ValueError('Picking ray буруу.')
    direction=direction/norm;basis=search_basis(*payload.get('grid_angles',[90,0,0]))
    xyz=np.asarray(payload['xyz']);sizes=np.asarray(payload['sizes']);d=direction@basis
    best_distance=float('inf');best_index=None
    for start in range(0,len(xyz),65536):
        delta=(origin-xyz[start:start+65536])@basis;half=sizes[start:start+65536]/2
        low=np.full_like(delta,-np.inf);high=np.full_like(delta,np.inf);valid=np.ones(len(delta),dtype=bool)
        for axis in range(3):
            if abs(d[axis])<1e-12:valid&=abs(delta[:,axis])<=half[:,axis]
            else:
                a=(-half[:,axis]-delta[:,axis])/d[axis];b=(half[:,axis]-delta[:,axis])/d[axis]
                low[:,axis]=np.minimum(a,b);high[:,axis]=np.maximum(a,b)
        entry=np.maximum(low.max(axis=1),0);exit=high.min(axis=1);valid&=(exit>=entry)&(entry<=max_distance)
        if valid.any():
            distances=np.where(valid,entry,np.inf);index=int(np.argmin(distances))
            if distances[index]<best_distance:best_distance=float(distances[index]);best_index=start+index
    if best_index is None:return None
    return {'source_index':int(payload['source_index'][best_index]),'position':best_index,'distance':best_distance,
            'world_point':(origin+best_distance*direction).tolist()}


def _block_sample(payload, rows):
    """Keep original double-precision centres, IDs and attributes in mapper order."""
    return {**payload, **{key: np.asarray(payload[key])[rows]
                          for key in ('xyz', 'sizes', 'grade', 'source_index')}}


def _pick_display_block(renderer, x, y, scene_origin, payload):
    """Intersect only the displayed sample between the near and far planes."""
    ray = []
    for depth in (0., 1.):
        renderer.SetDisplayPoint(x, y, depth)
        renderer.DisplayToWorld()
        point = np.asarray(renderer.GetWorldPoint(), dtype=float)
        if not np.isfinite(point).all() or abs(point[3]) < 1e-15:
            raise ValueError('Invalid camera picking ray')
        # Convert VTK scene-local coordinates to the source's world metres.
        ray.append(point[:3]/point[3] + scene_origin)
    direction = ray[1]-ray[0]
    return pick_blocks_ray(ray[0], direction, payload, max_distance=np.linalg.norm(direction))


def interaction_lod(poly,maximum=25000):
    """Bounded deterministic thinning, with independently owned VTK point data.

    Avoid vtkMaskPoints' RANDOM_SAMPLING on all platforms: VTK 9.3.1
    uses C rand() and logarithms in a rejection loop. This path can stall,
    especially on Windows (RAND_MAX=32767). Reuse our disk-preview interval
    sampler: one real row per disjoint interval, no retry/rejection loop.
    The output is for display, not a statistical estimator.
    """
    import vtk
    from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray, vtk_to_numpy
    from .disk_model import _interval_preview_ids
    if type(maximum) is not int or maximum<1:raise ValueError('Positive LOD point budget required')
    count = poly.GetNumberOfPoints()
    rows = _interval_preview_ids(count, maximum)
    # Preserve the original local coordinate frame and dtype; never compute
    # a second origin or infer IDs from the reduced point indices.
    coords = (vtk_to_numpy(poly.GetPoints().GetData())[rows] if count else
              np.empty((0, 3), dtype=np.float32))
    points = vtk.vtkPoints()
    points.SetData(numpy_to_vtk(coords, deep=True))
    output = vtk.vtkPolyData()
    output.SetPoints(points)
    source_data = poly.GetPointData()
    point_data = output.GetPointData()
    point_data.CopyAllOn()
    point_data.CopyGlobalIdsOn()
    point_data.CopyPedigreeIdsOn()
    point_data.CopyAllocate(source_data, len(rows))
    ids = vtk.vtkIdList()
    ids.SetNumberOfIds(len(rows))
    for i, row in enumerate(rows):
        ids.SetId(i, int(row))
    if len(rows):
        point_data.CopyData(source_data, ids, 0)
    # Keep one vertex for each reduced point (point-cloud viewer as well as
    # glyph mapper). Use the same row ordering as the copied attributes.
    vertices = vtk.vtkCellArray()
    vertices.SetData(numpy_to_vtkIdTypeArray(np.arange(len(rows)+1, dtype=np.int64), deep=True),
                     numpy_to_vtkIdTypeArray(np.arange(len(rows), dtype=np.int64), deep=True))
    output.SetVerts(vertices)
    # Retain the existing GetOutput() API used by both viewers.
    producer = vtk.vtkPassThrough()
    # Retain the exact source rows for standalone block inspection and measurement.
    producer._preview_rows = rows
    producer.SetInputData(output)
    producer.Update()
    return producer


DISK_MOTION_LIMIT = 25000


def _disk_axis(payload, azimuth):
    direction = azimuth % 360
    if (direction not in (0, 90, 180, 270)
            or tuple(payload.get('grid_angles', (90, 0, 0))) != (90, 0, 0)):
        return None
    axis = 0 if direction in (90, 270) else 1
    return axis, 1 if direction < 180 else -1


def _disk_slab(payload, scene_origin, section):
    """Intersect axis-aligned boxes with a cardinal vertical slab in world metres."""
    azimuth, offset, width = section
    normal = _disk_axis(payload, azimuth)
    if normal is None:
        return None
    axis, sign = normal
    midpoint = scene_origin[axis] + sign * offset
    centres = np.asarray(payload['xyz'], dtype=float)[:, axis]
    half = np.asarray(payload['sizes'], dtype=float)[:, axis] * .5
    left = np.maximum(centres - half, midpoint - width/2)
    right = np.minimum(centres + half, midpoint + width/2)
    rows = np.flatnonzero(right > left)
    if not len(rows):
        return None
    # Advanced indexing copies the geometry. Never trim the database snapshot.
    view = _block_sample(payload, rows)
    view['source_rows'] = rows
    view['xyz'] = view['xyz'].astype(float, copy=False)
    view['sizes'] = view['sizes'].astype(float, copy=False)
    view['xyz'][:, axis] = (left[rows] + right[rows]) * .5
    view['sizes'][:, axis] = right[rows] - left[rows]
    return view


class DiskWorkspaceOverlay:
    """One bounded, read-only disk snapshot in the existing scene coordinates.

    Kept separate from polygon/cell-based desktop actors: those pipelines
    must not interpret the glyph centres as source mesh cells.
    """
    def __init__(self, payload, scene_origin, name, hidden_note):
        import vtk
        from .scene import readable_text
        if payload.get('kind') != 'blocks' or not 1 <= len(payload['xyz']) <= 100000:
            raise ValueError('Expected 1–100000 sampled disk blocks')
        self.poly, self.origin = preview_polydata(payload)
        self.mapper = preview_mapper(self.poly, payload)
        self.payload = self.active_payload = payload
        self.section = self.slab = self.slab_lod = self.slab_bounds = None
        self.motion = False
        self.motion_filter = None
        self.motion_payload = None
        # Reuse the deterministic bounded sampler, including size, value, source ID and
        # orientation arrays. Cache it once; never read SQLite on a mouse move.
        if self.poly.GetNumberOfPoints() > DISK_MOTION_LIMIT:
            from vtk.util.numpy_support import vtk_to_numpy
            self.motion_filter = interaction_lod(self.poly, DISK_MOTION_LIMIT)
            selected = vtk_to_numpy(
                self.motion_filter.GetOutput().GetPointData().GetArray('source_index'))
            # Map output IDs to source rows, not to reduced VTK row numbers.
            ids = np.asarray(payload['source_index'], dtype=np.int64)
            order = np.argsort(ids)
            if np.any(np.diff(ids[order]) == 0):
                raise ValueError('Disk snapshot source IDs must be unique')
            indices = np.searchsorted(ids, selected, sorter=order)
            if (not 1 <= len(selected) <= DISK_MOTION_LIMIT
                    or np.any(indices >= len(ids))):
                raise ValueError('Invalid disk motion sample')
            rows = order[indices]
            if not np.array_equal(ids[rows], selected):
                raise ValueError('Invalid disk motion source IDs')
            self.motion_payload = _block_sample(payload, rows)
        self.scene_origin = np.asarray(scene_origin, dtype=float).copy()
        self.interaction_mode = None
        self.mode_note = ''
        self.result_note = ''
        self.measure_anchor = None
        self.actor = vtk.vtkActor()
        self.actor.SetMapper(self.mapper)
        # Local float glyph centres, double precision actor offset into the
        # existing scene. Do not change drillhole/mesh coordinate origins.
        offset = self.origin - np.asarray(scene_origin, dtype=float)
        self.actor.SetPosition(*offset)
        # Ordinary cell pickers cannot identify GPU glyphs. Only an explicit
        # disk-only ray mode may inspect these sampled source blocks.
        self.actor.PickableOff()
        self.outline = source_outline(payload, self.origin)
        if self.outline is not None:
            self.outline.SetPosition(*offset)
        self.lookup = vtk.vtkLookupTable()
        known = np.asarray(payload['grade'], dtype=float)
        known = known[np.isfinite(known)]
        limits = (float(known.min()), float(known.max())) if len(known) else (0., 1.)
        if limits[0] == limits[1]:
            limits = (limits[0], limits[0]+1.)
        self.lookup.SetNanColor(.65,.69,.72,1)
        self.lookup.SetRange(*limits)
        self.lookup.Build()
        self.mapper.SetLookupTable(self.lookup)
        self.mapper.SetScalarRange(*limits)
        self.legend = vtk.vtkScalarBarActor()
        self.legend.SetLookupTable(self.lookup)
        self.legend.SetTitle('Disk grade ' + payload['grade_unit'])
        self.legend.SetWidth(.11); self.legend.SetHeight(.35); self.legend.SetPosition(.86,.12)
        for prop in (self.legend.GetTitleTextProperty(), self.legend.GetLabelTextProperty()):
            readable_text(prop)
        self.legend.PickableOff()
        self.note = vtk.vtkTextActor()
        self.note.GetPositionCoordinate().SetCoordinateSystemToNormalizedViewport()
        self.note.SetPosition(.02,.025)
        self.note.GetTextProperty().SetFontSize(12)
        readable_text(self.note.GetTextProperty())
        self.note.PickableOff()
        self.name = name
        self.summary = (f"{name} · {len(payload['xyz']):,} / {payload['source_points']:,}"
                        f" · {payload.get('sampling', 'sample')}")
        self.hidden_note = hidden_note
        # A wireframe follows the actual oriented source block; the ruler
        # links world-space block centres (not nearest surface intersections).
        cube = vtk.vtkCubeSource()
        cube_mapper = vtk.vtkPolyDataMapper()
        cube_mapper.SetInputConnection(cube.GetOutputPort())
        self.selection_actor = vtk.vtkActor()
        self.selection_actor.SetMapper(cube_mapper)
        self.selection_actor.GetProperty().SetRepresentationToWireframe()
        self.selection_actor.GetProperty().SetColor(1., .45, .05)
        self.selection_actor.GetProperty().SetLineWidth(3)
        self.selection_actor.PickableOff()
        self.selection_actor.VisibilityOff()
        self.ruler_line = vtk.vtkLineSource()
        line_mapper = vtk.vtkPolyDataMapper()
        line_mapper.SetInputConnection(self.ruler_line.GetOutputPort())
        self.ruler_actor = vtk.vtkActor()
        self.ruler_actor.SetMapper(line_mapper)
        self.ruler_actor.GetProperty().SetColor(.9, .15, .1)
        self.ruler_actor.GetProperty().SetLineWidth(3)
        self.ruler_actor.PickableOff()
        self.ruler_actor.VisibilityOff()
        # Fit uses the original full-sample or source extent even during LOD.
        self.full_bounds = tuple((self.outline if self.outline is not None else self.actor).GetBounds())
        self.set_visible(True)

    def attach(self, renderer):
        renderer.AddActor(self.actor)
        if self.outline is not None:
            renderer.AddActor(self.outline)
        renderer.AddActor2D(self.legend)
        renderer.AddActor2D(self.note)
        renderer.AddActor(self.selection_actor)
        renderer.AddActor(self.ruler_actor)

    def detach(self, renderer):
        self.set_motion(False)
        renderer.RemoveActor(self.actor)
        if self.outline is not None:
            renderer.RemoveActor(self.outline)
        renderer.RemoveActor2D(self.legend)
        renderer.RemoveActor2D(self.note)
        renderer.RemoveActor(self.selection_actor)
        renderer.RemoveActor(self.ruler_actor)

    def central_section_offset(self, azimuth):
        """Snap to a sampled centre even when a thin mid-plane falls in a gap."""
        normal = _disk_axis(self.payload, azimuth)
        if normal is None:
            return None
        axis, sign = normal
        # Always use the original snapshot, including when hidden or in motion.
        centres = np.asarray(self.payload['xyz'], dtype=float)[:, axis]
        half = np.asarray(self.payload['sizes'], dtype=float)[:, axis] * .5
        middle = ((centres - half).min() + (centres + half).max()) * .5
        row = np.argmin(np.abs(centres - middle))
        return float(sign * (centres[row] - self.scene_origin[axis]))

    def set_section(self, section):
        """Cache clipped geometry once per section, never per camera event."""
        from .disk_model import _interval_preview_ids
        key = tuple(section) if section is not None else None
        if key == self.section:
            return
        self.set_visible(False)
        self.section = key
        self.slab = self.slab_lod = self.slab_bounds = None
        self.active_payload = self.payload
        self.mapper.SetInputData(self.poly)
        if key is None:
            self.set_visible(True)
            return
        view = _disk_slab(self.payload, self.scene_origin, key)
        if view is None:
            return
        # Keep the original actor translation, colour limits and ID space.
        poly, _ = preview_polydata(view, origin=self.origin)
        self.slab = (view, poly)
        centre = view['xyz'] - self.scene_origin
        half = view['sizes'] * .5
        self.slab_bounds = tuple(np.column_stack(((centre-half).min(axis=0),
                                                  (centre+half).max(axis=0))).ravel())
        count = len(centre)
        if count > DISK_MOTION_LIMIT:
            rows = _interval_preview_ids(count, DISK_MOTION_LIMIT)
            reduced = _block_sample(view, rows)
            reduced['source_rows'] = view['source_rows'][rows]
            self.slab_lod = (reduced, preview_polydata(reduced, origin=self.origin)[0])
        self.active_payload = view
        self.mapper.SetInputData(poly)
        self.set_visible(True)

    def set_visible(self, visible):
        visible = bool(visible and (self.section is None or self.slab is not None))
        if not visible:
            self.set_motion(False)
        self.actor.SetVisibility(visible)
        if self.outline is not None:
            self.outline.SetVisibility(visible and self.section is None)
        self.legend.SetVisibility(visible)
        if not visible:
            # Never retain a pending endpoint or intercept ordinary clicks
            # after a clipping operation hides this snapshot.
            self.set_interaction_mode(None)
        self._update_note()

    def set_motion(self, moving):
        """Switch mapper and picking data together; return True on a change."""
        available = self.slab_lod if self.slab else self.motion_filter
        moving = bool(moving and available is not None and self.actor.GetVisibility())
        if moving == self.motion:
            return False
        self.motion = moving
        if self.slab:
            self.active_payload, poly = self.slab_lod if moving else self.slab
            self.mapper.SetInputData(poly)
        else:
            self.active_payload = self.motion_payload if moving else self.payload
            self.mapper.SetInputData(self.motion_filter.GetOutput() if moving else self.poly)
        self._update_note()
        return True

    def _update_note(self):
        lines = [self.summary]
        if self.motion or self.slab:
            from .i18n import language
            sampling = self.payload.get('sampling', 'sample')
            lod = 'Motion LOD' if language() == 'en' else 'Хөдөлгөөний LOD'
            lines[0] = (f"{self.name} · {len(self.active_payload['xyz']):,} / "
                        f"{self.payload['source_points']:,} · {sampling}")
            if self.motion:
                lines[0] += ' · ' + lod
            if self.slab and self.actor.GetVisibility():
                lines.append('Slab · source centres and sizes' if language() == 'en'
                             else 'Зүсэлт · эх блокийн төв ба хэмжээ')
        if not self.actor.GetVisibility():
            lines.append(self.hidden_note)
        else:
            lines.extend(t for t in (self.mode_note, self.result_note) if t)
        self.note.SetInput('\n'.join(lines))

    def set_interaction_mode(self, mode, note=''):
        if mode not in (None, 'inspect', 'measure'):
            raise ValueError('Unknown disk selection mode')
        if mode is not None and not self.actor.GetVisibility():
            raise ValueError('Disk snapshot is hidden by clipping')
        self.interaction_mode = mode
        self.mode_note = note if mode else ''
        self.result_note = ''
        self.measure_anchor = None
        self.selection_actor.VisibilityOff()
        self.ruler_actor.VisibilityOff()
        self._update_note()

    def set_result_note(self, note):
        self.result_note = note
        self._update_note()

    def pick_display(self, renderer, x, y):
        """Disk-only ray over visible sampled blocks, bounded by camera depth."""
        if self.interaction_mode is None or not self.actor.GetVisibility():
            return None
        self.selection_actor.VisibilityOff()
        self.ruler_actor.VisibilityOff()
        hit = _pick_display_block(renderer, x, y, self.scene_origin, self.active_payload)
        if hit is None:
            # A deliberate miss never selects an unsampled/hidden block.
            # A pending first endpoint remains available for a second hit.
            return None
        from .spatial import search_basis
        import vtk
        pos = hit['position']
        centre = np.asarray(self.active_payload['xyz'][pos], dtype=float)
        size = np.asarray(self.active_payload['sizes'][pos], dtype=float)
        value = float(self.active_payload['grade'][pos])
        transform = vtk.vtkMatrix4x4()
        basis = search_basis(*self.payload.get('grid_angles',[90,0,0]))
        for i in range(3):
            for j in range(3):
                transform.SetElement(i,j,float(basis[i,j]*size[j]))
            transform.SetElement(i,3,float(centre[i]-self.scene_origin[i]))
        self.selection_actor.SetUserMatrix(transform)
        self.selection_actor.VisibilityOn()
        if self.slab:
            # Highlight the visible fragment, report and measure the original block.
            source = self.active_payload['source_rows'][pos]
            centre = np.asarray(self.payload['xyz'][source], dtype=float)
            size = np.asarray(self.payload['sizes'][source], dtype=float)
        result = {'source_index':hit['source_index'], 'centre':centre.tolist(),
                  'size':size.tolist(), 'grade':value if math.isfinite(value) else None,
                  'grade_unit':self.payload['grade_unit']}
        if self.interaction_mode == 'measure':
            if self.measure_anchor is None:
                self.measure_anchor = (hit['source_index'], centre.copy())
                result['awaiting_second'] = True
            else:
                first_id, first = self.measure_anchor
                delta = centre-first
                self.measure_anchor = None
                self.ruler_line.SetPoint1(*(first-self.scene_origin))
                self.ruler_line.SetPoint2(*(centre-self.scene_origin))
                self.ruler_actor.VisibilityOn()
                result['measurement'] = {'from_id':first_id, 'to_id':hit['source_index'],
                                         'distance':float(np.linalg.norm(delta)),
                                         'delta_z':float(delta[2])}
        return result

    def bounds(self):
        if not self.actor.GetVisibility():
            return None
        return self.slab_bounds if self.slab else self.full_bounds


class LargePreviewFactory:
    @staticmethod
    def show(parent,payload,title):
        import vtk
        from PySide6.QtWidgets import QDialog,QVBoxLayout,QLabel,QPushButton,QCheckBox
        from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor
        from PySide6.QtCore import Qt
        from .strata_ui import label
        dialog=QDialog(parent);dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose,True);dialog.setWindowTitle(title);area=parent.screen().availableGeometry()
        dialog.resize(min(1100, int(area.width()*.92)), min(800, int(area.height()*.88)))
        layout=QVBoxLayout(dialog)
        sampling = {
            "all": label("Бүх блок", "All blocks"),
            "regular_xyz": label("XYZ түүвэр · эх блокийн хэмжээ хэвээр", "XYZ sample · original block sizes"),
            "id_intervals": label("ID интервалын түүвэр · бүрэн орон зайн хамрах хүрээ баталгаагүй",
                                  "ID interval sample · full spatial coverage not guaranteed"),
        }.get(payload.get("sampling"), label("Алхам", "Stride") + f" {payload['stride']}")
        if "source_bounds" in payload:
            sampling += label(" · Хүрээ = эх загварын хил", " · Outline = source bounds")
        summary = QLabel(label("Эх", "Source") + f" {payload['source_points']:,}    ·    " +
                         label("Шүүсэн", "Matched") + f" {payload['matched_before_sampling']:,}    ·    " +
                         label("Дүрсэлсэн", "Rendered") + f" {len(payload['xyz']):,}    ·    " + sampling)
        summary.setWordWrap(True);layout.addWidget(summary);widget=QVTKRenderWindowInteractor(dialog);layout.addWidget(widget,1)
        poly,origin=preview_polydata(payload);renderer=vtk.vtkRenderer();renderer.SetBackground(.94,.97,.99);widget.GetRenderWindow().AddRenderer(renderer)
        mapper=preview_mapper(poly,payload)
        values=np.asarray(payload.get('grade',payload.get('intensity',payload['xyz'][:,2])),dtype=float)
        known=values[np.isfinite(values)];limits=(float(known.min()),float(known.max())) if len(known) else (0.,1.)
        if limits[0]==limits[1]:limits=(limits[0],limits[0]+1)
        lookup=vtk.vtkLookupTable();lookup.SetNanColor(.65,.69,.72,1);lookup.SetRange(*limits);lookup.Build()
        if payload.get('categories'):
            import colorsys
            categories=sorted(payload['categories'].items());lookup.SetNumberOfTableValues(len(categories));lookup.IndexedLookupOn();lookup.Build()
            for i,(code,name) in enumerate(categories):
                lookup.SetTableValue(i,*colorsys.hsv_to_rgb((i*.61803398875)%1,.65,.85),1)
                lookup.SetAnnotation(vtk.vtkVariant(float(code)),str(name))
        mapper.SetLookupTable(lookup);mapper.SetScalarRange(*limits);actor=vtk.vtkActor();actor.SetMapper(mapper);actor.GetProperty().SetPointSize(3);renderer.AddActor(actor)
        envelope = source_outline(payload, origin)
        if envelope is not None:
            renderer.AddActor(envelope)
        legend=vtk.vtkScalarBarActor();legend.SetLookupTable(lookup);legend.SetTitle(payload.get('scalar_title') or ('Grade '+payload.get('grade_unit','') if payload.get('kind')=='blocks' else 'Value'))
        legend.SetWidth(.13);legend.SetHeight(.65);legend.SetPosition(.85,.2)
        from .scene import readable_text
        legend.DrawAnnotationsOn()
        for prop in (legend.GetLabelTextProperty(),legend.GetTitleTextProperty(),legend.GetAnnotationTextProperty()):
            prop.SetColor(.1,.2,.3);prop.SetFontSize(11);readable_text(prop)
        renderer.AddActor2D(legend)
        lod=interaction_lod(poly);lod_toggle=QCheckBox(label("Хөдөлгөөнд ≤25,000 цэг · зогсоход бүтэн харагдац", "Limit motion to 25,000 points, restore preview at rest"));lod_toggle.setChecked(poly.GetNumberOfPoints()>50000);layout.addWidget(lod_toggle)
        def moving(obj,event):
            if lod_toggle.isChecked():mapper.SetInputData(lod.GetOutput())
        def stopped(obj,event):mapper.SetInputData(poly);widget.GetRenderWindow().Render()
        widget.AddObserver('StartInteractionEvent',moving);widget.AddObserver('EndInteractionEvent',stopped)
        lod_toggle.toggled.connect(lambda enabled:stopped(None,None) if not enabled else None)
        dialog.lod_pipeline=lod
        if payload.get('kind') == 'blocks':
            motion_payload = (_block_sample(payload, lod._preview_rows)
                              if len(lod._preview_rows) < len(payload['xyz']) else payload)
        note = (label("Саарал = ангилаагүй.", "Grey = unclassified.") if payload.get("categories")
                else label("Саарал = агуулгагүй.", "Grey = no grade."))
        picked = QLabel(label("Тухайн үеийн хуулбар. Эх индексийг харахын тулд сонгоно уу. ",
                              "Snapshot. Pick to inspect the source index. ") + note)
        picked.setWordWrap(True)
        layout.addWidget(picked)
        endpoint = []
        measure = QCheckBox(label("Хоёр блокийн төв хооронд хэмжих", "Measure between two block centres"))
        if payload.get("kind") == "blocks":
            layout.addWidget(measure)
            line = vtk.vtkLineSource()
            line_mapper = vtk.vtkPolyDataMapper()
            line_mapper.SetInputConnection(line.GetOutputPort())
            ruler = vtk.vtkActor()
            ruler.SetMapper(line_mapper)
            ruler.GetProperty().SetColor(.9, .15, .1)
            ruler.GetProperty().SetLineWidth(3)
            ruler.VisibilityOff()
            renderer.AddActor(ruler)

            def clear_line(*args):
                endpoint.clear()
                ruler.VisibilityOff()
                widget.GetRenderWindow().Render()
            measure.toggled.connect(clear_line)

        def select(obj,event):
            x,y=widget.GetEventPosition()
            if payload.get('kind')=='blocks':
                # Inspect exactly the rows currently drawn, including during motion.
                active = motion_payload if mapper.GetInput() is lod.GetOutput() else payload
                result = _pick_display_block(renderer, x, y, origin, active)
                if result is None:
                    picked.setText(label("Харагдаж буй блок сонгогдсонгүй.",
                                         "No visible block selected."))
                    return
                pos = result['position']
                point = np.asarray(active["xyz"][pos], dtype=float)
                value = active["grade"][pos]
                description = payload.get("categories", {}).get(value, f"{value:.6g}" if np.isfinite(value) else "NULL")
                text = f"#{result['source_index']}   XYZ {point[0]:,.3f}   {point[1]:,.3f}   {point[2]:,.3f}     {description}"
                if measure.isChecked():
                    if endpoint:
                        start = endpoint.pop()
                        delta = point - start
                        line.SetPoint1(*(start-origin))
                        line.SetPoint2(*(point-origin))
                        ruler.VisibilityOn()
                        text += f"     3D {np.linalg.norm(delta):,.3f} m   ΔZ {delta[2]:+,.3f} m"
                    else:
                        endpoint.append(point.copy())
                        ruler.VisibilityOff()
                        text += label("    Дараагийн блокийг сонгоно уу", "    Pick next block")
                    widget.GetRenderWindow().Render()
                picked.setText(text)
                return
            selector=vtk.vtkHardwareSelector();selector.SetRenderer(renderer);selector.SetArea(x,y,x,y);selector.SetFieldAssociation(vtk.vtkDataObject.FIELD_ASSOCIATION_POINTS);selection=selector.Select()
            if selection and selection.GetNumberOfNodes():
                values=selection.GetNode(0).GetSelectionList()
                if values.GetNumberOfTuples():
                    index=int(values.GetTuple1(0))
                    if payload.get('kind')!='blocks' and 0<=index<len(payload['source_index']):index=int(payload['source_index'][index])
                    picked.setText('Сонгосон эх индекс: '+str(index))
        widget.AddObserver('LeftButtonPressEvent',select);widget.SetInteractorStyle(vtk.vtkInteractorStyleTrackballCamera());renderer.ResetCamera();renderer.GetActiveCamera().ParallelProjectionOn()
        renderer.GetActiveCamera().Azimuth(35);renderer.GetActiveCamera().Elevation(25);renderer.GetActiveCamera().Zoom(.72);renderer.ResetCameraClippingRange()
        widget.Initialize();dialog.finished.connect(lambda code:widget.Finalize());dialog.show();widget.GetRenderWindow().Render()
        # Retain C++ pipeline and numpy owners for the native widget lifetime.
        dialog.pipeline=(poly,origin,renderer,mapper,actor,widget,payload,lookup,legend);parent._preview_dialogs.append(dialog)
        dialog.finished.connect(lambda code:parent._preview_dialogs.remove(dialog) if dialog in parent._preview_dialogs else None)
        return dialog
