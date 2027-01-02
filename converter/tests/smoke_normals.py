"""Exercise Blender bind normals on an original collapsed pole and a bent quad."""
import json
import math
from pathlib import Path
import struct
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vfxbridge.common import LOCAL
from vfxbridge.common import B2P, blender, digest, dump, load, run


def make(folder):
    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    # Verify the import hook is restored if Blender rejects a file. A changed
    # hook signature must switch to a plain import, without touching the hook.
    from types import SimpleNamespace
    from unittest.mock import patch
    from vfxbridge import bind_normals
    from io_scene_gltf2.blender.imp import mesh as importer

    original = importer.set_poly_smoothing

    def fail(**kwargs):
        assert importer.set_poly_smoothing is not original
        raise ValueError('cancelled')

    with patch.object(bind_normals, 'bpy', SimpleNamespace(app=bpy.app, data=bpy.data, ops=SimpleNamespace(
            import_scene=SimpleNamespace(gltf=fail)))):
        try:
            bind_normals.import_glb(folder/'absent.glb')
        except ValueError as exc:
            assert str(exc) == 'cancelled'
        else:
            raise AssertionError('expected cancelled import')
    assert importer.set_poly_smoothing is original
    with patch.object(importer, 'set_poly_smoothing', lambda other_api: None):
        assert bind_normals._helpers() is None

    # A pre-existing action with the same name should not shadow the generated clip.
    bpy.data.actions.new('attack').use_fake_user = True
    mesh = bpy.data.meshes.new('Pole')
    obj = bpy.data.objects.new('Pole', mesh)
    bpy.context.scene.collection.objects.link(obj)
    points, faces, normals = [], [], []
    for i in range(6):
        x, y = math.cos(i * math.pi / 3), math.sin(i * math.pi / 3)
        points.extend([(x, y, 0), (0, 0, 1)])
        normals.extend([(x, y, 0), (.8*x, .8*y, .6)])
        a, b = 2*i, 2*((i+1) % 6)
        faces.extend([(a, b, b+1), (a, b+1, a+1)])
    points.extend([(3, 0, 0), (4, 0, 0), (4, 1, 0), (3, 1, .01)])
    normals.extend([(0, 0, 1)] * 4)
    faces.extend([(12, 13, 14), (12, 14, 15)])
    mesh.from_pydata(points, [], faces)
    mesh.materials.append(bpy.data.materials.new('Polar'))
    attr = mesh.attributes.new('custom_normal', 'FLOAT_VECTOR', 'POINT')
    attr.data.foreach_set('vector', [v for n in normals for v in n])
    mesh.update()
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'source.blend'))


def check_edits(folder):
    import bpy
    import numpy as np
    sys.path.insert(0, str(B2P/'blender'))
    from b2p_common import cached_bind_normals, prepare_bind_normals

    bpy.ops.wm.open_mainfile(filepath=str(folder/'edit/PolarRig.blend'), load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    obj, = [o for o in scene.objects if o.type == 'MESH']
    mesh = obj.data
    assert mesh.attributes['custom_normal'].data_type == 'INT16_2D'
    expected = cached_bind_normals(mesh)
    assert expected is not None
    for face in mesh.polygons:
        if face.area == 0:
            assert not face.use_smooth
            continue
        for i in face.loop_indices:
            target = expected[mesh.loops[i].vertex_index]
            assert math.dist(mesh.corner_normals[i].vector, target) < .001

    def at(frame):
        scene.frame_set(frame)
        data = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        return np.array([n.vector[:] for n in data.corner_normals])

    assert np.linalg.norm(at(0)[-6:] - at(11)[-6:], axis=1).max() > .05, 'frozen armature normals'
    for case in ('point', 'flat', 'edge', 'custom', 'deleted', 'backup', 'modifier', 'shape'):
        obj.data = mesh.copy()
        data = obj.data
        if case == 'point':
            data.vertices[0].co.x += 1
        elif case == 'flat':
            data.polygons[0].use_smooth = not data.polygons[0].use_smooth
        elif case == 'edge':
            data.edges[0].use_edge_sharp = not data.edges[0].use_edge_sharp
        elif case == 'custom':
            data.normals_split_custom_set_from_vertices([(1, 0, 0)] * len(data.vertices))
        elif case == 'deleted':
            data.attributes.remove(data.attributes['custom_normal'])
        elif case == 'backup':
            data.attributes['.b2p_bind_normal'].data[0].vector.x += 1
        elif case == 'modifier':
            mod = obj.modifiers.new('Subdivision', 'SUBSURF')
        else:
            obj.shape_key_add(name='Basis')
        result = prepare_bind_normals([obj])
        assert result == dict(restored=[], skipped=[data.name]), (case, result)
        if case == 'modifier':
            obj.modifiers.remove(mod)
        obj.data = mesh
        bpy.data.meshes.remove(data)
    mesh.normals_split_custom_set_from_vertices([(1, 0, 0)] * len(mesh.vertices))
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'edited.blend'), copy=True)


def normals(path):
    """Independent GLB corner read for the two single-primitive fixtures."""
    raw = path.read_bytes()
    size, = struct.unpack_from('<I', raw, 12)
    doc = json.loads(raw[20:20+size])
    primitive, = doc['meshes'][0]['primitives']

    def values(idx, width):
        a = doc['accessors'][idx]
        view = doc['bufferViews'][a['bufferView']]
        offset = 28 + size + view.get('byteOffset', 0) + a.get('byteOffset', 0)
        fmt = struct.Struct('<' + {5121: 'B', 5123: 'H', 5125: 'I', 5126: 'f'}[a['componentType']] * width)
        return [fmt.unpack_from(raw, offset + i*view.get('byteStride', fmt.size)) for i in range(a['count'])]

    data = values(primitive['attributes']['NORMAL'], 3)
    return [data[i] for i, in values(primitive['indices'], 1)]


def test():
    base = LOCAL/'bridge-lab/normal-analysis'
    base.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=base))
    print('Normal test', folder, flush=True)
    script = Path(__file__).resolve()
    blender(script, ['make', folder], folder/'create.log')
    assets = [dict(name='PolarRig', kind='auto-rig', actions=['attack'], source='source.blend'),
              dict(name='PolarProp', kind='static', source='source.blend')]
    dump(folder/'recipe.json', dict(mod='normaltest', schemaVersion=2, assets=assets))
    command = [sys.executable, '-B', '-X', 'utf8', ROOT/'vfxbridge/__main__.py']

    def convert(op, src, dest):
        run([*command, op, '--input', folder/src, '--out', folder/dest], folder/(dest+'.log'))

    convert('export', 'recipe.json', 'original')
    clips = load(folder/'original/b2p-manifest.json')['assets'][0]['animations']
    assert [a['name'] for a in clips] == ['attack'] and clips[0]['events'][0]['ms'] == 500
    convert('import', 'original/native.zip', 'edit')
    files = {p: digest(p) for p in (folder/'edit').glob('*.blend')}
    assert len(files) == 2
    convert('export', 'edit/recipe.json', 'rebuilt')
    for item in load(folder/'edit/report.json')['assets']:
        name = item['name']
        assert item['scene']['bindNormals']['cached'] and not item['scene']['bindNormals']['skipped']
        assert item['scene']['bindNormals']['isolatedFaces'] == 6
        before = folder/'original/work'/name
        after = folder/'rebuilt/work'/name
        assert load(before/f'{name}.blender-report.json')['bindNormals'] == dict(restored=[], skipped=[])
        assert load(after/f'{name}.blender-report.json')['bindNormals']['restored']
        original = normals(before/f'{name}.roundtrip.glb')
        assert len(original) == 42
        for suffix, tolerance in [('.glb', .0001), ('.roundtrip.glb', .007)]:
            output = normals(after/(name+suffix))
            error = max(math.dist(x, y) for x, y in zip(original, output, strict=True))
            print(name, suffix, 'maximum normal error', error)
            assert error < tolerance, error
    for stage in ('original', 'rebuilt'):
        for item in load(folder/stage/'b2p-manifest.json')['assets']:
            assert item['verification']['roundtrip_counts']['verts'] == 16
    blender(script, ['edits', folder], folder/'edits.log')
    rig = next(row for row in load(folder/'edit/recipe.json')['assets'] if row['name'] == 'PolarRig')
    dump(folder/'changed.json', dict(mod='normaltest', schemaVersion=2, assets=[dict(rig, source='edited.blend')]))
    convert('export', 'changed.json', 'changed')
    altered = folder/'changed/work/PolarRig'
    assert load(altered/'PolarRig.blender-report.json')['bindNormals']['skipped']
    assert all(x > .99 for x, _, _ in normals(altered/'PolarRig.glb')[-6:]), 'normal edit lost'
    assert all(digest(p) == value for p, value in files.items())
    print('Static, rigged, deformed, edit protections and untouched input files passed.')


if __name__ == '__main__':
    if '--' in sys.argv:
        operation, target = sys.argv[sys.argv.index('--')+1:]
        {'make': make, 'edits': check_edits}[operation](Path(target))
    else:
        test()
