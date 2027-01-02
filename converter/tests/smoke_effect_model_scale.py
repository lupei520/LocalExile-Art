"""Render ModelOrigin's distinct origin/scale outputs after Blender reopen.

The geometry is kept in fixed world-space review tiles while the objects retain
their real translation, rotation, nonuniform scale, reflection, or shear.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
TOLERANCE = 2e-4


def cases():
    return [
        dict(name='translated_a', location=(-3., 1., 0.), scale=(2., 2., 2.), expected=(.2,) * 3),
        dict(name='translated_b', location=(-1., 1.5, 0.), scale=(2., 2., 2.), expected=(.2,) * 3),
        # Native X maps to Blender local Y, so this must use 3 rather than 7 or 5.
        dict(name='nonuniform_native_x', location=(1., 1., 0.),
             scale=(7., 3., 5.), expected=(.3,) * 3),
        dict(name='reflected_rotated', location=(3., 1., 0.), scale=(2., -4., .5),
             rotation=(.31, -.47, .82), expected=(.4,) * 3),
        dict(name='rotated_nonuniform', location=(-3., -1., 0.), scale=(2., 1.5, .5),
             rotation=(-.63, .27, 1.1), expected=(.15,) * 3),
        # The world image of local Y is (3,4,0); its length is exactly 5.
        dict(name='sheared_native_x', location=(-1., -1., 0.),
             linear=((2., 3., 0.), (0., 4., 0.), (0., 0., 1.)),
             expected=(math.sqrt(3. ** 2 + 4. ** 2) * .1,) * 3),
        # Native origin=(-1,1,-.2), mapped to positive display values by *.05+.5.
        dict(name='model_origin', location=(1., -1., .2), scale=(3., 6., 2.),
             output='model_origin', expected=(.45, .55, .49)),
    ]


def enum(owner, name, value):
    assert value in {item.identifier for item in owner.bl_rna.properties[name].enum_items}
    setattr(owner, name, value)


def graph(output='scale'):
    nodes = [dict(type='MultiplyConst3', parameters=[dict(value=.05)])] if output == 'model_origin' else [
        dict(type='MultiplyConst', parameters=[dict(value=.1)])]
    multiplier = 'MultiplyConst3' if output == 'model_origin' else 'MultiplyConst'
    links = [dict(src=dict(type='ModelOrigin', variable=output),
                  dst=dict(type=multiplier, variable='a'))]
    source = dict(type=multiplier, variable='output')
    if output == 'model_origin':
        nodes.append(dict(type='AddConst3', parameters=[dict(value=.5)]))
        links.append(dict(src=source, dst=dict(type='AddConst3', variable='a')))
        source = dict(type='AddConst3', variable='output')
    links.append(dict(src=source, dst=dict(type='AlbedoColor', stage='Texturing',
                                         variable='input', swizzle='xyz')))
    return dict(lighting_disabled=True, nodes=nodes, links=links)


def build(folder):
    import bpy
    from mathutils import Euler, Matrix, Vector
    from vfxbridge.effect_graph import UnsupportedGraph
    from vfxbridge.effect_shader import compile_material

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    try:
        scene.render.engine = 'CYCLES'
    except TypeError as exc:
        raise RuntimeError(str(exc)) from exc
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    scene.render.resolution_x = 1000
    scene.render.resolution_y = 500
    scene.render.resolution_percentage = 100
    camera = bpy.data.objects.new('Camera', bpy.data.cameras.new('Camera'))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.location = (0., 0., 10.)
    enum(camera.data, 'type', 'ORTHO')
    camera.data.ortho_scale = 10.
    reports = []
    for case in cases():
        if 'linear' in case:
            transform = Matrix(case['linear']).to_4x4()
        else:
            rotation = Euler(case.get('rotation', (0., 0., 0.))).to_matrix().to_4x4()
            transform = rotation @ Matrix.Diagonal((*case['scale'], 1.))
        transform.translation = Vector(case['location'])
        inverse_linear = transform.to_3x3().inverted()
        # Local vertices compensate the transform purely to keep tiles separate.
        # No object transform is applied/baked: ModelOrigin still sees the matrix.
        vertices = [tuple(inverse_linear @ Vector((x, y, 0.)))
                    for x, y in ((-.7, -.7), (.7, -.7), (.7, .7), (-.7, .7))]
        mesh = bpy.data.meshes.new(case['name'])
        mesh.from_pydata(vertices, [], [(0, 1, 2, 3)])
        mesh.update()
        obj = bpy.data.objects.new(case['name'], mesh)
        scene.collection.objects.link(obj)
        if 'linear' in case:
            # matrix_parent_inverse retains shear without TRS decomposition.
            parent = bpy.data.objects.new(case['name'] + ' matrix parent', None)
            scene.collection.objects.link(parent)
            obj.parent = parent
            obj.matrix_parent_inverse = transform
            obj.matrix_basis = Matrix.Identity(4)
        else:
            obj.matrix_world = transform
        bpy.context.view_layer.update()
        assert max(abs(obj.matrix_world[row][column] - transform[row][column])
                   for row in range(4) for column in range(4)) < 1e-5, case['name']
        material = bpy.data.materials.new(case['name'])
        report = compile_material(material, dict(graphinstances=[dict(parent='g')]),
                                  {'g': graph(case.get('output', 'scale'))}, {}, mode='Opaque')
        compiled = next(node.node_tree for node in material.node_tree.nodes if node.type == 'GROUP')
        transform_links = [link for link in compiled.links
                           if link.from_node.type == 'VECT_TRANSFORM' or
                           (link.from_node.type == 'OBJECT_INFO' and link.from_socket.name == 'Location')]
        assert transform_links, case['name']
        report.update(case=case, dynamicTransformLinks=len(transform_links),
                      matrixWorld=[list(row) for row in obj.matrix_world])
        reports.append(report)
        obj.data.materials.append(material)
    invalid = bpy.data.materials.new('Unknown ModelOrigin output must fail')
    try:
        compile_material(invalid, dict(graphinstances=[dict(parent='g')]),
                         {'g': graph('not_a_native_output')}, {}, mode='Opaque')
    except UnsupportedGraph as exc:
        if 'Unknown ModelOrigin output' not in str(exc):
            raise
        unknown = dict(rejected=True, error=str(exc))
    else:
        unknown = dict(rejected=False, error='Unknown output was silently accepted')
    bpy.data.materials.remove(invalid)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'model-scale.blend'), compress=True)
    (folder / 'graphs.json').write_text(json.dumps(dict(cases=reports, unknownOutput=unknown),
                                                 indent=2), 'utf-8')


def verify(folder):
    import bpy
    from bpy_extras.object_utils import world_to_camera_view

    scene = bpy.context.scene
    enum(scene.render.image_settings, 'file_format', 'OPEN_EXR')
    enum(scene.render.image_settings, 'color_depth', '32')
    scene.render.filepath = str(folder / 'model-scale.exr')
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(scene.render.filepath, check_existing=False)
    pixels = list(image.pixels)
    width, height = image.size
    rows = []
    for case in cases():
        obj = bpy.data.objects[case['name']]
        uv = world_to_camera_view(scene, scene.camera, obj.matrix_world.translation)
        x, y = int(uv.x * width), int(uv.y * height)
        actual = pixels[(y * width + x) * 4:(y * width + x) * 4 + 3]
        error = max(abs(a - b) for a, b in zip(actual, case['expected']))
        rows.append(dict(name=case['name'], expected=case['expected'], actual=actual,
                         maxError=error, ok=error < TOLERANCE))
    enum(scene.render.image_settings, 'file_format', 'PNG')
    enum(scene.render.image_settings, 'color_depth', '8')
    bpy.data.images['Render Result'].save_render(str(folder / 'model-scale.png'), scene=scene)
    unknown = json.loads((folder / 'graphs.json').read_text('utf-8'))['unknownOutput']
    result = dict(ok=all(row['ok'] for row in rows) and unknown['rejected'], reopened=True,
                  blender=bpy.app.version_string, tolerance=TOLERANCE, cases=rows,
                  unknownOutput=unknown,
                  oracle='Independent known object transforms; native X is Blender local Y')
    (folder / 'verification.json').write_text(json.dumps(result, indent=2), 'utf-8')
    if not result['ok']:
        raise AssertionError(result)


if __name__ == '__main__':
    if '--' in sys.argv:
        operation, path = sys.argv[sys.argv.index('--') + 1:]
        {'build': build, 'verify': verify}[operation](Path(path))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument('--out', type=Path, required=True)
        folder = parser.parse_args().out.resolve()
        folder.mkdir(parents=True, exist_ok=False)
        from vfxbridge.common import blender

        script = Path(__file__).resolve()
        blender(script, ['build', folder], folder / 'build.log')
        blender(script, ['verify', folder], folder / 'reopen.log', folder / 'model-scale.blend')
        print((folder / 'verification.json').read_text('utf-8'))
