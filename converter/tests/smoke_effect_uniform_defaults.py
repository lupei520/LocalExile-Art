"""Reopen/render explicitly serialized empty uniforms as zero."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_effect_uniform_defaults import document

TEXTURE = 'synthetic/zero-uniform-ramp.exr'
CASES = [
    ('muddle_empty_intensity', 'Muddle', [dict(value=[2., 2.]), dict(value=4.), {}], (.2, .3, 1.)),
    ('muddle_empty_motion', 'Muddle', [{}, dict(value=4.), dict(value=.2)],
     (.2 + math.sin(.8) * .05, .3 + math.cos(1.2) * .05, 1.)),
    ('muddle3_empty_dynamics', 'Muddle3', [{}, {}, dict(value=.2), {}], (.2, .3, .4)),
    ('lookup_empty_multiplier', 'LookUpTexture', [dict(path=TEXTURE), {}, {}, dict(value=1.)], (0., 0., 0.)),
    ('lookup_empty_scale', 'LookUpTexture', [dict(path=TEXTURE), {}, dict(value=1.), {}], (.025, 0., .4)),
    ('remap_hue_empty_uniforms', 'RemapHue', [{}, {}, {}], (1.815, 1.815, 1.815)),
]


def enum(owner, name, value):
    assert value in {v.identifier for v in owner.bl_rna.properties[name].enum_items}
    setattr(owner, name, value)


def build(folder):
    import bpy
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
    scene.render.resolution_y = 600
    camera = bpy.data.objects.new('Camera', bpy.data.cameras.new('Camera'))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.location = (0., 0., 10.)
    enum(camera.data, 'type', 'ORTHO')
    camera.data.ortho_scale = 6.5
    size = 256
    ramp = bpy.data.images.new('Source uniform ramp', width=size, height=4,
                               alpha=True, float_buffer=True, is_data=True)
    ramp.alpha_mode = 'CHANNEL_PACKED'
    ramp.pixels.foreach_set([c for y in range(4) for x in range(size)
                             for c in ((x + .5) / size, 0., .4, .25)])
    ramp.update()
    ramp.filepath_raw = str(folder / 'ramp.exr')
    enum(ramp, 'file_format', 'OPEN_EXR')
    ramp.save()
    reports = []
    for i, (name, kind, params, _) in enumerate(CASES):
        bpy.ops.mesh.primitive_plane_add(size=1.6, location=((i % 3 - 1) * 2., (.5 - i // 3) * 2., 0.))
        obj = bpy.context.object
        obj.name = name
        obj.color = (2., 3., 4., .6) if kind == 'RemapHue' else (.2, .3, .4, .6)
        mat = bpy.data.materials.new(name)
        reports.append(compile_material(mat, dict(graphinstances=[dict(parent='g')]),
            {'g': document(kind, params)}, {TEXTURE: Path(ramp.filepath_raw)}, particle=True, mode='Opaque'))
        obj.data.materials.append(mat)
    scene.frame_set(60)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'uniforms.blend'), compress=True)
    (folder / 'graphs.json').write_text(json.dumps(reports, indent=2), 'utf-8')


def verify(folder):
    import bpy
    from bpy_extras.object_utils import world_to_camera_view

    scene = bpy.context.scene
    scene.frame_set(60)
    enum(scene.render.image_settings, 'file_format', 'OPEN_EXR')
    enum(scene.render.image_settings, 'color_depth', '32')
    scene.render.filepath = str(folder / 'uniforms.exr')
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(scene.render.filepath, check_existing=False)
    width, height = image.size
    pixels = list(image.pixels)
    cases = []
    for name, _, _, expected in CASES:
        uv = world_to_camera_view(scene, scene.camera, bpy.data.objects[name].location)
        x, y = int(uv.x * width), int(uv.y * height)
        actual = pixels[(y * width + x) * 4:(y * width + x) * 4 + 3]
        error = max(abs(a - b) for a, b in zip(actual, expected))
        cases.append(dict(name=name, actual=actual, expected=expected, maxError=error, ok=error < 2e-4))
    enum(scene.render.image_settings, 'file_format', 'PNG')
    enum(scene.render.image_settings, 'color_depth', '8')
    bpy.data.images['Render Result'].save_render(str(folder / 'uniforms.png'), scene=scene)
    result = dict(ok=all(c['ok'] for c in cases), reopened=True, cases=cases,
                  boundary='Explicit serialized zero uniforms; scene lighting and PET runtime are outside this regression')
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
        blender(script, ['verify', folder], folder / 'reopen.log', folder / 'uniforms.blend')
        print((folder / 'verification.json').read_text('utf-8'))
