# SPDX-License-Identifier: MIT
"""Verify every production film and the files tied to its receipt (PyAV, NumPy, Pillow)."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path

import av
import numpy as np
from PIL import Image

from ledger import OUT, HERE, read_score, write


def check(w,out):
    code=w['code']
    folder=out/code
    result={'code':code,'errors':[],'notes':[]}
    def require(test,msg):
        if not test:
            result['errors'].append(msg)
    try:
        receipt=json.loads((folder/'ready.json').read_text('utf-8'))
        require(receipt['id']==w['id'],'wrong receipt')
        for name in (code+'.blend','preview.webm','cover.png'):
            actual=hashlib.sha256((folder/name).read_bytes()).hexdigest()
            require(actual==receipt['sha256'][name],name+' checksum')
        orig=folder/'frames'/f"shot-{w['coverFrame']:04d}.png"
        if (folder/'frames').is_dir():
            require(orig.read_bytes()==(folder/'cover.png').read_bytes(),'cover is not the selected frame')
            require(len(list((folder/'frames').glob('shot-????.png')))==64,'PNG sequence incomplete')
        cover=np.asarray(Image.open(folder/'cover.png').convert('RGB'),dtype=np.float32)
        require(cover.shape==(720,1280,3),'cover shape')
        lit=[];edges=[];delta=[];previous=None;digest=hashlib.sha256()
        with av.open(str(folder/'preview.webm')) as movie:
            require(len(movie.streams)==1 and len(movie.streams.video)==1,'stream count')
            v=movie.streams.video[0]
            require(v.codec_context.name in ('vp9','libvpx-vp9'),'video codec')
            require((v.width,v.height)==(1280,720),'resolution')
            require(float(v.average_rate)==24.,'frame rate')
            v.codec_context.thread_count=2
            for i,frame in enumerate(movie.decode(v),1):
                require(abs(frame.time-(i-1)/24.)<.0011,'frame time '+str(i))
                y=frame.to_ndarray(format='yuv420p')[:720]
                slim=y[::3,::3].copy()
                digest.update(slim.tobytes())
                lit.append(int((slim>61).sum()))
                edges.append(int(max(y[:3].max(),y[-3:].max(),y[:,:3].max(),y[:,-3:].max())))
                if previous is not None:
                    delta.append(float(np.mean(np.abs(slim.astype(np.int16)-previous))))
                previous=slim
                if i==w['coverFrame']:
                    error=np.abs(frame.to_ndarray(format='rgb24').astype(np.float32)-cover)
                    result['coverMAE']=round(float(error.mean()),3)
                    require(error.mean()<6,'cover does not match video')
        require(len(lit)==64,'frame count')
        require(lit[0]==0 and lit[-1]==0,'first or last frame not clear')
        require(sum(n>2 for n in lit)>=34,'short visible duration')
        require(sum(d>.015 for d in delta)>=30,'insufficient motion')
        require(lit[w['coverFrame']-1]>32,'blank cover')
        peak=int(np.argmax(lit))+1
        if max(edges)>95:result['notes'].append('edge light')
        if lit[w['coverFrame']-1]<max(lit)*.11:result['notes'].append('weak cover')
        if any(not n for n in lit[16:43]):result['notes'].append('pause')
        if max(delta)>27:result['notes'].append('flash')
        result.update(frames=len(lit),motion=sum(d>.015 for d in delta),peakFrame=peak,
                      edge=max(edges),imageDigest=digest.hexdigest(),seconds=receipt['seconds'])
    except Exception as error:
        result['errors'].append(str(error))
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=OUT)
    parser.add_argument('--available',action='store_true',help='Check only completed works during rendering')
    parser.add_argument('--workers',type=int,default=3)
    args=parser.parse_args()
    works=list(read_score());out=args.output
    if args.available:
        works=[w for w in works if (out/w['code']/'ready.json').is_file()]
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        results=list(executor.map(lambda w:check(w,out),works))
    seen={}
    for row in results:
        key=row.get('imageDigest')
        if key and key in seen:
            row['errors'].append('duplicate of '+seen[key])
        seen[key]=row['code']
    failures=[r['code'] for r in results if r['errors']]
    notes=[r['code'] for r in results if r['notes']]
    summary=dict(checked=len(results),failures=failures,notes=notes)
    write(out/('partial-check.json' if args.available else 'check.json'),dict(summary=summary,results=results))
    print('Checked',len(results),'failed',len(failures),failures[:12],'review',len(notes),notes[:12])
    if failures or not results:
        raise SystemExit(1)


if __name__=='__main__':
    main()
