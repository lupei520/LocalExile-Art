"""Build an original scene with a morphing mesh and compare its world vertices after native import."""
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vfxbridge.common import blender, run, load, dump, digest


def positions(scene, f):
    import bpy
    scene.frame_set(f)
    deps = bpy.context.evaluated_depsgraph_get()
    points = []
    for item in scene.objects:
        if item.type == 'MESH':
            obj = item.evaluated_get(deps)
            points.extend([list(obj.matrix_world @ v.co) for v in obj.data.vertices])
    return points


def make(folder):
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 12, 35
    scene.render.fps = 24
    carrier = bpy.data.objects.new('Turntable', None)
    scene.collection.objects.link(carrier)
    bpy.ops.mesh.primitive_cube_add(size=.7)
    obj = bpy.context.object
    obj.parent = carrier
    obj.location = (1,0,0)
    obj.scale = (1,.7,1.2)
    obj.shape_key_add(name='Basis')
    key = obj.shape_key_add(name='Fin')
    for i, p in enumerate(key.data):
        p.co.z += .17*i
        p.co.y += .046*i
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1,radius=.15)
    pivot = bpy.context.object
    pivot.parent = carrier
    pivot.location.z = 1
    for frame,k in ((12,0),(22,1),(35,.2)):
        carrier.rotation_euler.z = 3.2*k
        carrier.location = (.7*k, .8*k, 2*k)
        carrier.keyframe_insert(data_path='rotation_euler',frame=frame)
        carrier.keyframe_insert(data_path='location',frame=frame)
        key.value = k
        key.keyframe_insert(data_path='value',frame=frame)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'source.blend'))
    dump(folder/'before.json', [positions(scene,i) for i in range(12,36)])


def check(folder):
    import bpy
    import numpy as np
    ref = load(folder/'before.json')
    scene = bpy.context.scene
    assert scene.frame_end == 24 and scene.render.fps == 24
    worst = 0.
    for i, expected in enumerate(ref):
        actual = np.array(positions(scene,i))
        distances = np.linalg.norm(actual[:,None,:]-np.array(expected)[None,:,:],axis=2)
        worst = max(worst, *(distances.min(axis=a).max() for a in (0,1)))
    print('Max spatial error', worst)
    assert worst < .0001, worst


def test(folder):
    script = Path(__file__).resolve()
    blender(script, ['make',folder], folder/'create.log')
    source = folder/'source.blend'
    sha = digest(source)
    cmd = [sys.executable, '-B','-X','utf8', ROOT/'vfxbridge/__main__.py']
    run([*cmd,'export','--input',source,'--kind','animated','--name','Fin','--out',folder/'bundle'],folder/'export.log')
    assert sha == digest(source)
    manifest = load(folder/'bundle/b2p-manifest.json')
    recipe = load(Path(manifest['sourceRecipe']))
    sources = {a['name']: folder/'bundle'/a['source'] for a in recipe['assets']}
    for row in manifest['assets']:
        assert Path(row['source']) == sources[row['name']]
        assert digest(Path(row['source'])) == row['sourceSha256']
    run([*cmd,'import','--input',folder/'bundle/native.zip','--out',folder/'edit'], folder/'import.log')
    asset, = load(folder/'edit/report.json')['assets']
    assert len(asset['scene']['bones']) == 10 and asset['scene']['triangles']==32
    blender(script, ['check',folder], folder/'check.log',folder/'edit'/asset['blend'])
    print('Animated OK, 24 frames, 10 bones, 32 triangles.', (folder/'check.log').read_text('utf-8',errors='replace').split('Max spatial error')[-1].splitlines()[0])


if __name__ == '__main__':
    if '--' in sys.argv:
        mode, name = sys.argv[sys.argv.index('--')+1:]
        {'make':make,'check':check}[mode](Path(name))
    else:
        with tempfile.TemporaryDirectory(prefix='motion-bake-') as tmp:
            test(Path(tmp))
