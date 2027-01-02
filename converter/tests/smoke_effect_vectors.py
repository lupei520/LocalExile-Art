"""Render native vector-node sockets after an independent Blender reopen.

Run from the repository root with --out pointing to a new result directory.
Inputs come from Object Info Color so the tested arithmetic stays in the
rendered shader rather than being evaluated as Python constants at compile time.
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
    # Independent source-formula oracle; never use Program/NumericBackend here.
    small = (1e-8, 5e-9, 2.5e-9)
    denominator = math.sqrt(sum(x * x for x in small)) + 1e-7
    return [
        dict(name='length_xyz', kind='Length3', color=(.3, .4, .12, 1.),
             multiplier=(10., 10., 100.), output_scale=.05,
             expected=(math.sqrt(3. ** 2 + 4. ** 2 + 12. ** 2) * .05,) * 3),
        dict(name='length_xy', kind='Length3', color=(.3, .4, .9, 1.),
             multiplier=(10., 10., 10.), swizzle='xy', output_scale=.1,
             expected=(math.sqrt(3. ** 2 + 4. ** 2 + 0. ** 2) * .1,) * 3),
        dict(name='normalize_near_zero', kind='Normalize3',
             color=(.5, .25, .125, 1.), multiplier=(2e-8,) * 3,
             expected=tuple(x / denominator for x in small)),
        dict(name='normalize_zero', kind='Normalize3',
             color=(0., 0., 0., 1.), multiplier=(2e-8,) * 3,
             expected=(0., 0., 0.)),
        dict(name='luminance_non_gray', kind='Luminance',
             color=(.2, .5, .8, 1.),
             expected=(.299 * .2 + .587 * .5 + .114 * .8,) * 3),
    ]


def enum(owner, name, value):
    assert value in {item.identifier for item in owner.bl_rna.properties[name].enum_items}
    setattr(owner, name, value)


def graph(case):
    nodes = []
    links = []
    source = dict(type='InputVertexColor', stage='VertexInit', swizzle='xyz')
    if 'multiplier' in case:
        nodes.append(dict(type='ConstantPixel3', parameters=[dict(value=case['multiplier'])]))
        links.extend([
            dict(src=source, dst=dict(type='Multiply3', variable='a')),
            dict(src=dict(type='ConstantPixel3'), dst=dict(type='Multiply3', variable='b')),
        ])
        source = dict(type='Multiply3', variable='output')
    target = dict(type=case['kind'], variable='vec' if case['kind'] == 'Length3' else 'input')
    if case.get('swizzle'):
        # Native graphs can write just vec.xy; the unwritten Z lane is zero.
        source['swizzle'] = case['swizzle']
        target['swizzle'] = case['swizzle']
    links.append(dict(src=source, dst=target))
    source = dict(type=case['kind'],
                  variable={'Length3': 'len', 'Luminance': 'lum'}.get(case['kind'], 'output'))
    if 'output_scale' in case:
        nodes.append(dict(type='MultiplyConst', parameters=[dict(value=case['output_scale'])]))
        links.append(dict(src=source, dst=dict(type='MultiplyConst', variable='a')))
        source = dict(type='MultiplyConst', variable='output')
    links.append(dict(src=source, dst=dict(type='AlbedoColor', stage='Texturing',
                                         variable='input', swizzle='xyz')))
    return dict(lighting_disabled=True, nodes=nodes, links=links)


def build(folder):
    import bpy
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
    scene.render.resolution_y = 200
    scene.render.resolution_percentage = 100
    camera = bpy.data.objects.new('Camera', bpy.data.cameras.new('Camera'))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.location = (0., 0., 10.)
    enum(camera.data, 'type', 'ORTHO')
    camera.data.ortho_scale = 10.
    reports = []
    for index, case in enumerate(cases()):
        bpy.ops.mesh.primitive_plane_add(size=1.6, location=((index - 2) * 2., 0., 0.))
        obj = bpy.context.object
        obj.name = case['name']
        obj.color = case['color']
        material = bpy.data.materials.new(case['name'])
        report = compile_material(material, dict(graphinstances=[dict(parent='g')]),
                                  {'g': graph(case)}, {}, particle=True, mode='Opaque')
        compiled = next(node.node_tree for node in material.node_tree.nodes if node.type == 'GROUP')
        color_links = [link for link in compiled.links
                       if link.from_node.type == 'OBJECT_INFO'
                       and link.from_socket.name == 'Color']
        math_links = [link for link in compiled.links if link.to_node.type == 'MATH']
        assert color_links and math_links, case['name']
        report.update(case=case, dynamicObjectColor=True, linkedMathInputs=len(math_links))
        reports.append(report)
        obj.data.materials.append(material)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'vectors.blend'), compress=True)
    (folder / 'graphs.json').write_text(json.dumps(reports, indent=2), 'utf-8')


def verify(folder):
    import bpy
    from bpy_extras.object_utils import world_to_camera_view

    scene = bpy.context.scene
    enum(scene.render.image_settings, 'file_format', 'OPEN_EXR')
    enum(scene.render.image_settings, 'color_depth', '32')
    scene.render.filepath = str(folder / 'vectors.exr')
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(scene.render.filepath, check_existing=False)
    pixels = list(image.pixels)
    width, height = image.size
    rows = []
    for case in cases():
        obj = bpy.data.objects[case['name']]
        uv = world_to_camera_view(scene, scene.camera, obj.location)
        x, y = int(uv.x * width), int(uv.y * height)
        actual = pixels[(y * width + x) * 4:(y * width + x) * 4 + 3]
        error = max(abs(a - b) for a, b in zip(actual, case['expected']))
        rows.append(dict(name=case['name'], kind=case['kind'], expected=case['expected'],
                         actual=actual, maxError=error, ok=error < TOLERANCE))
    enum(scene.render.image_settings, 'file_format', 'PNG')
    enum(scene.render.image_settings, 'color_depth', '8')
    bpy.data.images['Render Result'].save_render(str(folder / 'vectors.png'), scene=scene)
    result = dict(ok=all(row['ok'] for row in rows), reopened=True,
                  blender=bpy.app.version_string, tolerance=TOLERANCE, cases=rows,
                  oracle='Independent native source formulas; 32-bit EXR shader output')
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
        blender(script, ['verify', folder], folder / 'reopen.log', folder / 'vectors.blend')
        print((folder / 'verification.json').read_text('utf-8'))
