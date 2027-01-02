"""Reopen/render native texture outputs using a synthetic floating RGBA ramp.

Object Color supplies UV and lookup alpha. No game resources are needed.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
TOLERANCE = 2e-4
TEXTURE = 'synthetic/rgba-gradient.exr'
CASES = [
    dict(name='muddle_uniform_order', expected=(.19, .31, .4)),
    dict(name='lookup_rgb_is_rgba', expected=(.25,) * 3),
    dict(name='lookup_explicit_rgb_preserves_alpha', expected=(.6,) * 3),
]


def enum(owner, name, value):
    assert value in {item.identifier for item in owner.bl_rna.properties[name].enum_items}
    setattr(owner, name, value)


def graph(name, lookup_output='rgb'):
    color = dict(type='InputVertexColor', stage='VertexInit', variable='output')
    if name == 'muddle_uniform_order':
        nodes = [dict(type='MuddleTex', parameters=[
            dict(path=TEXTURE, srgb=False), {}, dict(value=2.),
            dict(value=[0., 0.]), dict(value=.1)]),
            dict(type='SampleTexture', parameters=[dict(path=TEXTURE, srgb=False), {}])]
        links = [
            dict(src=color | dict(swizzle='xy'), dst=dict(type='MuddleTex', variable='in_uv')),
            dict(src=dict(type='MuddleTex', variable='out_uv'),
                 dst=dict(type='SampleTexture', variable='uv')),
            dict(src=dict(type='SampleTexture', variable='rgba'),
                 dst=dict(type='AlbedoColor', stage='Texturing', variable='input', swizzle='xyz')),
        ]
    else:
        nodes = [dict(type='LookUpTexture', parameters=[
            dict(path=TEXTURE, srgb=False), {}, dict(value=1.), dict(value=1.)])]
        output = dict(type='LookUpTexture', variable=lookup_output)
        if name == 'lookup_explicit_rgb_preserves_alpha':
            output['swizzle'] = 'rgb'
        links = [
            # Establish a dynamic .6 alpha before the lookup stage.
            dict(src=color, dst=dict(type='AlbedoColor', stage='Texturing_Init', variable='input')),
            dict(src=color, dst=dict(type='LookUpTexture', variable='source_albedo')),
            dict(src=output, dst=dict(type='AlbedoColor', stage='Texturing', variable='input')),
            # Display the resulting fourth channel without alpha compositing.
            dict(src=dict(type='InputAlbedoColor', stage='PreLighting',
                          variable='output', swizzle='w'),
                 dst=dict(type='AlbedoColor', stage='PreLighting', variable='input', swizzle='xyz')),
        ]
    return dict(lighting_disabled=True, nodes=nodes, links=links)


def build(folder):
    import bpy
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
    scene.render.resolution_x = 900
    scene.render.resolution_y = 300
    scene.render.resolution_percentage = 100
    camera = bpy.data.objects.new('Camera', bpy.data.cameras.new('Camera'))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.location = (0., 0., 10.)
    enum(camera.data, 'type', 'ORTHO')
    camera.data.ortho_scale = 6.
    # Linear bilinear samples return the queried UV away from the repeat seam.
    size = 64
    ramp = bpy.data.images.new('Synthetic RGBA UV ramp', width=size, height=size,
                               alpha=True, float_buffer=True, is_data=True)
    ramp.alpha_mode = 'CHANNEL_PACKED'
    ramp.pixels.foreach_set([component for y in range(size) for x in range(size)
                             for component in ((x + .5) / size, (y + .5) / size, .4, .25)])
    ramp.update()
    ramp.filepath_raw = str(folder / 'rgba-gradient.exr')
    enum(ramp, 'file_format', 'OPEN_EXR')
    ramp.save()
    textures = {TEXTURE: Path(ramp.filepath_raw)}
    reports = []
    for index, case in enumerate(CASES):
        bpy.ops.mesh.primitive_plane_add(size=1.6, location=((index - 1) * 2., 0., 0.))
        obj = bpy.context.object
        obj.name = case['name']
        obj.color = (.2, .3, .4, .6)
        material = bpy.data.materials.new(case['name'])
        report = compile_material(material, dict(graphinstances=[dict(parent='g')]),
                                  {'g': graph(case['name'])}, textures, particle=True, mode='Opaque')
        compiled = next(node.node_tree for node in material.node_tree.nodes if node.type == 'GROUP')
        info_links = [link for link in compiled.links if link.from_node.type == 'OBJECT_INFO'
                      and link.from_socket.name in ('Color', 'Alpha')]
        samples = [node for node in compiled.nodes if node.type == 'TEX_IMAGE']
        assert info_links and samples and all(node.image.packed_file for node in samples), case['name']
        report.update(case=case, dynamicObjectColor=True, packedTextures=True)
        reports.append(report)
        obj.data.materials.append(material)
    invalid = bpy.data.materials.new('Unassigned LookUpTexture.a must fail')
    try:
        compile_material(invalid, dict(graphinstances=[dict(parent='g')]),
                         {'g': graph('lookup_unassigned', lookup_output='a')},
                         textures, particle=True, mode='Opaque')
    except UnsupportedGraph as exc:
        if 'LookUpTexture' not in str(exc):
            raise
        unassigned = dict(rejected=True, error=str(exc))
    else:
        unassigned = dict(rejected=False, error='Unassigned LookUpTexture.a was silently accepted')
    bpy.data.materials.remove(invalid)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'texture-outputs.blend'), compress=True)
    (folder / 'graphs.json').write_text(json.dumps(dict(cases=reports,
        unassignedOutput=unassigned), indent=2), 'utf-8')


def verify(folder):
    import bpy
    from bpy_extras.object_utils import world_to_camera_view

    scene = bpy.context.scene
    enum(scene.render.image_settings, 'file_format', 'OPEN_EXR')
    enum(scene.render.image_settings, 'color_depth', '32')
    scene.render.filepath = str(folder / 'texture-outputs.exr')
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(scene.render.filepath, check_existing=False)
    pixels = list(image.pixels)
    width, height = image.size
    rows = []
    for case in CASES:
        obj = bpy.data.objects[case['name']]
        uv = world_to_camera_view(scene, scene.camera, obj.location)
        x, y = int(uv.x * width), int(uv.y * height)
        actual = pixels[(y * width + x) * 4:(y * width + x) * 4 + 3]
        error = max(abs(a - b) for a, b in zip(actual, case['expected']))
        rows.append(dict(name=case['name'], expected=case['expected'], actual=actual,
                         maxError=error, ok=error < TOLERANCE))
    enum(scene.render.image_settings, 'file_format', 'PNG')
    enum(scene.render.image_settings, 'color_depth', '8')
    bpy.data.images['Render Result'].save_render(str(folder / 'texture-outputs.png'), scene=scene)
    unassigned = json.loads((folder / 'graphs.json').read_text('utf-8'))['unassignedOutput']
    result = dict(ok=all(row['ok'] for row in rows) and unassigned['rejected'], reopened=True,
                  blender=bpy.app.version_string, tolerance=TOLERANCE, cases=rows,
                  unassignedOutput=unassigned,
                  oracle='Synthetic RGBA ramp (u,v,.4,.25); muddle uv+(uv*2-.5)*.1')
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
        blender(script, ['verify', folder], folder / 'reopen.log', folder / 'texture-outputs.blend')
        print((folder / 'verification.json').read_text('utf-8'))
