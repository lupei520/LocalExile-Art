"""Bake authored, unrigged object motion and fixed-topology morphs into rigid tracks."""
import math
import bpy
import numpy as np
from mathutils import Vector

from . import motion_paint


def color_for(material, warnings):
    if not material:
        return ((.6, .6, .6), 1.)
    rgb, gain = tuple(material.diffuse_color[:3]), 1.
    if material.node_tree:
        nodes = material.node_tree.nodes
        shader = next((n for n in nodes if n.type == 'EMISSION'), None)
        if shader:
            color, intensity = shader.inputs['Color'], shader.inputs['Strength']
        else:
            shader = next((n for n in nodes if n.type == 'BSDF_PRINCIPLED'), None)
            if shader:
                intensity = shader.inputs['Emission Strength']
                emit = shader.inputs['Emission Color']
                if not intensity.default_value or not any(emit.default_value[:3]):
                    color, intensity = shader.inputs['Base Color'], None
                else:
                    color = emit
        if shader:
            if not color.is_linked:
                rgb = tuple(color.default_value[:3])
            if intensity and not intensity.is_linked:
                gain = float(intensity.default_value)
            if color.is_linked or (intensity and intensity.is_linked):
                warnings.add(material.name)
        else:
            warnings.add(material.name)
    light = [max(0., float(c*gain)) for c in rgb]
    peak = max(1., *light)
    return (tuple(v/peak for v in light), min(16., peak))


def geometry(obj, warnings, topology=None, *, paints=None, layout=None):
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    try:
        mesh = evaluated.to_mesh()
        if not mesh or not mesh.polygons:
            raise ValueError(f'{obj.name} 没有可用面，请检查曲线倒角或几何修改器')
        vertices = np.empty((len(mesh.vertices),3), dtype=np.float32)
        mesh.vertices.foreach_get('co', vertices.ravel())
        if not np.isfinite(vertices).all():
            raise ValueError(f'{obj.name} 含非有限坐标')
        faces = [tuple(p.vertices) for p in mesh.polygons]
        if topology is not None:
            if topology != (len(vertices), faces):
                raise ValueError(f'{obj.name} 的顶点或面拓扑随时间变化，无法绑定固定网格')
            if layout is not None:
                motion_paint.check_layout(evaluated, mesh, layout)
            return vertices
        if paints is not None:
            mats, layout = motion_paint.capture(evaluated, mesh, paints)
            return vertices, faces, mats, layout
        palette = [color_for(slot.material, warnings) for slot in evaluated.material_slots]
        fallback = color_for(None, warnings)
        mats = [palette[p.material_index] if p.material_index < len(palette) else fallback for p in mesh.polygons]
        return vertices, faces, mats, None
    finally:
        evaluated.to_mesh_clear()


def split_by_tracks(coords, faces, mats, tracks, labels, limit, vertex_limit):
    """Split on face boundaries, retaining each vertex's motion even across layers."""
    def group(indices):
        used = sorted({int(v) for i in indices for v in faces[i]})
        local = {v:i for i,v in enumerate(used)}
        groups = {}
        for i, v in enumerate(used):
            groups.setdefault(labels[v], []).append(i)
        bindings = [(ids, tracks[g]) for g,ids in groups.items()]
        return (coords[used].tolist(), [tuple(local[v] for v in faces[i]) for i in indices],
                [mats[i] for i in indices], bindings[0][1], bindings)
    selected, active, count = [], set(), 0
    for i, face in enumerate(faces):
        bones = {labels[v] for v in face}
        if len(bones)>limit or len(face)>vertex_limit:
            raise ValueError('单面过大，先在 Blender 中三角化')
        if selected and (len(active | bones)>limit or count+len(face)>vertex_limit):
            yield group(selected)
            selected, active, count = [], set(), 0
        active.update(bones)
        selected.append(i)
        count += len(face)
    if selected:
        yield group(selected)


def sample_motion(scene, job, track, limit, vertex_limit):
    mode = job.get('materialMode', 'auto')
    preserve = mode == 'preserve' or (mode == 'auto' and motion_paint.has_textures(scene.objects))
    if preserve:
        try:
            # A second set of vertices may be required for double-sided transparency.
            return _sample(scene, job, track, limit, vertex_limit // 2, paints={})
        except motion_paint.PaintError as exc:
            if mode == 'preserve':
                raise
            parts, report = _sample(scene, job, track, limit, vertex_limit)
            report['materialFallback'] = str(exc)
            return parts, report
    return _sample(scene, job, track, limit, vertex_limit)


def render_objects(scene):
    """Follow visible collection paths; an object may belong to several of them."""
    visible, visited = set(), set()
    pending = [scene.collection]
    while pending:
        collection = pending.pop()
        if collection in visited or collection.hide_render:
            continue
        visited.add(collection)
        visible.update(obj for obj in collection.objects if not obj.hide_render)
        pending.extend(collection.children)
    return visible


def _sample(scene, job, track, limit, vertex_limit, paints=None):
    start, end = scene.frame_start, scene.frame_end
    rate = scene.render.fps/scene.render.fps_base
    fps = int(job.get('fps') or round(rate))
    if not 1 <= fps <= 255:
        raise ValueError('采样帧率必须为 1–255，请设置 --fps')
    count = max(1, round((end-start+1)*fps/rate))
    if count < 2:
        raise ValueError('动画至少需要两个采样帧，静态物体请选择静态模型')
    job.update(fps=fps, frames=[0, count-1])
    objects = [o for o in scene.objects if o.type in ('MESH','CURVE','FONT','SURFACE')]
    if not objects:
        raise ValueError('场景中没有可烘焙网格或曲线')
    history = {o:[] for o in objects}
    captures = {}
    dynamic = {o for o in objects if o.modifiers or getattr(o.data,'shape_keys',None)
               or o.data.animation_data}
    warnings, shears = set(), set()
    for i in range(count):
        t = min(end, start+i*rate/fps)
        scene.frame_set(math.floor(t), subframe=t-math.floor(t))
        visible = render_objects(scene)
        for obj in objects:
            if obj not in visible:
                history[obj].append((obj.matrix_world.copy(),0.,1.,1.,0.))
                continue
            if obj.find_armature():
                raise ValueError(f'{obj.name} 已绑定骨架，请使用 rigged 或 effect')
            world = obj.matrix_world.copy()
            matrix = world.to_3x3().normalized()
            if any(abs(matrix.col[a].dot(matrix.col[b])) > 1e-4 for a,b in ((0,1),(0,2),(1,2))):
                shears.add(obj.name)
            history[obj].append((world,0.,1.,1.,1.))
            if obj not in captures:
                base, faces, mats, layout = geometry(obj, warnings, paints=paints)
                captures[obj] = (base, faces, mats, {}, layout)
            if obj in dynamic:
                base, faces, _, offsets, layout = captures[obj]
                offsets[i] = (geometry(obj, warnings, (len(base), faces), layout=layout) - base
                              if offsets else np.zeros_like(base))
    parts, reports = [], []
    for obj, (base, faces, mats, offsets, _) in captures.items():
        center = base.mean(axis=0)
        # Identical local-space displacements share a bone. Each moving vertex on
        # a morph can have its own track when none of its neighbours move with it.
        if offsets:
            motion = np.stack(list(offsets.values()),axis=1)
            keys = np.rint(motion.reshape(len(base),-1)*1e6).astype(np.int64)
            _, representatives, labels = np.unique(keys, axis=0, return_index=True, return_inverse=True)
            labels = labels.ravel().tolist()
        else:
            representatives, labels = [0], [0]*len(base)
        tracks = []
        for v in representatives:
            keys = track(history[obj], Vector(center),0.,1.)
            for i, delta in offsets.items():
                loc = history[obj][i][0] @ Vector(center+delta[v])
                keys[i] = (tuple(loc), *keys[i][1:])
            tracks.append(keys)
        parts.extend(split_by_tracks(base-center, faces, mats, tracks, labels, limit, vertex_limit))
        reports.append(dict(object=obj.name, vertices=len(base), tracks=len(tracks)))
    if not parts:
        raise ValueError('时间范围内没有可见物体')
    return parts, dict(mode='animated', sourceFrames=[start,end], sourceFps=rate, fps=fps, samples=count,
                       objects=reports, inactive=[o.name for o in objects if o not in captures],
                       proceduralMaterials=sorted(warnings), approximatedShear=sorted(shears),
                       paintedMaterials=paints or {},
                       materialPolicy='preserve' if paints else 'unlit solid swatches at first visible sample')
