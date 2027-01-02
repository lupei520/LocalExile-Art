"""Exercise render visibility, painted layout guards and their desktop export result."""
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vfxbridge.common import LOCAL, blender, digest, dump, load, run


def surface(folder):
    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end, scene.render.fps = 1, 3, 3
    mesh = bpy.data.meshes.new('Surface')
    mesh.from_pydata([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (2, 0, 1), (2, 1, 1)],
                     [], [(0, 1, 2, 3), (1, 4, 5, 2)])
    obj = bpy.data.objects.new('Late', mesh)
    scene.collection.objects.link(obj)
    mesh.uv_layers.new(name='Editing')
    render = mesh.uv_layers.new(name='Painting')
    uv = [(0., 0.), (.5, 0.), (.5, 1.), (0., 1.), (.5, 0.), (1., 0.), (1., 1.), (.5, 1.)]
    render.uv.foreach_set('vector', [v for point in uv for v in point])
    render.active_render = True
    mesh.uv_layers.active_index = 0
    for poly in mesh.polygons:
        poly.use_smooth = True
    mesh.normals_split_custom_set([(0., 0., 1.)] * 4 + [(-.6, 0., .8)] * 4)
    image = bpy.data.images.new('Paint', width=2, height=2)
    image.pixels[:] = [.2, .5, .8, 1.] * 4
    image.filepath_raw = str(folder/'paint.png')
    image.file_format = 'PNG'
    image.save()
    image.pack()
    mat = bpy.data.materials.new('Paint')
    mat.use_nodes = True
    shader = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    texture = mat.node_tree.nodes.new('ShaderNodeTexImage')
    texture.image = image
    mat.node_tree.links.new(texture.outputs['Color'], shader.inputs['Base Color'])
    mesh.materials.append(mat)
    return scene, obj, shader


def sample(scene, mode='preserve'):
    from vfxbridge.bake import track
    from vfxbridge.motion import sample_motion

    job = dict(materialMode=mode)
    return sample_motion(scene, job, track, 220, 8)


def visibility_and_splits(folder):
    import bpy
    import numpy as np
    from vfxbridge import bake, motion_paint
    from vfxbridge.motion import render_objects

    scene, obj, _ = surface(folder)
    expected_uv = np.array([tuple(v.vector) for v in obj.data.uv_layers['Painting'].uv]).reshape(2, 8)
    expected_normals = np.array([tuple(n.vector) for n in obj.data.corner_normals]).reshape(2, 4, 3)
    parent = bpy.data.collections.new('Visibility')
    child = bpy.data.collections.new('Nested')
    scene.collection.children.link(parent)
    parent.children.link(child)
    parent.hide_render = True
    # A second membership must keep an object visible through its root path.
    shared = obj.copy()
    shared.name = 'Always'
    shared.location.x = 10
    child.objects.link(shared)
    scene.collection.objects.link(shared)
    dormant = obj.copy()
    dormant.name = 'Dormant'
    dormant.hide_render = True
    scene.collection.objects.link(dormant)
    nested = obj.copy()
    nested.name = 'NestedOnly'
    child.objects.link(nested)
    for frame, hidden in ((1, True), (2, False), (3, True)):
        obj.hide_render = hidden
        obj.keyframe_insert(data_path='hide_render', frame=frame)
    scene.frame_set(1)
    assert shared in render_objects(scene) and nested not in render_objects(scene)
    scene.collection.children.link(child)
    assert nested in render_objects(scene), 'A second visible collection path was ignored'
    scene.collection.children.unlink(child)
    parts, report = sample(scene)
    assert {row['object'] for row in report['objects']} == {'Late', 'Always'}, report
    assert set(report['inactive']) == {'Dormant', 'NestedOnly'}, report
    assert len(parts) == 4, len(parts)
    patterns = {}
    for row, pair in zip(report['objects'], (parts[:2], parts[2:]), strict=True):
        scales = [max(abs(s) for s in key[2]) > .5 for key in pair[0][3]]
        patterns[row['object']] = scales
        for i, part in enumerate(pair):
            assert np.max(np.abs(np.array(part[2][0].uv) - expected_uv[i])) < 1e-6
            assert np.max(np.abs(np.array(part[2][0].normals) - expected_normals[i])) < 1e-6
    assert patterns == dict(Late=[False, True, False], Always=[True, True, True]), patterns
    library = folder/'paints.blend'
    motion_paint.save_library(library, report['paintedMaterials'])
    worst = 0.
    for i, part in enumerate(parts):
        expected = part[2][0]
        bake.make_rig([part], folder/f'split-{i}.blend', 3, 'play', library)
        mesh = next(o.data for o in bpy.context.scene.objects if o.type == 'MESH')
        uv = np.array([tuple(v.vector) for v in mesh.uv_layers.active.uv]).ravel()
        assert np.max(np.abs(uv - expected.uv)) < 1e-6, (i, uv, expected.uv)
        normals = np.array([tuple(n.vector) for n in mesh.corner_normals])
        error = float(np.linalg.norm(normals - expected.normals, axis=1).max())
        assert error < .0002, (i, error)
        worst = max(worst, error)
    print('Collection visibility and split render UV/normals OK', worst, flush=True)
    return dict(layers=len(parts), maxNormalError=worst, visibility=patterns)


def layout_guards(folder):
    import bpy
    from vfxbridge.motion_paint import PaintError

    cases = {}
    for name in ('uv', 'material', 'assignment'):
        scene, obj, shader = surface(folder)
        if name == 'uv':
            control = bpy.data.objects.new('Warp', None)
            scene.collection.objects.link(control)
            origin = bpy.data.objects.new('Origin', None)
            scene.collection.objects.link(origin)
            modifier = obj.modifiers.new('Moving UV', 'UV_WARP')
            modifier.uv_layer = 'Painting'
            modifier.object_from = origin
            modifier.object_to = control
            for frame in (1, 3):
                control.location.x = .1 * frame
                control.keyframe_insert(data_path='location', frame=frame)
            reason = 'UV 随时间变化'
        elif name == 'material':
            for frame in (1, 3):
                shader.inputs['Emission Strength'].default_value = float(frame)
                shader.inputs['Emission Strength'].keyframe_insert(data_path='default_value', frame=frame)
            reason = '无关键帧'
        else:
            other = obj.data.materials[0].copy()
            other.name = 'Other'
            obj.data.materials.append(other)
            tree = bpy.data.node_groups.new('Switch surface', 'GeometryNodeTree')
            for direction in ('INPUT', 'OUTPUT'):
                tree.interface.new_socket(name='Geometry', in_out=direction, socket_type='NodeSocketGeometry')
            source = tree.nodes.new('NodeGroupInput')
            target = tree.nodes.new('NodeGroupOutput')
            assign = tree.nodes.new('GeometryNodeSetMaterialIndex')
            tree.links.new(source.outputs['Geometry'], assign.inputs['Geometry'])
            tree.links.new(assign.outputs['Geometry'], target.inputs['Geometry'])
            obj.modifiers.new('Switch surface', 'NODES').node_group = tree
            for frame, index in ((1, 0), (3, 1)):
                assign.inputs['Material Index'].default_value = index
                assign.inputs['Material Index'].keyframe_insert(data_path='default_value', frame=frame)
            reason = '面材质分配随时间变化'
        scene.frame_set(1)
        source = folder/f'{name}.blend'
        bpy.ops.wm.save_as_mainfile(filepath=str(source))
        try:
            sample(scene)
        except PaintError as exc:
            assert reason in str(exc), (name, exc)
        else:
            raise AssertionError(f'preserve accepted animated {name}')
        _, report = sample(scene, 'auto')
        assert reason in report['materialFallback'] and not report['paintedMaterials'], report
        cases[name] = str(source)
    print('Dynamic UV, material and face assignment rejection/fallback OK', flush=True)
    return cases


def make(folder):
    summary = visibility_and_splits(folder)
    summary['cases'] = layout_guards(folder)
    dump(folder/'guards.json', summary)


def desktop(folder):
    import time
    from unittest.mock import patch
    from vfxbridge import desktop as ui

    window = ui.tk.Tk()
    window.withdraw()
    app = ui.Converter(window)
    source = folder/'uv.blend'
    before = digest(source)

    def complete():
        with patch.object(ui.messagebox, 'showwarning', side_effect=AssertionError('unexpected dialog')):
            app.start()
        until = time.monotonic() + 180
        while app.running and time.monotonic() < until:
            window.update()
            time.sleep(.05)
        assert not app.running, 'desktop timed out'
        return app.status.cget('text'), app.log.get('1.0', 'end')

    try:
        app.switch('export')
        for field, value in [('src', str(source)), ('kind', '无骨骼动画'), ('name', 'Surface'),
                             ('material', '自动处理'), ('out', str(folder/'desktop'))]:
            app.inputs[field].set(value)
        status, log = complete()
        assert '任务完成，材质已转为纯色' in status, (status, log[-1800:])
        assert app.status.cget('fg') == ui.ERROR and 'UV 随时间变化' in log
        assert (app.result/'native.zip').is_file() and digest(source) == before
        report = load(app.result/'baked/bake.json')
        assert 'UV 随时间变化' in report['materialFallback']
        app.follow.invoke()
        assert app.mode == 'import' and Path(app.get('src')) == folder/'desktop/native.zip'
        app.switch('export')
        for field, value in [('src', str(folder/'material.blend')), ('material', '保留材质'),
                             ('out', str(folder/'rejected'))]:
            app.inputs[field].set(value)
        status, _ = complete()
        assert '失败' in status and app.status.cget('fg') == ui.ERROR, status
        assert not app.follow.winfo_manager() and not (app.result/'native.zip').exists()
        assert '无关键帧' in (app.result/'bake.log').read_text('utf-8', errors='replace')
        print('Desktop fallback warning, import shortcut and strict rejection OK', flush=True)
    finally:
        window.destroy()


def native(folder):
    import numpy as np
    from vfxbridge.corners import LIMITS, Mesh

    sources = sorted(folder.glob('split-*.blend'))
    hashes = {source: digest(source) for source in sources}
    assets = [dict(kind='effect', name=f'Surface_{i:02}', source=source.name, armature='Motion',
                   actions=['play'], fps=3, materialMode='preserve') for i, source in enumerate(sources)]
    dump(folder/'recipe.json', dict(schemaVersion=2, name='Surface', mod='surfaces', assets=assets))
    command = [sys.executable, '-B', '-X', 'utf8', ROOT/'vfxbridge/__main__.py']
    run([*command, 'export', '--input', folder/'recipe.json', '--out', folder/'native'], folder/'native.log')
    errors = dict.fromkeys(LIMITS, 0.)
    for asset in assets:
        name = asset['name']
        base = folder/'native/work'/name
        before, after = Mesh(base/(name+'.glb')), Mesh(base/(name+'.roundtrip.glb'))
        order = {bone: i for i, bone in enumerate(before.bones)}
        assert set(before.bones) == set(after.bones)
        for a, b in zip(before.primitives, after.primitives, strict=True):
            lhs, rhs = before.corners(a, order), after.corners(b, order)
            assert np.array_equal(lhs[6], rhs[6]), 'Skin bindings changed'
            for index, key in ((3, 'position'), (4, 'normal'), (5, 'uv'), (7, 'weight')):
                delta = lhs[index].astype(np.float64) - rhs[index]
                amount = np.linalg.norm(delta, axis=1) if key == 'normal' else np.abs(delta)
                errors[key] = max(errors[key], float(amount.max(initial=0)))
    assert all(errors[key] <= LIMITS[key] for key in errors), errors
    run([*command, 'roundtrip', '--input', folder/'native/native.zip', '--out', folder/'roundtrip'],
        folder/'roundtrip.log')
    report = load(folder/'roundtrip/report.json')
    assert report['ok'] and report['summary']['passed'] == 4, report
    assert not report['summary']['materialChanges'] and not report['summary']['uncheckedHeaders']
    assert all(digest(source) == sha for source, sha in hashes.items())
    dump(folder/'native-check.json', dict(cornerErrors=errors, roundtrip=report['summary']))
    print('Native split surfaces and full roundtrip OK', errors, flush=True)


def studio_worker(folder):
    import bpy
    from vfxbridge import studio

    studio.register()
    try:
        job = studio.JOB
        for case, mode in (('uv', 'auto'), ('material', 'preserve')):
            source = folder/f'{case}.blend'
            sha = digest(source)
            bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=False, use_scripts=False)
            cfg = bpy.context.window_manager.poe_bridge
            cfg.output = str(folder/'studio')
            cfg.asset, cfg.kind, cfg.material, cfg.fps = 'Surface', 'animated', mode, 3
            assert bpy.ops.poe_bridge.write() == {'FINISHED'}
            job.proc.wait(timeout=180)
            job.step()
            assert bpy.data.filepath == str(source) and digest(source) == sha
            if mode == 'auto':
                assert not job.failed and job.warning and '纯色' in job.status, job.status
                assert (job.result/'native.zip').is_file()
                assert 'UV 随时间变化' in load(job.result/'baked/bake.json')['materialFallback']
            else:
                assert job.failed and not job.warning and not (job.result/'native.zip').exists(), job.status
                assert '无关键帧' in (job.result/'bake.log').read_text('utf-8', errors='replace')
        print('Studio material fallback warning and strict rejection OK', flush=True)
    finally:
        studio.unregister()


if __name__ == '__main__':
    if '--' in sys.argv:
        args = sys.argv[sys.argv.index('--')+1:]
        if args[0] == 'studio':
            studio_worker(Path(args[1]))
        else:
            make(Path(args[0]))
    else:
        lab = LOCAL/'bridge-lab/motion-check'
        lab.mkdir(parents=True, exist_ok=True)
        folder = Path(tempfile.mkdtemp(prefix='surfaces-', dir=lab))
        print(folder, flush=True)
        blender(Path(__file__).resolve(), [folder], folder/'guards.log')
        if '--desktop' in sys.argv:
            desktop(folder)
        if '--native' in sys.argv:
            native(folder)
        if '--studio' in sys.argv:
            from vfxbridge.common import BLENDER
            run([BLENDER, '-b', '--factory-startup', '--disable-autoexec', '--python-exit-code', '1',
                 '-P', Path(__file__).resolve(), '--', 'studio', folder], folder/'studio.log',
                env=dict(EXILE_BRIDGE_PYTHON=sys.executable))
            print('Studio material fallback warning and strict rejection OK', flush=True)
        print('Motion surface guards OK', load(folder/'guards.json'))
