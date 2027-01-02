"""Blender background worker. Convert only the GLBs produced by importer.py."""
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vfxbridge.bind_normals import import_glb, verify_cache


def image_node(tree, folder, filename, y, node=None):
    image = bpy.data.images.load(str(folder/filename), check_existing=True)
    image.pack()
    if node is None:
        node = tree.nodes.new('ShaderNodeTexImage')
        node.location = (-750, y)
    node.image = image
    return node


def images_in(tree, seen=None):
    """Include packed vertex samplers as well as surface textures."""
    if tree is None:return []
    seen=set() if seen is None else seen
    if tree in seen:return []
    seen.add(tree);result=[]
    for node in tree.nodes:
        if node.type=='TEX_IMAGE':result.append(node.image)
        elif node.bl_idname=='GeometryNodeImageTexture':
            image_socket=node.inputs.get('Image')
            if image_socket is not None and not image_socket.is_linked:
                result.append(image_socket.default_value)
        if node.type=='GROUP' and node.node_tree:
            result.extend(images_in(node.node_tree,seen))
        # Image sockets on nested groups can carry a caller's image binding.
        for socket in node.inputs:
            if socket.type=='IMAGE' and not socket.is_linked and socket.default_value is not None:
                result.append(socket.default_value)
    return list(dict.fromkeys(result))


def restore_alpha(tree, target, base, entry):
    """Correct the default mask from LECE using the native material graph."""
    previous = target.links[0].from_node if target.links else None
    source = base.outputs['Alpha']
    if entry['alphaMode'] == 'MASK':
        # glTF represents alpha >= cutoff as 1 - (alpha < cutoff). Keep the
        # imported node layout when available, including the equality case.
        if previous and previous.type == 'MATH' and previous.operation == 'SUBTRACT' and previous.inputs[1].links:
            test = previous.inputs[1].links[0].from_node
            if test.type == 'MATH' and test.operation == 'LESS_THAN' and test.inputs[0].links and (
                    test.inputs[0].links[0].from_socket == source):
                test.inputs[1].default_value = entry['alphaCutoff']
                return
        test = tree.nodes.new('ShaderNodeMath')
        test.operation = 'LESS_THAN'
        test.inputs[1].default_value = entry['alphaCutoff']
        test.location = (-420, 120)
        tree.links.new(source, test.inputs[0])
        invert = tree.nodes.new('ShaderNodeMath')
        invert.operation = 'SUBTRACT'
        invert.inputs[0].default_value = 1
        invert.location = (-230, 120)
        tree.links.new(test.outputs[0], invert.inputs[1])
        source = invert.outputs[0]
    tree.links.new(source, target)
    # Remove only the disconnected mask nodes created by the GLB importer.
    frame = previous.parent if previous else None
    while previous and previous.type == 'MATH' and not previous.outputs[0].is_linked:
        parent = next((s.links[0].from_node for s in previous.inputs if s.links), None)
        tree.nodes.remove(previous)
        previous = parent
    if frame and frame.type == 'FRAME' and not any(n.parent == frame for n in tree.nodes):
        tree.nodes.remove(frame)


def restore(mat, entry, folder):
    tree = mat.node_tree
    bsdf = next(n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED')
    for native, socket in (('MetallicFactor', 'Metallic'), ('RoughnessFactor', 'Roughness')):
        if native in entry:
            bsdf.inputs[socket].default_value = float(entry[native])
    color = bsdf.inputs['Base Color']
    base = color.links[0].from_node if color.links and color.links[0].from_node.type == 'TEX_IMAGE' else None
    if 'AlbedoTransparency_TEX_png' in entry:
        base = image_node(tree, folder, entry['AlbedoTransparency_TEX_png'], 400, base)
        tree.links.new(base.outputs['Color'], color)
    if base and entry.get('alphaMode') and not entry.get('baseColorFallback'):
        restore_alpha(tree, bsdf.inputs['Alpha'], base, entry)
    if 'NormalGlossAO_TEX_png' in entry:
        packed = image_node(tree, folder, entry['NormalGlossAO_TEX_png'], -580)
        packed.label = 'NormalGlossAO · 原始通道'
        packed.image.colorspace_settings.is_data = True
        packed.image.alpha_mode = 'CHANNEL_PACKED'
        packed['poe_texture'] = entry['NormalGlossAO_TEX']
    if 'Emissive_TEX' in entry.get('missingTextures', []):
        bsdf.inputs['Emission Strength'].default_value = 0
    elif 'Emissive_TEX_png' in entry or 'EmissiveColor' in entry or 'EmissiveFactor' in entry:
        factor = entry.get('EmissiveFactor', [1, 1, 1])
        if isinstance(factor, (int, float)):
            factor = [factor] * 3
        color = entry.get('EmissiveColor', [1, 1, 1])
        rgb = [float(factor[i])*float(color[i]) for i in range(3)]
        if not all(math.isfinite(x) and x >= 0 for x in rgb):
            raise ValueError(f'无效自发光参数 {mat.name}')
        strength = max(rgb)
        tint = [x/(strength or 1) for x in rgb]
        target = bsdf.inputs['Emission Color']
        bsdf.inputs['Emission Strength'].default_value = strength
        target.default_value = (*tint, 1)
        if 'Emissive_TEX_png' in entry:
            node = image_node(tree, folder, entry['Emissive_TEX_png'], -100)
            source = node.outputs['Color']
            if strength and min(tint) < .999999:
                # The glTF exporter recognises the RGBA Mix node as a colour
                # multiplier. The legacy MixRGB node silently loses its tint.
                mix = tree.nodes.new('ShaderNodeMix')
                mix.location = (-400, -100)
                mix.data_type = 'RGBA'
                mix.blend_type = 'MULTIPLY'
                mix.clamp_result = False
                mix.inputs[0].default_value = 1
                a, b = [socket for socket in mix.inputs if socket.type == 'RGBA']
                b.default_value = (*tint, 1)
                tree.links.new(source, a)
                source = next(socket for socket in mix.outputs if socket.type == 'RGBA')
                mat['poe_emission_tint'] = tint
            tree.links.new(source, target)
    # Solid mode should display a representative colour even for the black-base VFX swatches.
    for socket in ('Emission Color', 'Base Color'):
        links = bsdf.inputs[socket].links
        if links and links[0].from_node.type == 'TEX_IMAGE':
            image = links[0].from_node.image
            mat.diffuse_color = (*image.pixels[:3], 1)
            break


def omit_effect_material(mat, reason):
    """Retain source geometry/nodes while omitting an unimplemented surface."""
    mat.use_nodes=True
    tree=mat.node_tree
    output=next((n for n in tree.nodes if n.type=='OUTPUT_MATERIAL' and n.is_active_output),None)
    if output is None:output=tree.nodes.new('ShaderNodeOutputMaterial')
    transparent=tree.nodes.new('ShaderNodeBsdfTransparent')
    transparent.label='Source effect surface omitted: '+reason
    tree.links.new(transparent.outputs[0],output.inputs['Surface'])
    mat['poe_preview_omitted']=True
    mat['poe_preview_omission_reason']=reason


def import_asset(out, job):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = job['name']
    runtime = job.get('runtime', {})
    scene.render.fps = job['fps']
    scene.render.fps_base = 1
    glb = out/job['glb'] if job.get('glb') else out/'work'/job['name']/'native.glb'
    bind_normals=None
    if job.get('glb'):
        status, bind_normals = import_glb(glb)
        if 'FINISHED' not in status:raise ValueError(f'GLB 导入失败 {glb}')
    else:
        from vfxbridge.effect_blender import import_armature
        import_armature(scene,job['runtime']['animationData'],job['fps'])
    imported_actions={a.name:a for a in bpy.data.actions}
    from vfxbridge.effect_blender import source_attributes
    envelopes=source_attributes([o for o in scene.objects if o.type=='MESH'],
                                job.get('runtime',{}).get('animationData'),job.get('defaultAnimation'))
    by_path = {m['path']: m for m in job['materials'] if m['path']}
    by_name = {m['name']: m for m in job['materials']}
    for mat in bpy.data.materials:
        entry = by_path.get(mat.get('poe_material')) or by_name.get(mat.name)
        if entry:
            if not (job['kind']=='effect' and entry.get('effectGraphError')):
                restore(mat, entry, glb.parent)
            if entry.get('effectGraph'):
                from vfxbridge.effect_shader import compile_material
                from vfxbridge.effect_graph import UnsupportedGraph
                from vfxbridge.effect_geometry import _managed as managed_geometry_varying
                payload=entry['effectGraph']
                meshes=[o for o in scene.objects if o.type=='MESH' and mat.name in o.data.materials]
                attributes={o.data.color_attributes.active_color.name if o.data.color_attributes.active_color else None for o in meshes}
                try:
                    if len(attributes)>1:raise UnsupportedGraph('Material is shared by incompatible vertex color attributes')
                    compile_material(mat,payload['document'],payload['graphs'],
                                     {k:str(glb.parent/v) for k,v in payload['textures'].items()},
                                     fps=job['fps'],color_attribute=next(iter(attributes),None),
                                     envelopes=envelopes,source_positions=True,
                                     vertex_fade_meshes=meshes,
                                     terrain_plane=runtime.get('terrainPlaneNativeHeight'),
                                     loop_envelopes=runtime.get('previewFrames') is not None,
                                     deformed_positions=any(any(not managed_geometry_varying(modifier) for modifier in o.modifiers)
                                                            or bool(o.data.shape_keys) for o in meshes))
                except UnsupportedGraph as exc:
                    mat['poe_effect_graph_error']=str(exc)
            elif entry.get('effectGraphError'):
                mat['poe_effect_graph_error']=entry['effectGraphError']
            if job['kind']=='effect' and mat.get('poe_effect_graph_error'):
                omit_effect_material(mat,mat['poe_effect_graph_error'])
            if entry.get('sourceMaterial'):
                bpy.data.texts.new(mat.name + '.source.mat').write(entry['sourceMaterial'].replace(chr(13)+chr(10),chr(10)))
    clips = imported_actions
    if clips.keys() != job['actions'].keys():
        raise ValueError(f'Blender 动作名发生变化 {list(clips)}')
    for name, act in clips.items():
        act.use_fake_user = True
        policy = job['actions'][name]
        act['poe_playback'] = policy['playback']
        act['poe_events'] = json.dumps(policy['events'], ensure_ascii=False)
        for event in policy['events']:
            marker = act.pose_markers.new(event['name'])
            marker.frame = round(event['ms'] * job['fps'] / 1000)
    scene.frame_start = 0
    scene.frame_end = max(1, max((round(a.frame_range[1]) for a in clips.values()), default=1))
    geometry_objects=[obj for obj in scene.objects if obj.type=='MESH' and obj.get('poe_geometry_vertex_fades')]
    if geometry_objects:
        from vfxbridge.effect_geometry import key_geometry_uniforms,linear_geometry_clocks
        from vfxbridge.effect_blender import linear_keys
        for frame in range(scene.frame_start,scene.frame_end+1):
            scene.frame_set(frame)
            for obj in geometry_objects:
                key_geometry_uniforms(obj,color=tuple(obj.color),time=frame/scene.render.fps,frame=frame)
        for obj in geometry_objects:
            linear_keys(obj);linear_geometry_clocks(obj)
    # Show a mid-motion frame. The first VFX sample can be scaled down to zero.
    rig = next((o for o in scene.objects if o.type == 'ARMATURE'), None)
    if rig and job.get('defaultAnimation'):
        # glTF import enables an NLA track per clip. Select the AO's default
        # explicitly while retaining every imported track and Action for editing.
        for track in rig.animation_data.nla_tracks:
            track.mute = True
        action = clips[job['defaultAnimation']]
        rig.animation_data.action = action
        if len(action.slots):
            rig.animation_data.action_slot = action.slots[0]
        scene['poe_default_animation'] = job['defaultAnimation']
    runtime = job.get('runtime', {})
    if runtime.get('sourceAO'):
        bpy.data.texts.new('Source.ao').write(runtime['sourceAO'].replace(chr(13)+chr(10),chr(10)))
    scene['poe_import_warnings'] = json.dumps(job.get('warnings', []), ensure_ascii=False)
    scene['poe_runtime_references'] = json.dumps({k: v for k, v in runtime.items() if k != 'sourceAO'}, ensure_ascii=False)
    if runtime.get('particleData'):
        from vfxbridge.effect_particle_bake import bake as bake_particles
        # Other retained Actions may be longer than the selected PET clip.
        # Bake and play the chosen action's interval, without a clamped tail.
        scene.frame_end=max(1,round(clips[job['defaultAnimation']].frame_range[1]))
        extended=runtime.get('previewFrames') is not None
        if extended:
            from vfxbridge.effect_blender import cycle_keys
            source=rig.animation_data.action
            preview=source.copy();preview.name=source.name+' runtime preview loop'
            preview['poe_preview_source_action']=source.name
            rig.animation_data.action=preview
            if len(preview.slots):rig.animation_data.action_slot=preview.slots[0]
            cycle_keys(rig)
            scene.frame_end=runtime['previewFrames']
        bake_particles(scene,runtime['particleData'],runtime['animationData'],glb.parent,0,scene.frame_end,
                       loop_pose=extended,terrain_plane=runtime.get('terrainPlaneNativeHeight'))
        scene.render.engine='CYCLES';scene.cycles.samples=24;scene.cycles.use_denoising=True
        scene.cycles.transparent_max_bounces=128
        scene.render.resolution_x=1280;scene.render.resolution_y=720;scene.render.resolution_percentage=100
        scene.render.filepath=str(out/(job['name']+'-preview.png'))
        scene.world=bpy.data.worlds.new('Effect review background');scene.world.use_nodes=True
        background=next(n for n in scene.world.node_tree.nodes if n.type=='BACKGROUND')
        background.inputs[0].default_value=(.004,.006,.009,1.)
    active = rig.animation_data.action if rig and rig.animation_data else None
    scene.frame_set(round(sum(active.frame_range) / 2) if active else 0)
    meshes = [o for o in scene.objects if o.type == 'MESH']
    def bounds():
        bpy.context.view_layer.update()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        evaluated = [o.evaluated_get(depsgraph) for o in meshes]
        return [o.matrix_world @ Vector(p) for o in evaluated if len(o.data.polygons)
                for p in o.bound_box]
    corners = bounds()
    if active and job['kind'] == 'effect' and meshes:
        # Many one-shot effects have already collapsed at the middle key. Pick
        # a visible pose without changing the source Action or its timing.
        first, last = (0,scene.frame_end) if runtime.get('previewFrames') is not None else active.frame_range
        candidates = [];original_frame = scene.frame_current
        for fraction in (0, .02, .08, .15, .3, .5, .75, 1):
            frame = round(first + (last - first) * fraction)
            scene.frame_set(frame)
            points = bounds()
            if not points:continue
            size = [max(axis)-min(axis) for axis in zip(*points)]
            area = size[0]*size[1] + size[1]*size[2] + size[0]*size[2]
            candidates.append((area, frame, points))
        if candidates:
            _, frame, corners = max(candidates, key=lambda item: item[0])
            scene.frame_set(frame)
        else:
            scene.frame_set(original_frame)
            corners = bounds()
    scene['poe_preview_frame'] = scene.frame_current
    if corners:
        axes=list(zip(*corners))
        center = Vector([(min(axis)+max(axis))/2 for axis in axes])
        radius = max((p-center).length for p in corners)
        geometry=dict(status='bounded',bounds=[[min(axis) for axis in axes],[max(axis) for axis in axes]])
        for screen in bpy.data.screens:
            for area in screen.areas:
                if area.type == 'VIEW_3D':
                    view = area.spaces.active
                    view.region_3d.view_location = center
                    view.region_3d.view_distance = max(.1, radius * 3)
                    view.clip_end = max(view.clip_end, radius * 10)
                    view.shading.color_type = 'MATERIAL'
                    if runtime.get('particleData'):
                        view.region_3d.view_perspective='CAMERA';view.shading.type='RENDERED'
                        view.overlay.show_overlays=False
    else:
        geometry=dict(status='empty',bounds=None,diagnostic=
            'No imported or generated mesh surfaces have preview bounds; inspect particleBake.errors')
    scene['poe_preview_geometry']=json.dumps(geometry)
    path = out/(job['name']+'.blend')
    if path.exists():
        raise FileExistsError(path)
    bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)
    report = inspect_scene(job)
    if bind_normals is not None:verify_cache(bind_normals)
    report['bindNormals'] = bind_normals
    (glb.parent/'scene.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), 'utf-8')


def inspect_scene(job):
    scene = bpy.context.scene
    inv = job['native']
    rigs = [o for o in scene.objects if o.type == 'ARMATURE']
    meshes = [o for o in scene.objects if o.type == 'MESH' and not o.get('poe_generated_effect')]
    tris = sum(len(o.data.loop_triangles) for o in meshes)
    if (not meshes and not job.get('pureParticles')) or tris != inv['triangles'] or [len(o.data.bones) for o in rigs] != inv['skins']:
        raise ValueError(f'保存后网格或骨架计数不符 {job["name"]}')
    rig = rigs[0] if rigs else None
    if rig:
        for obj in meshes:
            if obj.find_armature() != rig or not obj.vertex_groups:
                raise ValueError(f'缺少蒙皮绑定 {obj.name}')
            deform_groups = {g.index for g in obj.vertex_groups if g.name in rig.data.bones}
            if any(not math.isclose(sum(g.weight for g in v.groups if g.group in deform_groups), 1, abs_tol=.01)
                   for v in obj.data.vertices):
                raise ValueError(f'顶点蒙皮权重不完整 {obj.name}')
    if inv['animations'] and not (rig and rig.animation_data and rig.animation_data.action):
        raise ValueError('缺少当前动作')
    actions = {}
    for anim in inv['animations']:
        action = bpy.data.actions[anim['name']]
        first, last = action.frame_range
        if abs(last / scene.render.fps - anim['seconds']) > .0011:
            raise ValueError(f'动作时长变化 {action.name} {last} frames')
        channels = [fc for layer in action.layers for strip in layer.strips
                    for bag in strip.channelbags for fc in bag.fcurves]
        if not channels or not any(fc.data_path.startswith('pose.bones[') for fc in channels):
            raise ValueError(f'缺少骨骼动画通道 {action.name}')
        policy = job['actions'][action.name]
        marker_frames = [marker.frame for marker in action.pose_markers]
        if (action.get('poe_playback') != policy['playback'] or json.loads(action['poe_events']) != policy['events'] or
                marker_frames != [round(event['ms'] * scene.render.fps / 1000) for event in policy['events']]):
            raise ValueError(f'动作播放模式或事件丢失 {action.name}')
        actions[action.name] = dict(frames=[first, last], curves=len(channels),
                                    playback=policy['playback'], eventFrames=marker_frames,
                                    keyframes=sum(len(fc.keyframe_points) for fc in channels))
    geometry_varyings=[]
    for obj in scene.objects:
        if obj.type!='MESH':continue
        for modifier in obj.modifiers:
            if modifier.type!='NODES' or modifier.node_group is None:continue
            images=images_in(modifier.node_group)
            if any(not im or not im.packed_file for im in images):
                raise ValueError(f'顶点计算贴图未打包 {obj.name}/{modifier.name}')
            geometry_varyings.append(dict(object=obj.name,modifier=modifier.name,
                                          group=modifier.node_group.name,packed=[im.name for im in images]))
    materials = []
    for mat in bpy.data.materials:
        # Particle prototype GLBs can leave orphan mesh/material datablocks.
        # Retain their diagnostic entry, but distinguish actual scene faces
        # from data that cannot contribute to the preview surface.
        scene_users=[]
        scene_polygons=0
        for obj in scene.objects:
            if obj.type!='MESH':continue
            slots={i for i,slot in enumerate(obj.material_slots) if slot.material==mat}
            faces=sum(p.material_index in slots for p in obj.data.polygons) if slots else 0
            if faces:
                scene_users.append(obj.name)
                scene_polygons+=faces
        nodes = mat.node_tree.nodes
        shader = next((n for n in nodes if n.type == 'BSDF_PRINCIPLED'),None)
        images = images_in(mat.node_tree)
        if any(not im or not im.packed_file for im in images):
            raise ValueError(f'贴图未打包 {mat.name}')
        data_maps = [n for n in nodes if n.get('poe_texture')]
        if any(n.image.alpha_mode != 'CHANNEL_PACKED' or not n.image.colorspace_settings.is_data for n in data_maps):
            raise ValueError(f'复合贴图通道保存异常 {mat.name}')
        materials.append(dict(name=mat.name, path=mat.get('poe_material'), packed=[i.name for i in images],
                              sceneUsers=sorted(scene_users),scenePolygonCount=scene_polygons,
                              dataTextures=[n['poe_texture'] for n in data_maps],
                              emissionTinted='poe_emission_tint' in mat,
                              emissionStrength=shader.inputs['Emission Strength'].default_value if shader else None,
                              effectGraph=json.loads(mat['poe_effect_graph']) if mat.get('poe_effect_graph') else None,
                              effectGraphError=mat.get('poe_effect_graph_error'),
                              previewOmitted=bool(mat.get('poe_preview_omitted')),
                              previewOmissionReason=mat.get('poe_preview_omission_reason')))
    if {m['path'] for m in job['materials'] if m['path']} - {m['path'] for m in materials}:
        raise ValueError('保存后丢失原生材质绑定')
    return dict(blender=bpy.app.version_string, meshes=[o.name for o in meshes], triangles=tris,
                frameRange=[scene.frame_start,scene.frame_end],
                particleBake=json.loads(scene['poe_particle_bake']) if scene.get('poe_particle_bake') else None,
                previewGeometry=json.loads(scene['poe_preview_geometry']) if scene.get('poe_preview_geometry') else None,
                previewFrame=scene.frame_current,
                vertices=sum(len(o.data.vertices) for o in meshes), armature=rig.name if rig else None,
                bones=[b.name for b in rig.data.bones] if rig else [], actions=actions, materials=materials,
                geometryVaryings=geometry_varyings)


if __name__ == '__main__':
    folder = Path(sys.argv[sys.argv.index('--') + 1])
    for item in json.loads((folder/'work/job.json').read_text('utf-8'))['assets']:
        import_asset(folder, item)
