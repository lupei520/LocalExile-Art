# SPDX-License-Identifier: MIT
"""Open the delivered scenes in a clean, offline Blender and test the actual project files."""
from pathlib import Path
import json
import sys
import traceback

import bpy
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from ledger import OUT, read_score, write
from render import fingerprint


def main():
    if not bpy.app.background:
        raise RuntimeError('Run with -b only')
    selected=set(sys.argv[sys.argv.index('--')+1:]) if '--' in sys.argv else set()
    failures={}
    verified=[]
    samples={}
    tmp=OUT/'reopen'
    tmp.mkdir(exist_ok=True)
    for w in read_score():
        code=w['code']
        if selected and code not in selected:
            continue
        folder=OUT/code
        try:
            receipt=json.loads((folder/'ready.json').read_text('utf-8'))
            assert receipt['source']==fingerprint(w,1.),'old source or altered energy'
            bpy.ops.wm.open_mainfile(filepath=str(folder/(code+'.blend')),load_ui=False,use_scripts=False)
            sc=bpy.context.scene
            assert sc['id']==w['id'] and sc.camera and sc.frame_current==w['coverFrame']
            assert (sc.frame_start,sc.frame_end,sc.render.fps)==(1,64,24)
            assert (sc.render.resolution_x,sc.render.resolution_y)==(1280,720)
            assert not bpy.data.libraries and not bpy.data.sounds
            assert not [i for i in bpy.data.images if i.source=='FILE' and not i.packed_file]
            assert len(sc.timeline_markers)==len(w['markers']) and len(bpy.data.actions)>0
            assert all(o.animation_data for o in sc.objects if o.type=='MESH')
            if code in ('g0000','g0006','g0300','g0679','g0470','g0175','g0276','g0405'):
                # No handlers or generator calls. Compare in scene-linear space.
                frames=(1,w['coverFrame'],64) if code=='g0000' else (w['coverFrame'],)
                errors=[]
                for f in frames:
                    sc.frame_set(f)
                    path=tmp/f'{code}-{f}.png'
                    sc.render.filepath=str(path)
                    bpy.ops.render.render(write_still=True)
                    def pixels(p):
                        im=bpy.data.images.load(str(p),check_existing=False)
                        a=np.empty(len(im.pixels),dtype=np.float32)
                        im.pixels.foreach_get(a)
                        bpy.data.images.remove(im)
                        return a
                    mae=float(np.mean(np.abs(pixels(path)-pixels(folder/'frames'/f'shot-{f:04d}.png'))))
                    errors.append(round(mae,7))
                    assert mae<.003,(code,f,mae)
                samples[code]=errors
            verified.append(code)
        except Exception as exc:
            failures[code]=str(exc) or 'assertion'
            traceback.print_exc()
    result=dict(verified=len(verified),failed=failures,samples=samples)
    write(OUT/('reopen-sample.json' if selected else 'reopen.json'),result)
    print('OPENED',len(verified),'FAILED',len(failures),list(failures)[:8],flush=True)
    if failures or not verified:
        raise RuntimeError('Check reopen report')


if __name__=='__main__':
    main()
