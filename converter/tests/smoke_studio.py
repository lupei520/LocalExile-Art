"""End-to-end, isolated Blender session with an authored B2P self-test bundle."""
from pathlib import Path
import os
import sys
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vfxbridge.common import LOCAL
from vfxbridge.common import BLENDER, digest, load


def blender_test(fixture, scratch):
    import bpy
    from vfxbridge import studio
    studio.register()
    job = studio.JOB

    def complete():
        assert job.proc
        job.proc.wait(timeout=450)
        job.step()
        if job.failed:
            raise AssertionError(job.log.read_text('utf-8', errors='replace')[-1800:])
        print(job.status, flush=True)
        return job.result

    def read(src, verify=False):
        cfg = bpy.context.window_manager.poe_bridge
        cfg.output = str(scratch)
        assert bpy.ops.poe_bridge.read(filepath=str(src), verify=verify) == {'FINISHED'}
        return complete()

    def write():
        cfg = bpy.context.window_manager.poe_bridge
        cfg.output = str(scratch)
        path = bpy.data.filepath
        original = digest(Path(path)) if path else None
        assert bpy.ops.poe_bridge.write() == {'FINISHED'}
        result = complete()
        assert bpy.data.filepath == path and (not path or digest(Path(path)) == original)
        return result

    try:
        edited = read(fixture/'b2p-manifest.json')
        assert len(job.projects) == 3
        files = {p.stem: p for p in job.projects}
        for name, kind in [('B2PProbeRig','rigged'), ('B2PProbeEffect','effect'), ('B2PProbeProp','static')]:
            bpy.ops.wm.open_mainfile(filepath=str(files[name]), load_ui=False, use_scripts=False)
            cfg = bpy.context.window_manager.poe_bridge
            assert cfg.kind == kind and cfg.asset == name and cfg.mod == 'b2pselftest', (cfg.kind,cfg.asset,cfg.mod)
            if kind == 'rigged':
                assert cfg.actions == 'attack'
                act = bpy.data.actions['attack']
                act.pose_markers[0].frame = 18
                act.pose_markers.new('follow').frame = 21
                act['poe_playback'] = 'loop'
            if kind == 'effect':
                shader = next(n for m in bpy.data.materials for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
                shader.inputs['Emission Strength'].default_value = 5.75
            bundle = write()
            data = load(bundle/'b2p-manifest.json')
            assert data['ok'] and data['assets'][0]['kind']==kind
            archive = bundle/'native.zip'
            read(archive, verify=True)
            actual = load(read(archive)/'report.json')['assets'][0]
            assert actual['scene']['triangles'] == (120 if kind=='effect' else 12)
            if kind == 'rigged':
                assert actual['actions']['attack']==dict(playback='loop',events=[dict(name='contact',ms=600),dict(name='follow',ms=700)]),actual['actions']
            if kind == 'effect':
                assert abs(actual['scene']['materials'][0]['emissionStrength']-5.75) < 0.001
        assert load(edited/'report.json')['ok']
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.curve.primitive_bezier_circle_add(radius=.4)
        ring = bpy.context.object
        ring.data.resolution_u = 3
        ring.data.bevel_depth = .05
        ring.data.bevel_resolution = 1
        bpy.context.scene.frame_end = 6
        for f in (1, 6):
            ring.location.z = .3 * f
            ring.keyframe_insert(data_path='location', frame=f)
        cfg = bpy.context.window_manager.poe_bridge
        cfg.asset, cfg.kind, cfg.fps = 'CurveOnly', 'animated', bpy.context.scene.render.fps
        bundle = write()
        assert load(bundle/'b2p-manifest.json')['assets'][0]['kind'] == 'effect'
        layers = read(bundle/'native.zip')
        assert load(layers/'report.json')['assets'][0]['scene']['triangles'] > 0
        assert Path(cfg.recipe) == layers/'recipe.json'
        assert bpy.ops.poe_bridge.recipe(mode='assemble') == {'FINISHED'}
        preview = complete()/'preview.blend'
        assert job.projects == [preview]
        bpy.ops.wm.open_mainfile(filepath=str(preview), load_ui=False, use_scripts=False)
        cfg = bpy.context.window_manager.poe_bridge
        cfg.output = str(scratch)
        assert Path(cfg.recipe) == layers/'recipe.json' and not bpy.ops.poe_bridge.write.poll()
        assert bpy.ops.poe_bridge.recipe(mode='export') == {'FINISHED'}
        rebuilt = complete()
        assert (rebuilt/'native.zip').is_file() and load(rebuilt/'b2p-manifest.json')['ok']
        assert load(rebuilt/'b2p-manifest.json')['assets'][0]['name'] == 'CurveOnly_01'
        assert bpy.ops.poe_bridge.recipe(mode='pack-project') == {'FINISHED'}
        archive = complete()/'project.zip'
        assert archive.is_file()
        assert bpy.ops.poe_bridge.unpack(filepath=str(archive)) == {'FINISHED'}
        unpacked = complete()
        assert Path(cfg.recipe) == unpacked/'recipe.json' and not cfg.restore_maps
        assert job.projects == [unpacked/'preview/preview.blend', unpacked/'CurveOnly_01.blend']
        assert bpy.ops.poe_bridge.recipe(mode='export') == {'FINISHED'}
        assert (complete()/'native.zip').is_file()
        print('Studio OK: static, effect HDR, rig events, curve-only, ZIP verify, preview and recipe rebuild, source retained')
    finally:
        studio.unregister()


if __name__ == '__main__':
    if '--' in sys.argv:
        blender_test(*map(Path,sys.argv[sys.argv.index('--')+1:]))
    else:
        fixture = Path(os.environ.get('EXILE_IMPORT_FIXTURE', LOCAL/'bridge-lab/bundle')).resolve()
        with tempfile.TemporaryDirectory(prefix='studio-') as scratch:
            subprocess.run([BLENDER, '-b','--factory-startup','--disable-autoexec','--python-exit-code','1',
                            '-P', Path(__file__).resolve(), '--', fixture, scratch], cwd=ROOT,
                           env=dict(os.environ, EXILE_BRIDGE_PYTHON=sys.executable, PYTHONDONTWRITEBYTECODE='1'),
                           check=True, timeout=1500)
