"""Preview only the meshes and clips read back by the native exporter, in the original camera."""
import json
from pathlib import Path
import sys

import bpy
from mathutils import Matrix


def read(path):
    return json.loads(path.read_text('utf-8'))


def attach_material(mat, values, folder=None):
    tree = mat.node_tree
    tree.nodes.clear()
    moving_uv=None
    if isinstance(values,dict) and values.get('uvMotion'):
        policy=values['uvMotion']
        coords=tree.nodes.new('ShaderNodeTexCoord')
        tile=tree.nodes.new('ShaderNodeVectorMath')
        tile.operation='MULTIPLY'
        tile.inputs[1].default_value=(*policy['tiling'],1.)
        tree.links.new(coords.outputs['UV'],tile.inputs[0])
        drift=tree.nodes.new('ShaderNodeVectorMath')
        drift.operation='ADD'
        tree.links.new(tile.outputs[0],drift.inputs[0])
        scene=bpy.context.scene
        fps=scene.render.fps/scene.render.fps_base
        for frame in (0,max(1,scene.frame_end)):
            drift.inputs[1].default_value=(*[v*frame/fps for v in policy['velocity']],0.)
            drift.inputs[1].keyframe_insert(data_path='default_value',frame=frame)
        for layer in tree.animation_data.action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for key in curve.keyframe_points:
                            key.interpolation='LINEAR'
        moving_uv=drift.outputs[0]
    glow = tree.nodes.new('ShaderNodeEmission')
    if isinstance(values, dict):
        path = (folder/values['image']).resolve()
        if not path.is_relative_to(folder.resolve()):
            raise ValueError('Roundtrip texture outside build folder')
        texture = tree.nodes.new('ShaderNodeTexImage')
        texture.image = bpy.data.images.load(str(path), check_existing=True)
        if moving_uv is not None:
            tree.links.new(moving_uv,texture.inputs['Vector'])
        tree.links.new(texture.outputs['Color'], glow.inputs['Color'])
        tint = tree.nodes.new('ShaderNodeMixRGB')
        tint.blend_type = 'MULTIPLY'
        tint.inputs[0].default_value = 1
        tint.inputs[2].default_value = (*values['factor'], 1)
        tree.links.new(texture.outputs['Color'], tint.inputs[1])
        tree.links.new(tint.outputs[0], glow.inputs['Color'])
    else:
        glow.inputs['Color'].default_value = (*values, 1)
    surface = glow.outputs[0]
    if isinstance(values, dict) and values.get('alphaImage'):
        path = (folder/values['alphaImage']).resolve()
        if not path.is_relative_to(folder.resolve()):
            raise ValueError('Roundtrip alpha outside build folder')
        mask = tree.nodes.new('ShaderNodeTexImage')
        mask.image = bpy.data.images.load(str(path),check_existing=True)
        mask.image.colorspace_settings.is_data = True
        if moving_uv is not None:
            tree.links.new(moving_uv,mask.inputs['Vector'])
        alpha = mask.outputs['Color']
        if values['alphaMode']=='MASK':
            less = tree.nodes.new('ShaderNodeMath')
            less.operation = 'LESS_THAN'
            less.inputs[1].default_value = values['alphaCutoff']
            tree.links.new(alpha,less.inputs[0])
            invert = tree.nodes.new('ShaderNodeMath')
            invert.operation = 'SUBTRACT'
            invert.inputs[0].default_value = 1
            tree.links.new(less.outputs[0],invert.inputs[1])
            alpha = invert.outputs[0]
        mix = tree.nodes.new('ShaderNodeMixShader')
        tree.links.new(alpha,mix.inputs[0])
        tree.links.new(tree.nodes.new('ShaderNodeBsdfTransparent').outputs[0],mix.inputs[1])
        tree.links.new(surface,mix.inputs[2])
        surface = mix.outputs[0]
        mat.surface_render_method = 'DITHERED' if values['alphaMode']=='MASK' else 'BLENDED'
        mat.use_backface_culling = True
    out = tree.nodes.new('ShaderNodeOutputMaterial')
    tree.links.new(surface, out.inputs['Surface'])


def assemble(scene, folder, item):
    previous = set(scene.objects)
    bpy.ops.import_scene.gltf(filepath=str(folder/item['glb']), import_pack_images=True)
    new = set(scene.objects) - previous
    rigs = [o for o in new if o.type == 'ARMATURE']
    if len(rigs) != 1 or not rigs[0].animation_data or not rigs[0].animation_data.action:
        raise ValueError(f'no active roundtrip action for {item["glb"]}')
    used = set()
    for o in new:
        if o.type != 'MESH':
            continue
        for mat in o.data.materials:
            ref = mat.get('poe_material')
            if not ref:
                ref = item['names'][mat.name.split('.')[0]]
            attach_material(mat, item['materials'][ref], folder)
            used.add(ref)
    if used != set(item['materials']):
        raise ValueError(f'roundtrip material coverage mismatch: {used}')


def main():
    argv = sys.argv[sys.argv.index('--')+1:]
    folder = Path(argv[0])
    job = read(folder/'job.json')
    bake = read(folder/'bake.json')
    info = bake['camera']
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = job['fps']
    scene.frame_start, scene.frame_end = 0, job['frames'][1]-job['frames'][0]
    scene.render.engine = 'BLENDER_EEVEE'
    scene.eevee.taa_render_samples = 8
    scene.render.resolution_x, scene.render.resolution_y = 640, 360
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.world = bpy.data.worlds.new('Review')
    scene.world.use_nodes = True
    bg = next(n for n in scene.world.node_tree.nodes if n.type == 'BACKGROUND')
    bg.inputs[0].default_value = (.006, .010, .022, 1.)
    camera = bpy.data.cameras.new('Source lens')
    camera.type = 'ORTHO'
    camera.ortho_scale = info['scale']
    scene.camera = bpy.data.objects.new('Camera', camera)
    scene.collection.objects.link(scene.camera)
    scene.camera.matrix_world = Matrix(info['matrix'])
    for item in read(folder/'layers.json'):
        assemble(scene, folder, item)
    group = bpy.data.node_groups.new('Preview glow', 'CompositorNodeTree')
    group.interface.new_socket(name='Image', in_out='OUTPUT', socket_type='NodeSocketColor')
    layers = group.nodes.new('CompositorNodeRLayers')
    glow = group.nodes.new('CompositorNodeGlare')
    glow.inputs['Type'].default_value = 'Fog Glow'
    glow.inputs['Size'].default_value = .36
    glow.inputs['Strength'].default_value = .5
    glow.inputs['Threshold'].default_value = .75
    if 'glow' in info:
        # Use the artwork's lens settings on the native emission pass. Compensate
        # for opaque swatch approximations only. Preserved UV-flow PNGs already
        # carry real alpha, just like radial surface bakes, and need no boost.
        painted = bool(bake.get('surfaceBakes') or bake.get('flowPaints'))
        optics = info['glow']
        scene.view_settings.exposure = info['exposure']
        glow.inputs['Quality'].default_value = 'High'
        glow.inputs['Size'].default_value = optics['Size']
        glow.inputs['Strength'].default_value = optics['Strength'] * (1. if painted else 2.4)
        glow.inputs['Threshold'].default_value = optics['Threshold'] * (1. if painted else .43)
        # A short-range bloom combines the same HDR emission at two scales.
        blur = group.nodes.new('CompositorNodeBlur')
        blur.inputs['Size'].default_value = (6., 6.)
        mix = group.nodes.new('ShaderNodeMixRGB')
        mix.inputs[0].default_value = 0. if painted else .58
        group.links.new(layers.outputs['Image'], blur.inputs['Image'])
        group.links.new(layers.outputs['Image'], mix.inputs[1])
        group.links.new(blur.outputs['Image'], mix.inputs[2])
        group.links.new(mix.outputs[0], glow.inputs['Image'])
    else:
        group.links.new(layers.outputs['Image'], glow.inputs['Image'])
    group.links.new(glow.outputs['Image'], group.nodes.new('NodeGroupOutput').inputs[0])
    scene.compositing_node_group = group
    scene.frame_set(job['coverFrame']-job['frames'][0])
    scene.render.filepath = '//frames/rt-'
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'roundtrip.blend'), compress=True)
    frames = list(map(int, argv[1:])) or range(scene.frame_end + 1)
    for f in frames:
        scene.frame_set(f)
        scene.render.filepath = str(folder/'frames'/('rt-%04d.png' % f))
        bpy.ops.render.render(write_still=True)


if __name__ == '__main__':
    main()
