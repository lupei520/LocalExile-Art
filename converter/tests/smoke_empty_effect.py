"""Save and reopen effects with a valid rig but no renderable mesh geometry."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
ERROR = dict(path='Metadata/synthetic/missing.pet', emitter=0, error='Synthetic missing particle resource')
CASES = ('particle_error', 'declared_empty')


def job(name):
    identity = [1., 0., 0., 0., 0., 1., 0., 0., 0., 0., 1., 0., 0., 0., 0., 1.]
    animation = dict(bones=[dict(name='root', parent=-1, matrix=identity)],
                     clips=[dict(name='wave', frames=4, fps=4, tracks=[])])
    payload = dict(clip='wave', emitters=[], meshes={}, materials={},
                   errors=[ERROR] if name == 'particle_error' else [])
    return dict(name=name, kind='effect', fps=4, pureParticles=True, glb=None, materials=[],
                defaultAnimation='wave', warnings=[],
                native=dict(triangles=0, skins=[1], animations=[dict(name='wave', seconds=1.)]),
                actions=dict(wave=dict(playback='once', events=[])),
                runtime=dict(animationData=animation, particleData=payload))


def build(folder, name):
    from vfxbridge.import_scene import import_asset

    (folder / 'work' / name).mkdir(parents=True)
    source = job(name)
    (folder / 'job.json').write_text(json.dumps(source, indent=2), 'utf-8')
    import_asset(folder, source)


def verify(folder, name):
    import bpy
    from vfxbridge.import_scene import inspect_scene

    source = job(name)
    report = inspect_scene(source)
    assert not [o for o in bpy.context.scene.objects if o.type == 'MESH'], report
    assert report['triangles'] == 0 and report['vertices'] == 0 and report['meshes'] == [], report
    assert report['bones'] == ['root'] and set(report['actions']) == {'wave'}, report
    assert report['particleBake']['objects'] == 0, report
    assert report['particleBake']['errors'] == source['runtime']['particleData']['errors'], report
    assert report['previewGeometry']['status'] == 'empty' and report['previewGeometry']['bounds'] is None, report
    result = dict(ok=True, reopened=True, name=name, report=report)
    (folder / 'verification.json').write_text(json.dumps(result, indent=2), 'utf-8')


if __name__ == '__main__':
    if '--' in sys.argv:
        operation, path, name = sys.argv[sys.argv.index('--') + 1:]
        {'build': build, 'verify': verify}[operation](Path(path), name)
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument('--out', type=Path, required=True)
        folder = parser.parse_args().out.resolve()
        folder.mkdir(parents=True, exist_ok=False)
        from vfxbridge.common import blender

        script = Path(__file__).resolve()
        results = []
        for name in CASES:
            target = folder / name
            target.mkdir()
            blender(script, ['build', target, name], target / 'build.log')
            blender(script, ['verify', target, name], target / 'reopen.log', target / (name + '.blend'))
            results.append(json.loads((target / 'verification.json').read_text('utf-8')))
        result = dict(ok=all(r['ok'] for r in results), cases=results,
                      boundary='Empty preview diagnostic and retained source errors; not visual acceptance')
        (folder / 'verification.json').write_text(json.dumps(result, indent=2), 'utf-8')
        print(json.dumps(dict(ok=result['ok'], cases=len(results))))
