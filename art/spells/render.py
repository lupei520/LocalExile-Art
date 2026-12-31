# SPDX-License-Identifier: MIT
"""blender -b --factory-startup --python-exit-code 1 -P art/spells/render.py -- g0000 --film"""
import argparse
import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter
import traceback

import bpy
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from ledger import OUT, read_score, write
from loom import EYE, UP, X, Stage, END
from accents import EXTRAS


def fit(scene):
    """Project evaluated 3-D vertices on every frame, excluding only invisible fringes."""
    basis = np.array((X, UP), dtype=np.float32).T
    low,high = np.full(2,1e4),np.full(2,-1e4)
    meshes = []
    for ob in scene.objects:
        if ob.type!='MESH':
            continue
        n = len(ob.data.vertices)
        colors = np.empty((n,4),np.float32)
        ob.data.color_attributes['Radiance'].data.foreach_get('color',colors.ravel())
        sel = colors[:,:3].max(axis=1)>.085
        if sel.any():
            meshes.append((ob,np.empty((n,3),np.float32),sel))
    for f in range(2,END):
        scene.frame_set(f)
        graph = bpy.context.evaluated_depsgraph_get()
        for ob,v,sel in meshes:
            if ob.hide_render or ob.color[3]<.035:
                continue
            ev = ob.evaluated_get(graph)
            ev.data.vertices.foreach_get('co',v.ravel())
            transform = np.asarray(ev.matrix_world,dtype=np.float32)
            xy = v[sel] @ (transform[:3,:3].T @ basis) + transform[:3,3] @ basis
            low = np.minimum(low,xy.min(axis=0))
            high = np.maximum(high,xy.max(axis=0))
    center = (low+high)/2
    width = max(high[0]-low[0],(high[1]-low[1])*16/9)
    if not 0.5 < width < 45:
        raise ValueError(f'Unexpected bounds {low}, {high}')
    scene.camera.location = EYE*23+X*float(center[0])+UP*float(center[1])
    scene.camera.data.ortho_scale = max(8.35,float(width)*1.105)
    return [round(float(x),4) for x in (*low,*high,scene.camera.data.ortho_scale)]


def build(spec,energy):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    scene = bpy.context.scene
    scene.name = spec['code']+' · '+spec['titleEn'][:42]
    stage = Stage(scene,spec,energy)
    module,name = spec['generator'].split('.')
    getattr(importlib.import_module(module),name)(stage)
    if spec['code'] in EXTRAS:
        stage.section('04 · '+EXTRAS[spec['code']].__name__)
        EXTRAS[spec['code']](stage)
    bounds = fit(scene)
    for frame,label in spec['markers']:
        scene.timeline_markers.new(label,frame=frame)
    for key in ('id','titleZh','titleEn','author','license','motion','gesture','seed','version','ink'):
        scene[key] = spec[key]
    scene['energy'] = energy
    scene['frustum'] = bounds
    stage.finish()
    return scene,bounds


def fingerprint(spec,energy):
    keys = ('code','titleZh','titleEn','ink','gesture','coverFrame','generator','seed','version','markers')
    h = hashlib.sha256(json.dumps([energy]+[spec[k] for k in keys]).encode())
    generator = spec['generator'].split('.')[0]
    dependencies = {'conjure':('sigils',),'ritual':('sigils','conjure')}
    for module in ('loom','elements',generator,*dependencies.get(generator,())):
        h.update((HERE/(module+'.py')).read_bytes())
    if spec['code'] in EXTRAS:
        h.update((HERE/'accents.py').read_bytes())
    return h.hexdigest()


def render(spec,args):
    started = perf_counter()
    code = spec['code']
    dest = args.output.resolve()/code
    marker = dest/'ready.json'
    blend = dest/(code+'.blend')
    cover = dest/'cover.png'
    video = dest/'preview.webm'
    sig = fingerprint(spec,args.energy)
    if (args.film and not args.force and marker.exists() and
            json.loads(marker.read_text('utf-8'))['source']==sig and all(p.is_file() and p.stat().st_size for p in (blend,cover,video))):
        return
    scene,bounds = build(spec,args.energy)
    if args.proof:
        dest.parent.mkdir(exist_ok=True,parents=True)
        scene.render.resolution_percentage = 50
        scene.eevee.taa_render_samples = 5
        scene.render.filepath = str(dest.with_suffix('.png'))
        bpy.ops.render.render(write_still=True)
        print('PROOF',code,bounds,flush=True)
        return
    dest.mkdir(parents=True,exist_ok=True)
    if not args.film and marker.exists() and json.loads(marker.read_text('utf-8'))['source']!=sig:
        raise ValueError('Choose another output directory or regenerate the full film')
    if args.film:
        marker.unlink(missing_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(blend),compress=True)
    if not args.film:
        return
    frames = dest/'frames'
    frames.mkdir(exist_ok=True)
    scene.render.filepath = str(frames/'shot-')
    scene.render.use_overwrite = True
    bpy.ops.render.render(animation=True)
    shutil.copyfile(frames/f"shot-{spec['coverFrame']:04d}.png",cover)
    temp = dest/'preview.new.webm'
    subprocess.run([args.ffmpeg,'-hide_banner','-v','error','-y','-framerate','24','-start_number','1',
                    '-i',str(frames/'shot-%04d.png'),'-frames:v',str(END),'-an','-c:v','libvpx-vp9',
                    '-threads','8','-cpu-used','4','-row-mt','1','-tile-columns','1','-crf','17','-b:v','0',
                    '-pix_fmt','yuv420p','-g','24',str(temp)],check=True)
    os.replace(temp,video)
    receipt = dict(id=spec['id'],source=sig,energy=args.energy,blender=bpy.app.version_string,
                   objects=len(scene.objects),bounds=bounds,seconds=round(perf_counter()-started,2),
                   sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (blend,cover,video)})
    write(dest/'ready.new.json',receipt)
    os.replace(dest/'ready.new.json',marker)
    print('FILM',code,receipt['seconds'],bounds,flush=True)


def main():
    if not bpy.app.background:
        raise RuntimeError('Use a separate background Blender process (-b)')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('works',nargs='+',help='g0000, a motion name, or all')
    parser.add_argument('--output',type=Path,default=OUT)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--film',action='store_true')
    group.add_argument('--proof',action='store_true')
    parser.add_argument('--ffmpeg',default=shutil.which('ffmpeg'))
    parser.add_argument('--force',action='store_true')
    parser.add_argument('--energy',type=float,default=1.)
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    if not .25 <= args.energy <= 2 or (args.film and not args.ffmpeg):
        parser.error('Energy must be between 0.25 and 2. Films require FFmpeg on PATH or --ffmpeg.')
    all_items = list(read_score())
    unknown = set(args.works)-{'all'}-{w[k] for w in all_items for k in ('code','motion')}
    if unknown:
        parser.error(f'Unknown selection {unknown}')
    failed = []
    for spec in all_items:
        if not set(args.works).intersection(('all',spec['code'],spec['motion'])):
            continue
        try:
            render(spec,args)
        except Exception:
            failed.append(spec['code'])
            print('FAILED',spec['code'],flush=True)
            traceback.print_exc()
    if failed:
        raise RuntimeError(f'Failed works: {failed}')


if __name__=='__main__':
    main()
