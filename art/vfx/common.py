"""Small Blender authoring helpers for the original VFX studies."""

import bpy
from mathutils import Vector


def camera(scene, location, target, ortho_scale):
    data = bpy.data.cameras.new('Preview lens')
    data.type = 'ORTHO'
    data.ortho_scale = ortho_scale
    obj = bpy.data.objects.new('CAM-Preview', data)
    scene.collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat('-Z', 'Y').to_euler()
    scene.camera = obj
    return obj


def glow(name, color, strength):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color[:3], 1)
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()
    emit = tree.nodes.new('ShaderNodeEmission')
    emit.inputs['Color'].default_value = (*color[:3], 1)
    emit.inputs['Strength'].default_value = strength
    output = tree.nodes.new('ShaderNodeOutputMaterial')
    output.location = (200, 0)
    tree.links.new(emit.outputs['Emission'], output.inputs['Surface'])
    return mat


def curve(name, points, radius, material, cyclic=False):
    points = tuple(points)
    data = bpy.data.curves.new(name, 'CURVE')
    data.dimensions = '3D'
    data.bevel_depth = radius
    data.bevel_resolution = 2
    data.use_fill_caps = True
    spline = data.splines.new('POLY')
    spline.points.add(len(points) - 1)
    for p, coords in zip(spline.points, points):
        p.co = (*coords[:3], 1)
        if len(coords) > 3:
            p.radius = coords[3]
    spline.use_cyclic_u = cyclic
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    data.materials.append(material)
    return obj


def keys(target, property_name, pairs, linear=True):
    # Blender 5 layered actions: set interpolation only on keys written here.
    frames = set()
    for frame, value in pairs:
        setattr(target, property_name, value)
        target.keyframe_insert(data_path=property_name, frame=frame)
        frames.add(frame)
    if not linear or not frames:
        return
    anim = target.id_data.animation_data
    path = target.path_from_id(property_name) if target != target.id_data else property_name
    for layer in anim.action.layers:
        for strip in layer.strips:
            bag = strip.channelbag(anim.action_slot)
            if bag:
                for fcurve in bag.fcurves:
                    if fcurve.data_path == path:
                        for point in fcurve.keyframe_points:
                            if point.co.x in frames:
                                point.interpolation = 'LINEAR'


def setup(scene, end):
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.scale_length = 1
    scene.frame_start = 1
    scene.frame_end = end
    scene.render.engine = 'BLENDER_EEVEE'
    scene.eevee.taa_render_samples = 16
    scene.render.fps = 24
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.film_transparent = False
    scene.render.use_compositing = True
    scene.view_settings.view_transform = 'AgX'

    world = bpy.data.worlds.new('Midnight studio')
    world.use_nodes = True
    next(n for n in world.node_tree.nodes if n.type == 'BACKGROUND').inputs[0].default_value = (.006, .010, .022, 1)
    scene.world = world

    tree = bpy.data.node_groups.new('Preview · optical glow', 'CompositorNodeTree')
    scene.compositing_node_group = tree
    tree.interface.new_socket(name='Image', in_out='OUTPUT', socket_type='NodeSocketColor')
    source = tree.nodes.new('CompositorNodeRLayers')
    glare = tree.nodes.new('CompositorNodeGlare')
    glare.location = (230, 0)
    glare.inputs['Type'].default_value = 'Fog Glow'
    glare.inputs['Quality'].default_value = 'High'
    glare.inputs['Threshold'].default_value = .8
    glare.inputs['Size'].default_value = .36
    glare.inputs['Strength'].default_value = .48
    output = tree.nodes.new('NodeGroupOutput')
    output.location = (470, 0)
    tree.links.new(source.outputs['Image'], glare.inputs['Image'])
    tree.links.new(glare.outputs['Image'], output.inputs['Image'])
