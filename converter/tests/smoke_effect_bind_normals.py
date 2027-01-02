"""Verify raw bind normals at pre-world stages without changing split normals."""
from pathlib import Path
import argparse
import json
import math
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

def graph(stage):
    return dict(lighting_disabled=True, nodes=[
        dict(type='MultiplyConst3', parameters=[dict(value=.5)]),
        dict(type='AddConst3', parameters=[dict(value=.5)])], links=[
        dict(src=dict(type='InputVertexNormal', stage=stage), dst=dict(type='MultiplyConst3', variable='a')),
        dict(src=dict(type='MultiplyConst3'), dst=dict(type='AddConst3', variable='a')),
        dict(src=dict(type='AddConst3'), dst=dict(type='AlbedoColor', stage='PreLighting', swizzle='xyz'))])

def build(folder):
    import bpy
    from mathutils import Vector, Matrix
    from vfxbridge.effect_blender import mesh_bind_normals, native_vector, source_attributes
    from vfxbridge.effect_shader import compile_material
    bpy.ops.wm.read_factory_settings(use_empty=True)
    metadata = []
    for index, name in enumerate(('identity', 'rotated', 'nonuniform', 'hard-edge')):
        scene = bpy.context.scene if index == 0 else bpy.data.scenes.new(name)
        scene.name = name
        bpy.context.window.scene = scene
        scene.render.engine = 'CYCLES'
        scene.cycles.samples = 4
        scene.cycles.use_denoising = False
        scene.render.resolution_x = 800
        scene.render.resolution_y = 300
        scene.render.resolution_percentage = 100
        scene.render.film_transparent = True
        vertices = [Vector(p) for p in ((-1,-1,0),(1,-1,0),(1,1,0),(-1,1,0))]
        if name == 'nonuniform':
            authored = Matrix.Rotation(math.pi/4, 4, 'Y')
            vertices = [authored @ v for v in vertices]
        base = bpy.data.meshes.new(name+' source')
        base.from_pydata(vertices, [], [(0,1,2),(0,2,3)])
        base.update()
        if name == 'hard-edge':
            for face in base.polygons: face.use_smooth = True
            base.normals_split_custom_set([(0,0,1)]*3+[(.6,0,.8)]*3)
        normals = [Vector(n.vector) for n in base.corner_normals]
        prototype = bpy.data.objects.new(name+' prototype', base)
        scene.collection.objects.link(prototype)
        source_attributes([prototype])
        attribute = mesh_bind_normals(base)
        assert attribute.data_type == 'FLOAT_VECTOR' and attribute.domain == 'CORNER'
        assert [tuple(n.vector) for n in base.corner_normals] == [tuple(n) for n in normals]
        if name in ('rotated','hard-edge'):
            prototype.rotation_euler = (.4, .2, .7)
        if name == 'nonuniform':
            prototype.scale = (3., 1., .5)
        if name == 'hard-edge':
            prototype.scale = (1.4, .8, 1.1)
        bpy.context.view_layer.update()
        normal_matrix = prototype.matrix_world.to_3x3().inverted().transposed()
        facing = (normal_matrix @ base.polygons[0].normal).normalized()
        camera = bpy.data.objects.new(name+' camera', bpy.data.cameras.new(name+' camera'))
        scene.collection.objects.link(camera)
        camera.location = facing*12
        camera.rotation_euler = (-facing).to_track_quat('-Z','Y').to_euler()
        camera.data.type = 'ORTHO'
        camera.data.ortho_scale = 11.
        scene.camera = camera
        camera_right = camera.rotation_euler.to_matrix() @ Vector((1,0,0))
        objects = []
        for column, (kind, stage) in enumerate((('bind-init','VertexInit'),('bind-local','LocalTransform'),('world','WorldTransform'))):
            obj = prototype.copy()
            obj.name = name+' '+kind
            obj.data = base.copy()
            scene.collection.objects.link(obj)
            obj.location = camera_right*((column-1)*3.5)
            material = bpy.data.materials.new(obj.name)
            compile_material(material, dict(graphinstances=[dict(parent='g')]), {'g':graph(stage)},
                             {}, source_positions=True, mode='Opaque')
            obj.data.materials.append(material)
            objects.append(dict(name=obj.name, kind=kind, stage=stage))
        bpy.data.objects.remove(prototype, do_unlink=True)
        bpy.context.view_layer.update()
        points = []
        for face_index in ([0,1] if name == 'hard-edge' else [0]):
            polygon = base.polygons[face_index]
            center = sum((base.vertices[v].co for v in polygon.vertices), Vector())/len(polygon.vertices)
            n_local = normals[polygon.loop_start]
            n_world = (normal_matrix @ n_local).normalized()
            points.append(dict(face=face_index, localCenter=list(center), bindNormalNative=list(native_vector(n_local)),
                               worldNormalNative=list(native_vector(n_world))))
        metadata.append(dict(scene=name, objects=objects, points=points, sourceCornerNormals=[list(n) for n in normals]))
    invalid = bpy.data.meshes.new('Invalid source attribute')
    invalid.attributes.new('.poe_fx_bind_normal','FLOAT_VECTOR','POINT')
    try:
        mesh_bind_normals(invalid)
    except ValueError as exc:
        assert 'CORNER' in str(exc)
    else:
        raise AssertionError('Incompatible bind-normal attribute was silently accepted')
    bpy.data.meshes.remove(invalid)
    (folder/'metadata.json').write_text(json.dumps(metadata, indent=2), 'utf-8')
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'normal.blend'), compress=True)

def verify(folder):
    import bpy
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector
    metadata = json.loads((folder/'metadata.json').read_text('utf-8'))
    rows = []
    for row in metadata:
        scene = bpy.data.scenes[row['scene']]
        bpy.context.window.scene = scene
        for item in row['objects']:
            mesh = bpy.data.objects[item['name']].data
            assert [list(n.vector) for n in mesh.corner_normals] == row['sourceCornerNormals']
            attribute = mesh.attributes['.poe_fx_bind_normal']
            assert attribute.data_type == 'FLOAT_VECTOR' and attribute.domain == 'CORNER'
        scene.render.image_settings.file_format = 'OPEN_EXR'
        scene.render.image_settings.color_depth = '32'
        scene.render.filepath = str(folder/(scene.name+'.exr'))
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(scene.render.filepath, check_existing=False)
        width, height = image.size
        pixels = list(image.pixels)
        for item in row['objects']:
            obj = bpy.data.objects[item['name']]
            for point in row['points']:
                pos = world_to_camera_view(scene, scene.camera, obj.matrix_world @ Vector(point['localCenter']))
                x, y = round(pos.x*width), round(pos.y*height)
                rgba = pixels[(y*width+x)*4:(y*width+x)*4+4]
                key = 'worldNormalNative' if item['kind']=='world' else 'bindNormalNative'
                expected = [v*.5+.5 for v in point[key]]
                error = max(abs(a-b) for a,b in zip(rgba[:3],expected))
                rows.append(dict(scene=scene.name, object=item['name'], kind=item['kind'], face=point['face'],
                                 sample=[x,y], rgba=rgba, expected=expected, maxError=error,
                                 ok=error < 2e-4 and abs(rgba[3]-1.) < 1e-6))
        scene.render.image_settings.file_format = 'PNG'
        scene.render.image_settings.color_depth = '8'
        bpy.data.images['Render Result'].save_render(str(folder/(scene.name+'.png')), scene=scene)
    result = dict(ok=all(row['ok'] for row in rows), reopened=True, cases=rows,
                  rawCornerNormalsUnchanged=True, maxError=max(row['maxError'] for row in rows),
                  boundary='Pre-world raw bind normals only; world cases preserve the existing Blender shading-normal baseline. Skin stage order and native TBN scaled-transform selection are not established.')
    (folder/'verification.json').write_text(json.dumps(result, indent=2), 'utf-8')
    print(json.dumps({k:v for k,v in result.items() if k != 'cases'}))
    assert result['ok'], result

def main():
    if '--' in sys.argv:
        operation, folder = sys.argv[sys.argv.index('--')+1:]
        {'build':build,'verify':verify}[operation](Path(folder))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    folder = parser.parse_args().out.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    from vfxbridge.common import blender
    script = Path(__file__).resolve()
    blender(script, ['build', folder], folder/'build.log')
    blender(script, ['verify', folder], folder/'reopen.log', folder/'normal.blend')
    result = json.loads((folder/'verification.json').read_text('utf-8'))
    print(json.dumps({k:v for k,v in result.items() if k != 'cases'}))

if __name__ == '__main__':
    main()
