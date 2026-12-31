"""Run from Blender: blender -b --factory-startup --python-exit-code 1 -P render.py -- tidal OUTPUT."""

import argparse
import importlib
import json
import os
from pathlib import Path
import sys
from time import perf_counter

import bpy

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import setup

MARKERS = {
    'shatterlight': [(1,'Gather'),(9,'Sweep'),(25,'Shatter'),(41,'Dissolve')],
    'cinder': [(1,'Gather'),(13,'Form'),(21,'Flight'),(53,'Burst'),(65,'Embers')],
    'rainline': [(1,'Charge'),(11,'Strike'),(21,'Impact'),(33,'Spread'),(49,'Fade')],
    'tidal': [(1,'Engrave'),(21,'Light'),(43,'Counterrotate'),(69,'Release'),(87,'Fade')],
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    records = json.loads((HERE / 'works.json').read_text('utf-8'))['works']
    parser.add_argument('effect', choices=[w['generator'] for w in records])
    parser.add_argument('output', type=Path)
    parser.add_argument('--frames', help='comma-separated frame numbers, or all; omit to save only the editable scene')
    parser.add_argument('--draft', action='store_true', help='render at half size into draft/, never into frames/')
    parser.add_argument('--energy', type=float, default=1, help='emission multiplier (0.25–2)')
    parser.add_argument('--force', action='store_true', help='replace rendered frames of the same settings')
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])

    spec = next(work for work in records if work['generator'] == args.effect)
    start, end = spec['frames']
    if not .25 <= args.energy <= 2:
        parser.error('--energy must lie between 0.25 and 2')
    if args.frames == 'all':
        frames = list(range(start, end + 1))
    elif args.frames:
        try:
            frames = list(dict.fromkeys(map(int, args.frames.split(','))))
        except ValueError:
            parser.error('--frames must be integers separated by commas, or all')
    else:
        frames = []
    if any(not start <= f <= end for f in frames):
        parser.error(f'frames must lie between {start} and {end}')

    out = args.output.resolve()
    image_dir = out / ('draft' if args.draft else 'frames')
    if frames:
        image_dir.mkdir(parents=True, exist_ok=True)
        # Never mix frames produced at a different strength. Use a new output
        # directory when changing design parameters, or --force with all frames.
        marker = image_dir / 'settings.json'
        settings = {'id': spec['id'], 'version': spec['version'], 'energy': args.energy, 'seed': spec['seed']}
        if marker.exists() and json.loads(marker.read_text('utf-8')) != settings:
            if not (args.force and args.frames == 'all'):
                parser.error('render settings changed: use a new output directory or --frames all --force')
        marker.write_text(json.dumps(settings, indent=2) + '\n', 'utf-8')
    out.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = spec['titleEn']
    setup(scene, end)
    module = 'bosses.' + args.effect if 'candidate' in spec else args.effect
    importlib.import_module(module).build(scene, spec['seed'], args.energy)
    if not scene.camera:
        raise ValueError('effect has no preview camera')
    markers = MARKERS.get(args.effect) or zip(spec['stageStarts'], spec['markers'], strict=True)
    for frame, name in markers:
        scene.timeline_markers.new(name, frame=frame)
    scene['work_id'] = spec['id']
    scene['seed'] = spec['seed']
    scene['energy'] = args.energy
    if spec.get('license'):
        scene['license'] = spec['license']
        scene['author'] = spec['author']
        scene['title'] = spec['titleZh'] + ' / ' + spec['titleEn']
        scene['description'] = spec.get('candidate', {}).get('reason') or ' / '.join(spec['stages'])
        scene['review'] = spec['review']
        note = bpy.data.texts.new('COPYING.txt')
        note.write((HERE.parent.parent / 'LICENSE').read_text(encoding='utf-8'))
        note.write('\n' + scene['title'] + ' | ' + scene['author'] + '\n')
        note.write('Original procedural VFX study. No external game assets.\n')
        note.write('Use the timeline markers to inspect each stage. F12 renders the current frame.\n')
    # The stand-alone .blend can be re-rendered without any Python module or textures.
    scene.render.filepath = '//frames/frame-'
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'VIEW_3D':
                area.spaces.active.region_3d.view_perspective = 'CAMERA'
                area.spaces.active.shading.color_type = 'MATERIAL'
                area.spaces.active.overlay.show_overlays = False
    scene.frame_set(spec['coverFrame'])
    if not args.draft:
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(out / (args.effect + '.blend')), compress=True)

    if args.draft:
        scene.render.resolution_percentage = 50
    started = perf_counter()
    rendered = 0
    for i, frame in enumerate(frames, 1):
        dest = image_dir / f'frame-{frame:04d}.png'
        if dest.is_file() and dest.stat().st_size and not args.force:
            continue
        temp = dest.with_suffix('.tmp.png')
        scene.frame_set(frame)
        scene.render.filepath = str(temp)
        bpy.ops.render.render(write_still=True)
        os.replace(temp, dest)
        rendered += 1
        if rendered == 1 or i == len(frames) or rendered % 12 == 0:
            mean = (perf_counter() - started) / rendered
            print(f'{args.effect}: requested {i}/{len(frames)}; rendered {rendered}; {mean:.2f} s/frame', flush=True)


if __name__ == '__main__':
    main()
