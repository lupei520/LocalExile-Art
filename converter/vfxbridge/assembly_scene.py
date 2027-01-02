"""Blender background worker for assembly.py. Never save changes to the linked files."""
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Quaternion, Vector
import numpy as np


def inspect_layer(objects, library, spec, job):
    name = spec['name']
    rigs = [o for o in objects if o.type == 'ARMATURE']
    meshes = [o for o in objects if o.type == 'MESH']
    if len(rigs) != 1 or rigs[0].name != spec['armature'] or not meshes:
        raise ValueError(f'{name} 应包含指定骨架和绑定的网格')
    rig = rigs[0]
    if (any(o.library != library or o.is_missing or o.data.is_missing for o in [rig, *meshes])
            or any(o.find_armature() != rig or not o.data.loop_triangles for o in meshes)):
        raise ValueError(f'{name} 骨架或网格缺失或跨层绑定')
    anim = rig.animation_data
    act = anim.action if anim else None
    if (not act or act.library != library or act.name != job['action'] or act.is_missing
            or act.get('poe_playback') != job['playback'] or not anim.action_slot
            or (anim.use_nla and any(not t.mute and t.strips for t in anim.nla_tracks))):
        raise ValueError(f'{name} 请激活配方中唯一的动作并检查播放模式和 NLA 轨道')
    first, last = act.frame_range
    if not 0 <= first < last or not math.isfinite(last):
        raise ValueError(f'{name} 动作帧范围异常 {first}–{last}')
    return dict(name=name, actionFrames=[first, last], bones=len(rig.data.bones), meshes=len(meshes),
                triangles=sum(len(o.data.loop_triangles) for o in meshes),
                vertices=sum(len(o.data.vertices) for o in meshes))


def link_layer(out, scene, spec, job):
    name = spec['name']
    path = (out / spec['source']).resolve(strict=True)
    # Importer's meshes can live directly under the scene root, with no
    # linkable child collection. Read the scene first to also check its clock.
    with bpy.data.libraries.load(str(path), link=True) as (src, dst):
        if len(src.scenes) != 1:
            raise ValueError(f'{name} 请选择只有一个场景的导入工程')
        dst.scenes = src.scenes
    layer = dst.scenes[0]
    if not layer or layer.is_missing or layer.name != name:
        raise ValueError(f'{name} 导入场景名与配方不符，请检查引用的工程')
    render = layer.render
    if (render.fps / render.fps_base != job['fps'] or render.frame_map_old != render.frame_map_new
            or layer.frame_start != 0 or layer.frame_step != 1):
        raise ValueError(f'{name} 帧率、起始帧或时间重映射不符，请统一各层的时间轴')
    if not math.isclose(layer.unit_settings.scale_length, scene.unit_settings.scale_length):
        raise ValueError(f'{name} 场景单位缩放不一致')
    info = inspect_layer(layer.objects, layer.library, spec, job)
    if layer.frame_end != max(1, round(info['actionFrames'][1])):
        raise ValueError(f'{name} 时间轴结束帧与动作不符')
    group = bpy.data.collections.new(name)
    scene.collection.children.link(group)
    if group.name != name:
        raise ValueError(f'{name} 无法保留原始层名')
    for obj in layer.objects:
        if obj.type in ('MESH', 'ARMATURE'):
            group.objects.link(obj)
    bpy.data.scenes.remove(layer)
    return info


def setup_render(scene):
    scene.render.resolution_x, scene.render.resolution_y = 1280, 720
    scene.render.resolution_percentage = 100
    scene.render.filepath = '//frames/preview-'
    scene.world = bpy.data.worlds.new('Preview')
    scene.world.color = (.008, .014, .028)
    if not scene.world.node_tree:
        scene.world.use_nodes = True
    background = next(n for n in scene.world.node_tree.nodes if n.type == 'BACKGROUND')
    background.inputs['Color'].default_value = (*scene.world.color, 1)
    # A small bloom for HDR effect materials, only in the preview compositor.
    group = bpy.data.node_groups.new('Preview glow', 'CompositorNodeTree')
    group.interface.new_socket(name='Image', in_out='OUTPUT', socket_type='NodeSocketColor')
    layers = group.nodes.new('CompositorNodeRLayers')
    glow = group.nodes.new('CompositorNodeGlare')
    glow.inputs['Type'].default_value = 'Fog Glow'
    glow.inputs['Size'].default_value = .4
    glow.inputs['Strength'].default_value = .7
    glow.inputs['Threshold'].default_value = .72
    group.links.new(layers.outputs['Image'], glow.inputs['Image'])
    group.links.new(glow.outputs['Image'], group.nodes.new('NodeGroupOutput').inputs[0])
    scene.compositing_node_group = group


def setup_view(scene):
    # There is no camera in the native data. Estimate a common orthographic
    # view from the animated bounds without moving any of the imported layers.
    rotation = Quaternion((1, 0, 0), math.radians(41))
    inverse = rotation.inverted()
    points, areas = [], {}
    # Include single-frame bursts. Cap the work on long clips without ever
    # changing the scene playback or baking a second set of animation keys.
    count = min(240, scene.frame_end)
    frames = sorted({round(scene.frame_end * i / count) for i in range(count + 1)})
    for frame in frames:
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        areas[frame] = 0.
        for obj in scene.objects:
            evaluated = obj.evaluated_get(graph)
            matrix = evaluated.matrix_world
            if obj.type == 'ARMATURE':
                if not all(abs(v - (i == j)) < 1e-5 for i, row in enumerate(matrix) for j, v in enumerate(row)):
                    raise ValueError(f'{obj.library.name} 骨架世界原点、方向或缩放有偏移，帧 {frame}')
            elif obj.type == 'MESH':
                points.extend(inverse @ (matrix @ Vector(p)) for p in evaluated.bound_box)
                if not evaluated.hide_render:
                    # A collapsed particle still has a bounding box. Its
                    # evaluated face area is a better proxy for visibility.
                    faces = evaluated.data.polygons
                    area = np.empty(len(faces), dtype=np.float32)
                    faces.foreach_get('area', area)
                    areas[frame] += float(area.sum(dtype=np.float64))
    if not points or not all(math.isfinite(v) for p in points for v in p):
        raise ValueError('预览范围无效')
    low = Vector([min(axis) for axis in zip(*points)])
    high = Vector([max(axis) for axis in zip(*points)])
    center = rotation @ ((low + high) * .5)
    span = high - low
    size = max(.01, span.x, span.y * 16 / 9) * 1.12
    distance = max(size, span.z, .1) * 2
    camera = bpy.data.cameras.new('Preview')
    camera.type = 'ORTHO'
    camera.ortho_scale = size
    camera.clip_end = max(100, distance * 3)
    camera.clip_start = min(.01, size / 100)
    scene.camera = bpy.data.objects.new('Preview', camera)
    scene.collection.objects.link(scene.camera)
    scene.camera.rotation_euler = rotation.to_euler()
    scene.camera.location = center + rotation @ Vector((0, 0, distance))
    setup_render(scene)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'VIEW_3D':
                view = area.spaces.active
                view.region_3d.view_rotation = rotation
                view.region_3d.view_perspective = 'ORTHO'
                view.region_3d.view_location = center
                view.region_3d.view_distance = size * .78
                view.clip_end = camera.clip_end
                view.overlay.show_overlays = False
                view.shading.light = 'FLAT'
                view.shading.color_type = 'MATERIAL'
                view.shading.background_type = 'WORLD'
    peak = max(areas.values())
    if not all(math.isfinite(score) for score in areas.values()):
        raise ValueError('预览网格含非有限面积')
    # Prefer a central pose while the effect is active. Short impacts can
    # otherwise open on an entirely invisible frame.
    active = [f for f in frames if areas[f] >= peak * .7]
    scene.frame_set(min(active, key=lambda f: abs(f - scene.frame_end / 2)))
    return frames


def verify(out, job, expected, last):
    scene = bpy.context.scene
    if (not scene.get('poe_assembly') or len(bpy.data.scenes) != 1 or len(bpy.data.libraries) != len(expected)
            or len(scene.collection.children) != len(expected) or not scene.camera
            or (scene.frame_start, scene.frame_end, scene.render.fps) != (0, last, job['fps'])):
        raise ValueError('重开预览后场景、层数或时间轴不符')
    for spec, before in zip(job['layers'], expected, strict=True):
        group = scene.collection.children[spec['name']]
        library = group.objects[0].library
        if (not library or library.is_missing or not library.filepath.startswith('//')
                or Path(bpy.path.abspath(library.filepath)).resolve() != (out / spec['source']).resolve()):
            raise ValueError(f'{group.name} 未能保留工程相对链接')
        if inspect_layer(group.objects, library, spec, job) != before:
            raise ValueError(f'{group.name} 重开后几何或动作不符')


def main(out):
    job = json.loads((out / 'job.json').read_text('utf-8'))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = 'POE · 同步预览'
    scene['poe_assembly'] = job['recipe']
    scene.render.fps = job['fps']
    scene.render.fps_base = 1
    scene.frame_start = 0
    layers = []
    for spec in job['layers']:
        row = link_layer(out, scene, spec, job)
        if layers and any(abs(a - b) > 1e-4 for a, b in zip(row['actionFrames'], layers[0]['actionFrames'])):
            raise ValueError(f'{spec["name"]} 动作起止帧与其他层不一致')
        layers.append(row)
    scene.frame_end = last = max(1, round(layers[0]['actionFrames'][1]))
    if job.get('requirePacked'):
        missing = [image.name for image in bpy.data.images if image.library and not image.packed_file]
        if missing:
            raise ValueError(f'工程含未打包的贴图，请先在 Blender 中打包再保存 {missing[:4]}')
        if any(item.library for group in (bpy.data.cache_files, bpy.data.movieclips, bpy.data.sounds,
                                         bpy.data.volumes) for item in group):
            raise ValueError('便携工程不支持外部缓存、影片、声音或体积数据')
    samples = setup_view(scene)
    # Blender normalizes previously set relative paths against an unsaved
    # scene on each library load. Convert to relative only after the last link.
    sources = {(out / s['source']).resolve(): s['source'] for s in job['layers']}
    for lib in bpy.data.libraries:
        path = Path(lib.filepath).resolve()
        if path not in sources or lib.parent:
            raise ValueError(f'不支持额外引用外部库 {lib.name}')
        lib.filepath = '//' + sources[path]
    path = out / 'checking.blend'
    if path.exists():
        raise FileExistsError(path)
    bpy.ops.wm.save_as_mainfile(filepath=str(path), relative_remap=False, compress=True)
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    verify(out, job, layers, last)
    result = dict(blender=bpy.app.version_string, layers=layers, frames=[0, last], boundsSamples=samples,
                  previewFrame=bpy.context.scene.frame_current,
                  **{k: sum(a[k] for a in layers) for k in ('bones', 'meshes', 'vertices', 'triangles')})
    (out / 'scene.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), 'utf-8')


if __name__ == '__main__':
    main(Path(sys.argv[sys.argv.index('--') + 1]))
