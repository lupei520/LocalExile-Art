"""Check edited scenes and render key poses from isolated .blend copies in Blender.

blender -b --factory-startup --python-exit-code 1 -P art/vfx/verify_bosses.py -- OUTPUT [--public]
"""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

import bpy

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from boss_pack import PUBLIC, manifest, require, workdir


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('output', type=Path)
    ap.add_argument('--public', action='store_true', help='Use packaged assets instead of private renders')
    args = ap.parse_args(sys.argv[sys.argv.index('--')+1:])
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    results = []
    for w in manifest()['works']:
        uid = w['id']
        src = PUBLIC / (uid+'.blend') if args.public else workdir(w)/(w['generator']+'.blend')
        with tempfile.TemporaryDirectory() as tmp:
            isolated = Path(tmp) / (uid + '.blend')
            shutil.copyfile(src, isolated)
            bpy.ops.wm.open_mainfile(filepath=str(isolated), load_ui=False, use_scripts=False)
            scene = bpy.context.scene
            render = scene.render
            require(scene.get('work_id') == uid and scene.get('seed') == w['seed'], uid)
            require(scene.get('author') == w['author'] and scene.get('license') == 'MIT', uid)
            require('COPYING.txt' in bpy.data.texts and 'MIT License' in bpy.data.texts['COPYING.txt'].as_string(), uid)
            require([scene.frame_start, scene.frame_end] == w['frames'] and scene.camera, uid)
            require((render.resolution_x, render.resolution_y, render.resolution_percentage,
                     render.fps, render.fps_base) == (1280, 720, 100, 24, 1.0), uid)
            require(render.filepath.replace('\\', '/') == '//frames/frame-', 'Expected relative render path')
            require(not list(bpy.utils.blend_paths(absolute=False, packed=False)), 'External resource in '+uid)
            require(not bpy.data.libraries and not bpy.data.sounds and not bpy.data.movieclips, uid)
            require(not any(data.animation_data and data.animation_data.drivers for data in scene.objects), uid)
            require(sorted((p.frame, p.name) for p in scene.timeline_markers) ==
                    sorted(zip(w['stageStarts'], w['markers'])), 'Wrong markers for '+uid)
            for frame in [scene.frame_start, w['coverFrame'], scene.frame_end]:
                scene.frame_set(frame)
                render.filepath = str(output / f'{uid}-{frame:04}.png')
                bpy.ops.render.render(write_still=True)
            results.append({'id': uid, 'objects': len(scene.objects), 'actions': len(bpy.data.actions),
                            'markers': len(scene.timeline_markers), 'cover': w['coverFrame']})
            print('Verified', uid, flush=True)
    (output / 'scenes.json').write_text(json.dumps(results, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
