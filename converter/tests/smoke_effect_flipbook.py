"""Reopen/render source MuddleTexFlipbook with explicit integer frame counts."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_effect_flipbook import graph

TEXTURE = 'synthetic/flow.exr'
CASES = [
    dict(name='four_frames', frames=4, uv=(.2, .3), frequency=1., scroll=(0., 0.), intensity=.2, expected=(.215, .29, 1.)),
    dict(name='next_frame_same_phase', frames=4, uv=(.45, .3), frequency=1., scroll=(0., 0.), intensity=.2, expected=(.465, .29, 1.)),
    dict(name='two_frames_scrolling', frames=2, uv=(.2, .3), frequency=.5, scroll=(.1, 0.), intensity=.4, expected=(.16, .23, 1.)),
]


def enum(owner, name, value):
    assert value in {v.identifier for v in owner.bl_rna.properties[name].enum_items}
    setattr(owner, name, value)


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
    scene.render.fps = 60
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    scene.render.resolution_x = 900
    scene.render.resolution_y = 300
    camera = bpy.data.objects.new('Camera', bpy.data.cameras.new('Camera'))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.location = (0., 0., 10.)
    enum(camera.data, 'type', 'ORTHO')
    camera.data.ortho_scale = 6.
    size = 128
    ramp = bpy.data.images.new('Source flow ramp', width=size, height=size,
                               alpha=True, float_buffer=True, is_data=True)
    ramp.alpha_mode = 'CHANNEL_PACKED'
    ramp.pixels.foreach_set([c for y in range(size) for x in range(size)
                             for c in ((x + .5) / size, (y + .5) / size, .4, .25)])
    ramp.update()
    ramp.filepath_raw = str(folder / 'ramp.exr')
    enum(ramp, 'file_format', 'OPEN_EXR')
    ramp.save()
    textures = {TEXTURE: Path(ramp.filepath_raw)}
    reports = []
    for i, case in enumerate(CASES):
        bpy.ops.mesh.primitive_plane_add(size=1.6, location=((i - 1) * 2., 0., 0.))
        obj = bpy.context.object
        obj.name = case['name']
        obj.color = (*case['uv'], .4, .6)
        mat = bpy.data.materials.new(case['name'])
        document = graph(case['frames'], frequency=case['frequency'], scroll=case['scroll'], intensity=case['intensity'])
        document['nodes'][0]['parameters'][0]['path'] = TEXTURE
        reports.append(compile_material(mat, dict(graphinstances=[dict(parent='g')]),
            {'g': document}, textures, particle=True, mode='Opaque'))
        obj.data.materials.append(mat)
    previous = tuple(mat.node_tree.nodes)
    groups = len(bpy.data.node_groups)
    try:
        compile_material(mat, dict(graphinstances=[dict(parent='g')]), {'g': graph(None)},
                         textures, particle=True, mode='Opaque')
    except UnsupportedGraph as exc:
        assert 'explicit positive integer frame count' in str(exc), exc
        rejected = str(exc)
    else:
        raise AssertionError('Unknown integer binding was silently replaced with a default')
    assert tuple(mat.node_tree.nodes) == previous and len(bpy.data.node_groups) == groups
    scene.frame_set(60)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'flipbook.blend'), compress=True)
    (folder / 'graphs.json').write_text(json.dumps(dict(reports=reports, unboundIntegerRejected=rejected), indent=2), 'utf-8')


def verify(folder):
    import bpy
    from bpy_extras.object_utils import world_to_camera_view

    scene = bpy.context.scene
    scene.frame_set(60)
    enum(scene.render.image_settings, 'file_format', 'OPEN_EXR')
    enum(scene.render.image_settings, 'color_depth', '32')
    scene.render.filepath = str(folder / 'flipbook.exr')
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(scene.render.filepath, check_existing=False)
    width, height = image.size
    pixels = list(image.pixels)
    cases = []
    for case in CASES:
        uv = world_to_camera_view(scene, scene.camera, bpy.data.objects[case['name']].location)
        x, y = int(uv.x * width), int(uv.y * height)
        actual = pixels[(y * width + x) * 4:(y * width + x) * 4 + 3]
        error = max(abs(a - b) for a, b in zip(actual, case['expected']))
        cases.append(dict(name=case['name'], actual=actual, expected=case['expected'], maxError=error, ok=error < 2e-4))
    enum(scene.render.image_settings, 'file_format', 'PNG')
    enum(scene.render.image_settings, 'color_depth', '8')
    bpy.data.images['Render Result'].save_render(str(folder / 'flipbook.png'), scene=scene)
    result = dict(ok=all(c['ok'] for c in cases), reopened=True, cases=cases,
                  unboundIntegerRejected=json.loads((folder / 'graphs.json').read_text('utf-8'))['unboundIntegerRejected'],
                  boundary='Explicit valid integer uniforms; native empty integer default binding remains unestablished')
    (folder / 'verification.json').write_text(json.dumps(result, indent=2), 'utf-8')
    if not result['ok']:
        raise AssertionError(result)


if __name__ == '__main__':
    if '--' in sys.argv:
        operation, folder = sys.argv[sys.argv.index('--') + 1:]
        {'build': build, 'verify': verify}[operation](Path(folder))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument('--out', type=Path, required=True)
        folder = parser.parse_args().out.resolve()
        folder.mkdir(parents=True, exist_ok=False)
        from vfxbridge.common import blender
        script = Path(__file__).resolve()
        blender(script, ['build', folder], folder / 'build.log')
        blender(script, ['verify', folder], folder / 'reopen.log', folder / 'flipbook.blend')
        print((folder / 'verification.json').read_text('utf-8'))
