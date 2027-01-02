"""Bake painted morphs across two layers and check native UV placement against the artist scene."""
from collections import defaultdict
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]
from vfxbridge.common import LOCAL, blender, digest, dump, load, run

FRAMES = (0, 6, 12, 18, 24)


def measure(scene):
    import bpy
    samples = {}
    for frame in FRAMES:
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        points = defaultdict(list)
        for obj in scene.objects:
            if obj.type != 'MESH':
                continue
            evaluated = obj.evaluated_get(graph)
            mesh = evaluated.data
            for face in mesh.polygons:
                name = evaluated.material_slots[face.material_index].material.name.casefold()
                for i in face.loop_indices:
                    uv = tuple(round(x, 5) for x in mesh.uv_layers.active.uv[i].vector)
                    vertex = mesh.vertices[mesh.loops[i].vertex_index]
                    points[f'{name}/{uv}'].append(list(evaluated.matrix_world @ vertex.co))
        samples[str(frame)] = dict(points)
    return samples


def make(folder):
    import bpy
    from smoke_material_roundtrip import author
    author(folder, True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 0, 24
    scene.render.fps = 24
    cube = next(o for o in scene.objects if o.type == 'MESH')
    cube.shape_key_add(name='Basis')
    key = cube.shape_key_add(name='Wave')
    for i, p in enumerate(key.data):
        p.co.z += .06 * i
    for frame, amount in ((0, 0.), (12, 1.), (24, .25)):
        cube.rotation_euler.y = .45 * amount
        cube.keyframe_insert(data_path='rotation_euler', frame=frame)
        key.value = amount
        key.keyframe_insert(data_path='value', frame=frame)
    # 28 x 8 tracks forces a split at the 220-joint boundary. Unpack one
    # source image to exercise a relative external dependency as well.
    for i in range(1, 28):
        copy = cube.copy()
        copy.location = ((i % 7)*3, (i // 7)*3, 0)
        scene.collection.objects.link(copy)
    tex = bpy.data.images['glow.png']
    tex.unpack(method='USE_ORIGINAL')
    tex.filepath = '//glow.png'
    dump(folder/'original.json', measure(scene))
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'animated.blend'))
    cube.data.uv_layers.remove(cube.data.uv_layers.active)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'missing-uv.blend'))


def check(folder):
    import bpy
    import numpy as np
    expected = load(folder/'original.json')
    actual = {frame: defaultdict(list) for frame in expected}
    for asset in load(folder/'edit/report.json')['assets']:
        bpy.ops.wm.open_mainfile(filepath=str(folder/'edit'/asset['blend']), load_ui=False, use_scripts=False)
        for frame, groups in measure(bpy.context.scene).items():
            for uv, rows in groups.items():
                actual[frame][uv].extend(rows)
    error = 0.
    for frame, groups in expected.items():
        assert groups.keys() == actual[frame].keys(), (frame, groups.keys() ^ actual[frame].keys())
        for uv, points in groups.items():
            # Triangulation and continuous transparency duplicate some corners.
            # Compare both directions within each (material, UV) bucket.
            a, b = np.array(points), np.array(actual[frame][uv])
            distances = np.linalg.norm(a[:, None, :] - b[None, :, :], axis=2)
            error = max(error, *(float(distances.min(axis=i).max()) for i in (0, 1)))
    assert error < .0001, error
    dump(folder/'geometry.json', dict(maxPositionError=error, samples=len(expected), groups=len(expected['0'])))


def test(folder):
    from PIL import Image
    for name in ('rgb', 'rgba', 'glow'):
        img = Image.new('RGBA', (8, 8))
        img.putdata([(43+10*x, 74+5*y, 141+7*(x+y), 36*x if name == 'rgba' else 255)
                     for y in range(8) for x in range(8)])
        if name == 'glow':
            img = Image.new('RGBA', (8, 8), (255, 172, 64, 255))
        img.save(folder/(name+'.png'))
    script = Path(__file__).resolve()
    blender(script, ['make', folder], folder/'author.log')
    source = folder/'animated.blend'
    sha = digest(source)
    cmd = [sys.executable, '-B', '-X', 'utf8', ROOT/'vfxbridge/__main__.py']

    def export(target, mode, source=source):
        run([*cmd, 'export', '--input', source, '--kind', 'animated', '--name', 'Paint',
             '--material-mode', mode, '--out', folder/target], folder/(target+'.log'))
        return load(folder/target/'baked/bake.json')

    for mode in ('preserve', 'auto'):
        result = export(mode, mode)
        assert result['materialPolicy'] == 'preserve' and len(result['paintedMaterials']) == 3
        assert digest(source) == sha
    assert load(folder/'auto/b2p-manifest.json')['files'] == load(folder/'preserve/b2p-manifest.json')['files']
    broken = folder/'missing-uv.blend'
    try:
        export('reject', 'preserve', broken)
    except RuntimeError as exc:
        assert '没有 UV' in str(exc) and not (folder/'reject/native.zip').exists(), exc
        assert '没有 UV' in (folder/'reject/bake.log').read_text('utf-8', errors='replace')
    else:
        raise AssertionError('preserve accepted a missing UV map')
    assert '没有 UV' in export('fallback', 'auto', broken)['materialFallback']
    # A second build of the baked recipe must no longer depend on the external image.
    (folder/'glow.png').rename(folder/'moved.png')
    run([*cmd, 'export', '--input', folder/'auto/recipe.json', '--out', folder/'again'], folder/'again.log')
    assert load(folder/'auto/b2p-manifest.json')['files'] == load(folder/'again/b2p-manifest.json')['files']
    run([*cmd, 'import', '--input', folder/'again/native.zip', '--out', folder/'edit'], folder/'import.log')
    report = load(folder/'edit/report.json')
    assert report['ok'] and len(report['assets']) == 2
    for asset in report['assets']:
        mats = {m['name'].casefold(): m for m in asset['materials']}
        assert mats['cutout']['alphaMode'] == 'MASK' and abs(mats['cutout']['alphaCutoff']-.27) < 1e-6
        assert mats['film']['alphaMode'] == 'BLEND' and mats['solid']['EmissiveFactor'] == [3.25]*3
        for key, name in [('AlbedoTransparency_TEX_png', 'rgb.png'), ('Emissive_TEX_png', 'moved.png')]:
            path = folder/'edit/work'/asset['name']/mats['solid'][key]
            with Image.open(path) as a, Image.open(folder/name) as b:
                assert a.convert('RGBA').tobytes() == b.convert('RGBA').tobytes()
    blender(script, ['check', folder], folder/'check.log')
    print('Painted motion OK', load(folder/'geometry.json'))


if __name__ == '__main__':
    if '--' in sys.argv:
        mode, name = sys.argv[sys.argv.index('--')+1:]
        {'make': make, 'check': check}[mode](Path(name))
    else:
        lab = LOCAL/'bridge-lab/material-check'
        lab.mkdir(parents=True, exist_ok=True)
        case = Path(tempfile.mkdtemp(prefix='paint-', dir=lab))
        print(case, flush=True)
        test(case)
