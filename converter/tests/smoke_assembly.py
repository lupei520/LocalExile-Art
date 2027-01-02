"""Check moved preview links and every integer pose against the individual imports."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vfxbridge.common import LOCAL
from vfxbridge.assembly import assemble
from vfxbridge.common import STATE, blender, digest, dump, inside, load, run


def fingerprint(objects, graph):
    """Stream every vertex and pose without retaining the animation in memory."""
    import numpy as np

    result = hashlib.sha256()
    for obj in sorted(objects, key=lambda o: o.name):
        if obj.type not in ('ARMATURE', 'MESH'):
            continue
        evaluated = obj.evaluated_get(graph)
        result.update(obj.name.encode())
        result.update(np.ascontiguousarray(evaluated.matrix_world, dtype=np.float32))
        if obj.type == 'MESH':
            coords = np.empty(3 * len(evaluated.data.vertices), dtype=np.float32)
            evaluated.data.vertices.foreach_get('co', coords)
            result.update(coords)
        else:
            result.update(np.ascontiguousarray([b.matrix for b in evaluated.pose.bones], dtype=np.float32))
    return result.digest()


def inspect(folder, render):
    import bpy
    import numpy as np
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector

    def open_scene(path):
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
        return bpy.context.scene

    original, moved = folder / 'original', folder / '移动后的工程'
    report = load(original / 'preview/report.json')
    first, last = report['scene']['frames']
    frames = range(first, last + 1)
    signatures = {}
    active = []
    for layer in report['layers']:
        name = layer['name']
        scene = open_scene(original / 'preview' / layer['source'])
        assert (scene.frame_start, scene.frame_end, scene.render.fps) == (first, last, report['fps'])
        for frame in frames:
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            signatures[name, frame] = fingerprint(scene.objects, graph)
            if (layer is report['layers'][0] and frame in report['scene']['boundsSamples']
                    and frame != round(last / 2)):
                amount = 0.
                for obj in scene.objects:
                    if obj.type == 'MESH':
                        poly = obj.evaluated_get(graph).data.polygons
                        area = np.empty(len(poly), dtype=np.float32)
                        poly.foreach_get('area', area)
                        amount += float(area.sum(dtype=np.float64))
                active.append((amount, frame))

    # Mark only the relocated copy. An absolute link back to the initial files
    # would otherwise still resolve, concealing the portability issue.
    layer = report['layers'][0]
    scene = open_scene(original / 'preview' / layer['source'])
    rig = scene.objects[layer['armature']]
    rig['assembly_local_edit'] = True
    bpy.ops.wm.save_as_mainfile(filepath=str((moved / 'preview' / layer['source']).resolve()),
                              copy=True, compress=True)
    # The one-frame fixture is a fresh copy. Its midpoint is hidden so a
    # preview that blindly picks the temporal middle will fail this check.
    amount, flash = max(active)
    if amount > 0:
        for obj in scene.objects:
            if obj.type == 'MESH':
                for key in (flash - 1, flash, flash + 1):
                    obj.hide_render = key != flash
                    obj.keyframe_insert(data_path='hide_render', frame=key)
        bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'flash/layer.blend'), copy=True, compress=True)
    for case in ['fps', 'origin', 'end', 'action']:
        scene = open_scene(original / 'preview' / layer['source'])
        rig = scene.objects[layer['armature']]
        if case == 'fps':
            scene.render.fps += 1
        elif case == 'origin':
            rig.location.x += 1
        elif case == 'end':
            scene.frame_end += 1
        else:
            rig.animation_data.action.name += '_changed'
        bpy.ops.wm.save_as_mainfile(filepath=str(folder / case / 'layer.blend'), copy=True, compress=True)

    scene = open_scene(moved / 'preview/preview.blend')
    assert scene.get('poe_assembly') and len(bpy.data.scenes) == 1
    assert (scene.frame_start, scene.frame_end, scene.render.fps) == (first, last, report['fps'])
    assert scene.frame_current == report['scene']['previewFrame']
    groups = scene.collection.children
    assert len(groups) == len(report['layers']) == len(bpy.data.libraries)
    assert groups[layer['name']].objects[layer['armature']].get('assembly_local_edit')
    for row in report['layers']:
        target = (moved / 'preview' / row['source']).resolve()
        for obj in groups[row['name']].objects:
            assert obj.library.filepath.startswith('//') and not obj.is_missing
            assert Path(bpy.path.abspath(obj.library.filepath)).resolve() == target
    for frame in frames:
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        for group in groups:
            assert fingerprint(group.objects, graph) == signatures[group.name, frame], (group.name, frame)
            if frame in report['scene']['boundsSamples']:
                for obj in group.objects:
                    if obj.type != 'MESH':
                        continue
                    evaluated = obj.evaluated_get(graph)
                    for corner in evaluated.bound_box:
                        point = evaluated.matrix_world @ Vector(corner)
                        x, y, depth = world_to_camera_view(scene, scene.camera, point)
                        assert 0 <= x <= 1 and 0 <= y <= 1, (group.name, frame, x, y)
                        assert scene.camera.data.clip_start <= depth <= scene.camera.data.clip_end
    assert any(signatures[name, frame] != signatures[name, first] for name, frame in signatures), 'no motion'
    if render:
        scene.frame_set(report['scene']['previewFrame'])
        scene.eevee.taa_render_samples = 8
        scene.render.filepath = str(folder / 'cover.png')
        bpy.ops.render.render(write_still=True)
    dump(folder / 'verified.json', dict(layers=len(groups), frames=len(frames), samples=len(signatures),
                                        flashFrame=flash if amount > 0 else None,
                                        vertices=report['scene']['vertices'], bones=report['scene']['bones']))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, help='Existing import (default imports current ART-VFX-005)')
    p.add_argument('--render', action='store_true', help='Also save a representative camera image')
    args = p.parse_args()
    lab = LOCAL / 'bridge-lab'
    lab.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix='assembly-', dir=lab))
    print('Assembly smoke output', folder, flush=True)
    src = args.input
    if src is None:
        base = STATE / 'builds/ART-VFX-005'
        archive = inside(base, load(base / 'current.json')['build']) / 'native.zip'
        src = folder / 'import'
        run([sys.executable, '-B', '-X', 'utf8', ROOT / 'vfxbridge' / '__main__.py', 'import', '--input', archive,
             '--out', src], folder / 'import.log')
    recipe = src / 'recipe.json' if src.is_dir() else src
    data = load(recipe)
    original = folder / 'original'
    original.mkdir()
    shutil.copyfile(recipe, original / 'recipe.json')
    for asset in data['assets']:
        target = inside(original, asset['source'])
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(inside(recipe.parent, asset['source']), target)
    target = original / 'preview'
    assemble(SimpleNamespace(input=original, out=target))
    report = load(target / 'report.json')
    assert report['ok'] and digest(target / 'preview.blend') == report['previewSha256']
    moved = folder / '移动后的工程'
    first = inside(original, data['assets'][0]['source'])
    shutil.copytree(original, moved, ignore=lambda path, files: [first.name] if Path(path) == first.parent else [])
    cases = dict(fps='帧率', origin='骨架世界原点', end='结束帧', action='激活配方')
    for case in [*cases, 'flash']:
        dump(folder / case / 'recipe.json', dict(data, assets=[dict(data['assets'][0], source='layer.blend')]))
    blender(Path(__file__).resolve(), [folder, int(args.render)], folder / 'motion.log')
    flash = load(folder / 'verified.json')['flashFrame']
    if flash is not None:
        dest = folder / 'flash/preview'
        assemble(SimpleNamespace(input=dest.parent, out=dest))
        assert load(dest / 'scene.json')['previewFrame'] == flash
    for row in report['layers']:
        assert digest(target / row['source']) == row['sha256']
    for case, message in cases.items():
        dest = folder / case / 'preview'
        try:
            assemble(SimpleNamespace(input=dest.parent, out=dest))
            raise AssertionError(f'accepted invalid {case}')
        except RuntimeError as exc:
            assert message in str(exc), exc
            assert not load(dest / 'report.json')['ok'] and not (dest / 'preview.blend').exists()
    if args.render:
        from PIL import Image
        with Image.open(folder / 'cover.png') as pic:
            assert any(hi - lo > 10 for lo, hi in pic.getextrema()[:3]), 'empty preview'
    print('Assembly OK', json.dumps(load(folder / 'verified.json')), 'rejected', ', '.join(cases))


if __name__ == '__main__':
    if 'bpy' in sys.modules and '--' in sys.argv:
        folder, render = sys.argv[sys.argv.index('--') + 1:]
        inspect(Path(folder), bool(int(render)))
    else:
        main()
