"""Blender background job. Sample an original VFX work into one or more synchronized B2P rigs."""
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector

# Keep the root plus the rigid tracks below the byte joint index limit. Leave room for
# normal/UV seams when the exporter splits vertices. Never discard excess particles.
MAX_PARTS = 220
MAX_VERTICES = 47000
EPS = 0.00001


def radiance(mat):
    node = next((n for n in mat.node_tree.nodes if n.type == 'EMISSION'), None) if mat.node_tree else None
    if node is None and mat.node_tree:
        shader = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if shader and mat.get('vfx_native_paint'):
            return tuple(mat.diffuse_color[:3]), float(shader.inputs['Emission Strength'].default_value), True
    if node is None:
        raise ValueError(f'{mat.name}: only emissive studies are supported, use a normal B2P recipe for other rigs')
    col, power = node.inputs['Color'], node.inputs['Strength']
    color = tuple(mat.diffuse_color[:3] if col.is_linked else col.default_value[:3])
    if not power.is_linked:
        value = power.default_value
    else:
        # The additive brushes use a final Multiply node with a keyframed gain.
        product = power.links[0].from_node
        value = product.inputs[1].default_value if product.type == 'MATH' and not product.inputs[1].is_linked else 1
    return color, min(16.0, max(0., float(value))), col.is_linked or power.is_linked


def geometry(ob, peak=None, palette=None):
    evaluated = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    try:
        mesh = evaluated.to_mesh()
        if not mesh or not mesh.polygons:
            raise ValueError(f'{ob.name}: no triangles available')
        mask = mesh.attributes.get('Falloff')
        if palette is not None:
            from vfxbridge.coverage import mineral, mist, atmosphere
            if mask and mask.domain == 'POINT' and all(len(p.vertices) == 4 for p in mesh.polygons):
                return mist(mesh, mask, ob.active_material, peak, palette)
            shades = mineral(mesh, ob.active_material, peak, bpy.context.scene.camera, ob.matrix_world)
            if shades:
                palette.extend(shades)
            elif camera_shell := atmosphere(mesh, ob.active_material, peak, bpy.context.scene.camera, ob.matrix_world):
                vertices, faces, shades = camera_shell
                palette.extend(shades)
                return vertices, faces
        return [v.co.copy() for v in mesh.vertices], [tuple(poly.vertices) for poly in mesh.polygons]
    finally:
        evaluated.to_mesh_clear()


def pieces(ob, samples):
    if ob.type != 'CURVE':
        yield (*geometry(ob), 0., 1.)
        return
    data = ob.data.copy()
    ob.data = data
    data.animation_data_clear()
    data.bevel_resolution = min(1, data.bevel_resolution)
    data.bevel_depth = max(row[3] for row in samples)
    data.bevel_factor_start, data.bevel_factor_end = 0, 1
    # Only split trimmed curves. Pieces on a common interval use the same motion,
    # but each interval opens/closes at the authored trim times.
    trims = {(round(s[1], 5), round(s[2], 5)) for s in samples}
    points = sum(len(s.points) or len(s.bezier_points) for s in data.splines)
    count = min(10, max(1, points // 5)) if len(trims) > 1 else 1
    for k in range(count):
        lo, hi = k / count, (k + 1) / count
        if not any(min(s[2], hi) > max(s[1], lo) for s in samples):
            continue
        data.bevel_factor_end = hi
        data.bevel_factor_start = lo
        bpy.context.view_layer.update()
        yield (*geometry(ob), lo, hi)


def track(samples, center, lo, hi):
    brightest = max(s[4] for s in samples)
    widest = max(s[3] for s in samples)
    keys = []
    last = Quaternion()
    for world, start, stop, radius, gain in samples:
        visible = max(0., min(hi, stop) - max(lo, start)) / (hi - lo)
        visibility = visible * (radius / widest if widest else 0.)
        # SMD has no material animation. Approximate gain fades geometrically, keep the HDR peak.
        ratio = gain / brightest if brightest else 0.
        visibility *= min(1., ratio * 15) if hi-lo < 1. else ratio ** .27
        _, rot, scale = world.decompose()
        if min(abs(v) for v in scale) < 1e-8:
            rot = last.copy()
        if rot.dot(last) < 0:
            rot.negate()
        last = rot
        scale = tuple(math.copysign(max(EPS, abs(v)*visibility), v) for v in scale)
        keys.append((tuple(world @ center), tuple(rot), scale))
    return keys


def sample(scene, job, folder=None):
    first, last = job['frames']
    if (scene.frame_start, scene.frame_end) != (first, last):
        raise ValueError('scene and work manifest disagree on the frame range')
    if (scene.get('work_id') or scene.get('id')) != job['id']:
        raise ValueError('scene work ID does not match manifest')
    cam = scene.camera
    if not cam or cam.data.type != 'ORTHO':
        raise ValueError('the VFX preview needs its orthographic camera')
    scene.frame_set(job['coverFrame'])
    camera = dict(matrix=[list(row) for row in cam.matrix_world], scale=cam.data.ortho_scale)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    if job['id'].startswith('ART-SP-'):
        from vfxbridge.spells import sample_spell
        return sample_spell(scene, job, camera, radiance, track, EPS)
    tree = scene.compositing_node_group
    glare = next((n for n in tree.nodes if n.type == 'GLARE'), None) if tree else None
    if glare:
        camera['glow'] = {k: glare.inputs[k].default_value for k in ('Strength', 'Size', 'Threshold')}
        camera['exposure'] = scene.view_settings.exposure
    objects = []
    for o in scene.objects:
        if o.type not in ('CURVE', 'MESH') or o.hide_render:
            continue
        if any('Preview ground' in c.name for c in o.users_collection):
            continue
        if len(o.data.materials) != 1 or not o.active_material or o.modifiers or o.data.shape_keys:
            raise ValueError(f'{o.name}: expected an original, single-material unrigged piece')
        objects.append(o)
    if not objects:
        raise ValueError('empty effect')
    materials = {o.active_material for o in objects}
    baked = set()
    colors = {}
    samples = {o: [] for o in objects}
    for f in range(first, last+1):
        scene.frame_set(f)
        powers = {}
        for m in materials:
            color, p, procedural = radiance(m)
            if procedural:
                baked.add(m.name)
            if m not in colors or colors[m][1] < p:
                colors[m] = (color, p)
            powers[m] = p
        for o in objects:
            trim = (0., 1., 1.)
            if o.type == 'CURVE':
                trim = (o.data.bevel_factor_start, o.data.bevel_factor_end, o.data.bevel_depth)
            samples[o].append((o.matrix_world.copy(), *trim, 0. if o.hide_render else powers[o.active_material]))
    scene.frame_set(job['coverFrame'])
    parts, omitted, surfaces, flow_paints = [], [], [], {}
    for o in objects:
        history = samples[o]
        rigid_history = history
        if not any(s[2] > s[1] and s[3] > 0 and s[4] > 0 for s in history):
            omitted.append(o.name)
            continue
        palette = []
        peak = colors[o.active_material]
        if o.get('vfx_native_paint') and o.type == 'MESH':
            from vfxbridge import flow
            palette=flow.capture(o,folder,flow_paints,first,last)
            shapes = [([v.co.copy() for v in o.data.vertices],
                       [tuple(p.vertices) for p in o.data.polygons],0.,1.)]
        elif job.get('surfaceBake') and o.type == 'MESH':
            from vfxbridge import surface
            if surface.accepts(o.active_material):
                result, report = surface.capture(o, folder, len(surfaces), peak, history, first, job['coverFrame'])
                verts, faces, palette = result
                shapes = [(verts, faces, 0., 1.)]
                surfaces.append(report)
                # Per-piece gain shrinkage pulls a continuous head and shaft
                # apart. Preserve their exact TRS and use the baked peak gain.
                rigid_history = [(*row[:4], peak[1] if row[4] > 0 else 0.) for row in history]
            else:
                shapes = [(*geometry(o, peak, palette), 0., 1.)]
        else:
            shapes = [(*geometry(o, peak, palette), 0., 1.)] if o.type == 'MESH' else pieces(o, history)
        for verts, faces, lo, hi in shapes:
            if not faces:
                omitted.append(o.name)
                continue
            center = sum(verts, Vector()) / len(verts)
            coords = [tuple(v-center) for v in verts]
            motion = track(rigid_history, center, lo, hi)
            parts.append((coords, faces, palette or peak, motion))
    if not parts:
        raise ValueError('effect has no visible geometry')
    summary = dict(camera=camera, objects=len(objects), tracks=len(parts),
                   proceduralMaterials=sorted(baked), inactive=omitted)
    if surfaces or flow_paints:
        from vfxbridge import surface
        parts, names = surface.paint_parts(parts, folder)
        summary.update(paintedMaterials=names, surfaceBakes=surfaces, tracks=len(parts),
                       flowPaints=list(flow_paints.values()),
                       surfaceBakeLimitations='Base radial surfaces use static textures at recorded frames; cloud and gold-shear layers retain alpha, animated geometry transport and native time-driven UV drift.')
    return parts, summary


def batches(parts, *, painted=False):
    batch, count, bones = [], 0, 0
    for part in parts:
        verts, faces, material, _ = part[:4]
        joints = len(part[4]) if len(part) == 5 else 1
        # Per-face spell colours create a duplicate at each material boundary.
        if painted:
            # At most one split per corner per side, including UV seams and sharp edges.
            n = 2 * sum(map(len, faces))
        else:
            n = (len({(v, m) for face, m in zip(faces, material) for v in face})
                 if isinstance(material, list) else len(verts))
        if n > MAX_VERTICES:
            raise ValueError(f'a single mesh has {n} vertices, split it before export')
        if batch and (bones+joints > MAX_PARTS or count+n > MAX_VERTICES):
            yield batch
            batch, count, bones = [], 0, 0
        batch.append(part)
        count += n
        bones += joints
    if batch:
        yield batch


def make_rig(batch, target, fps, clip, library=None):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 0, len(batch[0][3])
    scene.render.fps = fps
    arm = bpy.data.armatures.new('Motion')
    rig = bpy.data.objects.new('Motion', arm)
    scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    base = arm.edit_bones.new('root')
    base.tail = (0, 1, 0)
    vertices, faces, groups, indices, palette = [], [], [], [], {}
    paint_faces = []
    for part in batch:
        verts, polys, material, motion = part[:4]
        shift = len(vertices)
        bindings = part[4] if len(part)==5 else [(range(len(verts)), motion)]
        for ids, keys in bindings:
            bone = arm.edit_bones.new('part_%03d' % len(groups))
            bone.tail = (0, 1, 0)
            bone.parent = base
            groups.append((bone.name, [shift+v for v in ids], keys))
        vertices.extend(verts)
        faces.extend(tuple(k+shift for k in face) for face in polys)
        if library:
            paint_faces.extend(material)
            indices.extend(palette.setdefault(m.material, len(palette)) for m in material)
        elif isinstance(material, list):
            indices.extend(palette.setdefault(m, len(palette)) for m in material)
        else:
            indices.extend([palette.setdefault(material, len(palette))]*len(polys))
    bpy.ops.object.mode_set(mode='OBJECT')
    data = bpy.data.meshes.new('Effect')
    data.from_pydata(vertices, [], faces)
    mesh = bpy.data.objects.new('Effect', data)
    scene.collection.objects.link(mesh)
    if library:
        from vfxbridge import motion_paint
        motion_paint.apply(data, library, palette, paint_faces)
    for i, (color, power) in enumerate(() if library else palette):
        mat = bpy.data.materials.new('Glow%03d' % i)
        mat.use_nodes = True
        mat.diffuse_color = (*color, 1)
        tree = mat.node_tree
        tree.nodes.clear()
        emitter = tree.nodes.new('ShaderNodeEmission')
        emitter.inputs['Color'].default_value = (*color, 1)
        emitter.inputs['Strength'].default_value = power
        out = tree.nodes.new('ShaderNodeOutputMaterial')
        tree.links.new(emitter.outputs[0], out.inputs['Surface'])
        data.materials.append(mat)
    data.polygons.foreach_set('material_index', indices)
    data.polygons.foreach_set('use_smooth', [True] * len(faces))
    if not library:
        uv = data.uv_layers.new()
    if not library and isinstance(batch[0][2], list):
        # All spell materials are flat swatches. Per-polygon default UVs would
        # otherwise split each shared vertex several times in the native mesh.
        uv.uv.foreach_set('vector', [.5, .5] * len(data.loops))
    data.update()
    mesh.parent = rig
    mesh.modifiers.new('Skin', 'ARMATURE').object = rig
    for name, vert_ids, motion in groups:
        mesh.vertex_groups.new(name=name).add(vert_ids, 1., 'REPLACE')
        pb = rig.pose.bones[name]
        pb.rotation_mode = 'QUATERNION'
        # Frame 0 corresponds to the first displayed frame. Hold the last pose one frame
        # so a 48-frame WebM and its native clip both last exactly 2 s at 24 fps.
        for f, (loc, rot, scale) in enumerate([*motion, motion[-1]]):
            pb.location, pb.rotation_quaternion, pb.scale = loc, rot, scale
            for key in ('location', 'rotation_quaternion', 'scale'):
                pb.keyframe_insert(data_path=key, frame=f, group=name)
    action = rig.animation_data.action
    action.name = clip
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for curve in bag.fcurves:
                    for k in curve.keyframe_points:
                        k.interpolation = 'LINEAR'
    scene.frame_set(0)
    bpy.ops.wm.save_as_mainfile(filepath=str(target), compress=True)


def main():
    folder = Path(sys.argv[sys.argv.index('--')+1])
    job = json.loads((folder/'job.json').read_text('utf-8'))
    scene = bpy.context.scene
    fps = scene.render.fps / scene.render.fps_base
    if job.get('mode') == 'animated':
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        uid = str(scene.get('work_id') or scene.get('id') or '')
        if uid.startswith(('ART-VFX-', 'ART-SP-')):
            if job.get('materialMode') == 'preserve':
                raise ValueError('图库专用采样需要自动处理或纯色，无法保留程序材质')
            # Use the effect's own conventions for Radiance, Falloff and trimmed curves.
            if (job.get('fps') or fps) != fps or not 1 <= fps <= 255 or int(fps) != fps:
                raise ValueError('原创特效须按场景原帧率采样，请留空帧率或匹配场景')
            cover = min(scene.frame_end, max(scene.frame_start, scene.frame_current))
            original = dict(id=uid, coverFrame=cover, frames=[scene.frame_start, scene.frame_end])
            parts, summary = sample(scene, original, folder)
            summary.update(mode='gallery', sourceId=uid, fps=int(fps), samples=scene.frame_end-scene.frame_start+1,
                           sourceFrames=original['frames'], approximatedShear=[])
        else:
            from vfxbridge.motion import sample_motion
            parts, summary = sample_motion(scene, job, track, MAX_PARTS, MAX_VERTICES)
            fps = job['fps']
    else:
        if fps != job['fps']:
            raise ValueError(f'frame rate mismatch {fps}')
        parts, summary = sample(scene, job, folder)
    assets = []
    library = None
    if summary.get('paintedMaterials'):
        from vfxbridge import motion_paint
        library = folder / 'paints.blend'
        motion_paint.save_library(library, summary['paintedMaterials'])
    for i, batch in enumerate(batches(parts, painted=bool(library)), 1):
        name = job['id'].replace('-', '_') + '_%02d' % i
        target = folder / (name + '.blend')
        make_rig(batch, target, int(fps), 'play', library)
        assets.append(dict(kind='effect', name=name, source=target.name, armature='Motion', fps=int(fps),
                           actions=['play'], animations={'play': {'playback':'once'}},
                           artBase=f'Art/Models/Mods/{job["mod"]}/{name}', materialMode='preserve' if library else 'auto'))
    if library:
        library.unlink()
    for filename, data in [('recipe.json', dict(schemaVersion=2, name=job['id'], mod=job['mod'], assets=assets)),
                           ('bake.json', summary)]:
        (folder/filename).write_text(json.dumps(data, ensure_ascii=False, indent=2), 'utf-8')


if __name__ == '__main__':
    main()
