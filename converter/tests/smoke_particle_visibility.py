"""Reopen/render PET birth/death visibility with world-space displacement.

Exercises the real bake path using one short-lived synthetic particle. Render
all three lifetime phases before reporting failures so evidence is retained.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
FRAMES = ((0, 'unborn', False), (2, 'alive', True), (4, 'dead', False))
DISCRETE_PATHS = ('hide_render', 'hide_viewport', 'pass_index')
RADIANCE = (.7, .2, .1)
TOLERANCE = 2e-4


def enum(owner, name, value):
    assert value in {item.identifier for item in owner.bl_rna.properties[name].enum_items}
    setattr(owner, name, value)


def curves(action):
    return [curve for layer in action.layers for strip in layer.strips
            for bag in strip.channelbags for curve in bag.fcurves]


def discrete_keys(particle):
    action_curves = curves(particle.animation_data.action)
    rows = {path: [dict(frame=key.co.x, value=key.co.y, interpolation=key.interpolation)
                   for curve in action_curves if curve.data_path == path
                   for key in curve.keyframe_points] for path in DISCRETE_PATHS}
    checks = {path: bool(keys) and all(key['interpolation'] == 'CONSTANT' for key in keys)
              for path, keys in rows.items()}
    return rows, checks


def build(folder):
    import bpy
    from vfxbridge.effect_particle_bake import bake
    from vfxbridge.particle_sources import parse_pet

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = 'Fixed camera visibility'
    scene.render.fps = 4
    scene.frame_start = 0
    scene.frame_end = 6
    try:
        scene.render.engine = 'CYCLES'
    except TypeError as exc:
        raise RuntimeError(str(exc)) from exc
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    scene.render.resolution_x = 256
    scene.render.resolution_y = 256
    scene.render.resolution_percentage = 100
    camera = bpy.data.objects.new('Camera', bpy.data.cameras.new('Camera'))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.location = (0., 0., 5.)
    enum(camera.data, 'type', 'ORTHO')
    camera.data.ortho_scale = 2.
    identity = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    animation = dict(bones=[dict(name='root', parent=-1, matrix=identity)],
                     clips=[dict(name='short', frames=6, fps=4, playback='n', tracks=[])])
    emitter, = parse_pet('1\n{\nPointEmitter\n"Art/visibility.mat"\n'
        'emitter_duration 0\nparticle_duration 0.5\nparticles_per_second 1 1 1 1 1 1 1\n'
        'scale 1 1 1 1 1 1 1\nopacity 1 1 1 1 1 1 1\ncolour ffffffff ffffffff\n'
        'blend_mode Opaque\n}\n')
    emitter.update(event=dict(path='Metadata/visibility.pet', time=.5, bones=['root']), event_index=0)
    graph = dict(lighting_disabled=True, nodes=[
        dict(type='ConstantPixel3', index=0, parameters=[dict(value=[0., 0., -.01])]),
        dict(type='ConstantPixel3', index=1, parameters=[dict(value=RADIANCE)])], links=[
        # Bind coordinates retain a square even when the object scale is zero.
        dict(src=dict(type='InputVertexPosition', stage='LocalTransform', variable='output', swizzle='xyz'),
             dst=dict(type='Add3', variable='a')),
        dict(src=dict(type='ConstantPixel3', index=0), dst=dict(type='Add3', variable='b')),
        dict(src=dict(type='Add3', variable='output'),
             dst=dict(type='VertexPosition', stage='WorldTransform', variable='input', swizzle='xyz')),
        dict(src=dict(type='ConstantPixel3', index=1),
             dst=dict(type='AlbedoColor', stage='Texturing', variable='input', swizzle='xyz'))])
    payload = dict(clip='short', emitters=[emitter], meshes={}, errors=[], materials={
        'Art/visibility.mat': dict(document=dict(graphinstances=[dict(parent='g')]),
                                  graphs={'g': graph}, textures={})})
    report = bake(scene, payload, animation, folder, 0, 6)
    assert report['objects'] == 1 and not report['errors'], report
    assert report['counts']['0'] == 0 and report['counts']['2'] == 1 and report['counts']['4'] == 0, report
    scene.frame_set(2)
    bpy.context.view_layer.update()
    # Also exercise made_camera=True. It creates an initial camera and then
    # refits/rekeys billboards, which used to linearize discrete paths again.
    automatic = bpy.data.scenes.new('Automatic camera visibility')
    automatic.render.fps = 4
    automatic.frame_start = 0
    automatic.frame_end = 6
    assert automatic.camera is None
    automatic_report = bake(automatic, payload, animation, folder, 0, 6)
    assert automatic.camera is not None
    assert automatic_report['objects'] == 1 and not automatic_report['errors'], automatic_report
    automatic['visibility_test_camera_refit'] = True
    automatic.frame_set(2)
    scene.frame_set(2)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'particle-visibility.blend'), compress=True)
    (folder / 'bake.json').write_text(json.dumps(dict(fixedCamera=report,
        automaticCamera=automatic_report), indent=2), 'utf-8')


def verify(folder):
    import bpy

    scene = bpy.data.scenes['Fixed camera visibility']
    particle, = [obj for obj in scene.objects if obj.get('poe_generated_effect')]
    paths = ('hide_render', 'hide_viewport')
    key_rows, key_checks = discrete_keys(particle)
    automatic = bpy.data.scenes['Automatic camera visibility']
    auto_particle, = [obj for obj in automatic.objects if obj.get('poe_generated_effect')]
    auto_keys, auto_checks = discrete_keys(auto_particle)
    auto_states = []
    # Evaluation belongs to the current window scene. Changing the clock on an
    # inactive scene alone leaves its object properties unevaluated in Blender.
    bpy.context.window.scene = automatic
    for frame, alive in ((0., False), (1.5, False), (2., True), (3.9, True), (4., False)):
        whole = int(frame)
        automatic.frame_set(whole, subframe=frame - whole)
        bpy.context.view_layer.update()
        flags = {path: bool(getattr(auto_particle, path)) for path in paths}
        auto_states.append(dict(frame=frame, alive=alive, actualFlags=flags,
                                ok=all(hidden == (not alive) for hidden in flags.values())))
    automatic_ok = bool(automatic.camera and automatic.get('visibility_test_camera_refit')) and (
        all(auto_checks.values()) and all(row['ok'] for row in auto_states))
    bpy.context.window.scene = scene
    rows = []
    for frame, phase, alive in FRAMES:
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        actual_flags = {path: bool(getattr(particle, path)) for path in paths}
        flag_checks = {path: hidden == (not alive) for path, hidden in actual_flags.items()}
        enum(scene.render.image_settings, 'file_format', 'OPEN_EXR')
        enum(scene.render.image_settings, 'color_depth', '32')
        scene.render.filepath = str(folder / (phase + '.exr'))
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(scene.render.filepath, check_existing=False)
        pixels = list(image.pixels)
        width, height = image.size
        offset = ((height // 2) * width + width // 2) * 4
        center = pixels[offset:offset + 3]
        maximum = max(pixels[index + lane] for index in range(0, len(pixels), 4) for lane in range(3))
        bright_pixels = sum(max(pixels[index:index + 3]) > .01 for index in range(0, len(pixels), 4))
        expected = RADIANCE if alive else (0., 0., 0.)
        error = max(abs(a - b) for a, b in zip(center, expected))
        image_ok = error < TOLERANCE and (maximum < TOLERANCE if not alive else bright_pixels > 100)
        enum(scene.render.image_settings, 'file_format', 'PNG')
        enum(scene.render.image_settings, 'color_depth', '8')
        bpy.data.images['Render Result'].save_render(str(folder / (phase + '.png')), scene=scene)
        rows.append(dict(frame=frame, phase=phase, alive=alive, scale=list(particle.scale),
                         actualFlags=actual_flags, flagChecks=flag_checks, expectedCenter=expected,
                         actualCenter=center, maxError=error, maxImageValue=maximum,
                         brightPixels=bright_pixels, imageOk=image_ok,
                         ok=all(flag_checks.values()) and image_ok))
    result = dict(ok=all(row['ok'] for row in rows) and all(key_checks.values()) and automatic_ok,
                  reopened=True,
                  blender=bpy.app.version_string, tolerance=TOLERANCE,
                  visibilityKeys=key_rows, keyChecks=key_checks, cases=rows,
                  automaticCamera=dict(ok=automatic_ok, refitBranch=True,
                      camera=automatic.camera.name if automatic.camera else None,
                      keys=auto_keys, keyChecks=auto_checks, states=auto_states),
                  oracle='One source PET born at .5s, alive for .5s, sampled at 4fps; world-space bind displacement')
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
        blender(script, ['verify', folder], folder / 'reopen.log', folder / 'particle-visibility.blend')
        print((folder / 'verification.json').read_text('utf-8'))
