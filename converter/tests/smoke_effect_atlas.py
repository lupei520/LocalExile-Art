"""Render an authored 3x2 PET atlas after a separate, autoexec-disabled reopen."""
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vfxbridge.common import LOCAL, blender, digest, dump, load

COLORS = ((255, 0, 0), (0, 255, 0), (0, 0, 255),
          (255, 255, 0), (255, 0, 255), (0, 255, 255))


def make(folder):
    import bpy
    from vfxbridge.effect_particle_bake import bake
    from vfxbridge.particle_sources import parse_pet

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = 6
    scene.frame_start, scene.frame_end = 0, 5
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    scene.render.resolution_x = scene.render.resolution_y = 96
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    scene.render.film_transparent = True
    scene.view_settings.view_transform = 'Standard'
    camera = bpy.data.objects.new('Atlas check camera', bpy.data.cameras.new('Atlas check camera'))
    scene.collection.objects.link(camera)
    camera.location = (0., 0., 3.)
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = 1.5
    scene.camera = camera

    emitter, = parse_pet('\n'.join((
        '1', '{', 'PointEmitter', '"Art/test.mat"',
        'particle_duration 1', 'emitter_duration 1', 'particles_per_second 1',
        'scale 1', 'stretch 1', 'opacity 1', 'face_type "FaceCamera"',
        'number_of_frames 3', 'number_of_frames_y 2', 'anim_speed 1', '}',
    )))
    emitter.update(event=dict(time=0., bones=['root'], path='Fixture.pet'), event_index=0)
    identity = [float(i % 5 == 0) for i in range(16)]
    animation = dict(bones=[dict(name='root', parent=-1, matrix=identity)],
                     clips=[dict(name='play', fps=6, frames=6, tracks=[])])
    graph = dict(nodes=[dict(type='SampleTexture', index=0,
                            parameters=[dict(path='atlas.png', srgb=False)])], links=[
        dict(src=dict(type='InputUV', stage='Texturing', variable='output'),
             dst=dict(type='SampleTexture', variable='uv')),
        dict(src=dict(type='SampleTexture', variable='rgba'),
             dst=dict(type='AlbedoColor', stage='Texturing', variable='input')),
    ])
    material = dict(document=dict(defaultgraph=dict(lighting_disabled=True,
                                                    overriden_blend_mode='Opaque'),
                                  graphinstances=[dict(parent='g')]),
                    graphs={'g': graph}, textures={'atlas.png': 'atlas.png'})
    payload = dict(clip='play', emitters=[emitter], meshes={}, materials={'Art/test.mat': material})
    report = bake(scene, payload, animation, folder, 0, 5)
    assert report['objects'] == 1 and not report['errors'], report
    dump(folder/'bake.json', report)
    scene.frame_set(0)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'atlas.blend'))


def check(folder):
    import bpy

    bpy.ops.wm.open_mainfile(filepath=str(folder/'atlas.blend'), load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    particles = [o for o in scene.objects if o.get('poe_generated_effect')]
    assert len(particles) == 1
    indices = []
    for frame in range(6):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        indices.append(particles[0].pass_index)
        assert indices[-1] == frame, indices
        scene.render.filepath = str(folder/f'frame-{frame}.png')
        bpy.ops.render.render(write_still=True)
    assert all(image.packed_file for image in bpy.data.images if image.source == 'FILE')
    dump(folder/'reopen.json', dict(indices=indices, autoexec=False, packed=True))


def test(folder):
    from PIL import Image

    image = Image.new('RGBA', (96, 64))
    for frame, color in enumerate(COLORS):
        x, y = frame % 3, frame // 3
        image.paste((*color, 255), (x*32, y*32, (x+1)*32, (y+1)*32))
    image.save(folder/'atlas.png')
    script = Path(__file__).resolve()
    blender(script, ['make', folder], folder/'make.log')
    blender(script, ['check', folder], folder/'check.log')
    samples = []
    for frame, expected in enumerate(COLORS):
        path = folder/f'frame-{frame}.png'
        with Image.open(path) as rendered:
            actual = rendered.convert('RGBA').getpixel((48, 48))
        assert actual[3] >= 250 and all(abs(a-b) <= 3 for a, b in zip(actual, expected)), (frame, actual, expected)
        samples.append(dict(frame=frame, rgba=actual, expected=expected, sha256=digest(path)))
    assert len({row['sha256'] for row in samples}) == 6
    result = dict(ok=True, atlas=[3, 2], reopened=load(folder/'reopen.json'), samples=samples,
                  blendSha256=digest(folder/'atlas.blend'),
                  limitations=['Authored atlas regression only; native PET timing and client sorting are not validated'])
    dump(folder/'result.json', result)
    print('Rectangular PET atlas render OK', folder)


if __name__ == '__main__':
    if '--' in sys.argv:
        mode, target = sys.argv[sys.argv.index('--')+1:]
        {'make': make, 'check': check}[mode](Path(target))
    else:
        lab = LOCAL/'bridge-lab/effect-atlas-check'
        lab.mkdir(parents=True, exist_ok=True)
        target = Path(tempfile.mkdtemp(prefix='atlas-', dir=lab))
        print(target, flush=True)
        test(target)
