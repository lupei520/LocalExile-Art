"""Read local AST transforms and auxiliary streams omitted by ordinary glTF.

No client code runs. Compressed animation blocks use the explicitly selected
Oodle worker and its existing length-prefixed pipe protocol.
"""
from __future__ import annotations

import math
from pathlib import Path
import struct
import subprocess

KEY_WIDTHS=(4,5,4,4,5,4)


class Cursor:
    def __init__(self,data):self.data=data;self.offset=0
    def take(self,size):
        if size<0 or self.offset+size>len(self.data):raise ValueError('Truncated AST data')
        start=self.offset;self.offset+=size
        return self.data[start:self.offset]
    def read(self,fmt):return struct.unpack('<'+fmt,self.take(struct.calcsize('<'+fmt)))
    def byte(self):return self.read('B')[0]
    def uint(self):return self.read('I')[0]
    def name(self,size):return self.take(size).decode('ascii')


def decode_bundle(cursor,decoder):
    size,compressed_size,header_size=cursor.read('3I')
    if size>256*1024*1024:raise ValueError('AST animation payload exceeds 256 MiB')
    end=cursor.offset+header_size
    cursor.read('2I2Q')
    count,block_size=cursor.read('2I');cursor.take(16)
    if count>100000 or not block_size:raise ValueError('Invalid AST bundle block count/size')
    sizes=cursor.read(str(count)+'I')
    if cursor.offset!=end:raise ValueError('Invalid AST bundle header size')
    result=bytearray()
    for n in sizes:
        want=min(block_size,size-len(result))
        if want<=0:raise ValueError('AST bundle contains excess blocks')
        block=decoder(cursor.take(n),want)
        if len(block)!=want:raise ValueError('AST decoder returned the wrong byte count')
        result.extend(block)
    if len(result)!=size:raise ValueError('AST bundle size does not match its header')
    return bytes(result)


def parse(data,decoder):
    c=Cursor(data);version,bone_count,flags=c.read('3B')
    if version not in (8,9,10,11,12) or not bone_count:raise ValueError(f'Unsupported AST version {version}')
    clip_count=c.uint();light_count=c.byte()
    if clip_count>10000:raise ValueError('AST has too many clips')
    bones=[]
    for i in range(bone_count):
        sibling,child=c.read('2B');matrix=list(c.read('16f'))
        length=c.byte();flag=c.byte();name=c.name(length)
        if not name or not all(math.isfinite(v) for v in matrix):raise ValueError('Invalid AST bind bone')
        bones.append(dict(name=name,sibling=sibling,child=child,matrix=matrix,parent=-1))
    if len({b['name'] for b in bones})!=len(bones):raise ValueError('Duplicate AST bone names')
    for i,bone in enumerate(bones):
        child=bone['child'];seen=set()
        while child!=255:
            if child>=bone_count or child in seen or child==i:raise ValueError('Invalid AST child/sibling hierarchy')
            seen.add(child)
            if bones[child]['parent']!=-1:raise ValueError('AST bone has multiple parents')
            bones[child]['parent']=i;child=bones[child]['sibling']
    for i in range(bone_count):
        seen=set();walk=i
        while walk!=-1:
            if walk in seen:raise ValueError('AST parent cycle')
            seen.add(walk);walk=bones[walk]['parent']
    for _ in range(light_count):
        length=c.byte();c.take((56 if version==8 else 60)-1);c.take(length)
    clips=[]
    for _ in range(clip_count):
        tracks,flag,fps,kind=c.read('4B')
        if version>=11:c.byte()
        length=c.byte();base_length=c.byte() if version>=11 else 0
        offset,size=c.read('2I');name=c.name(length);base=c.name(base_length)
        if not fps or not name:raise ValueError('Invalid AST clip')
        clips.append(dict(name=name,fps=fps,playback=chr(kind),offset=offset,size=size,count=tracks,base=base))
    payload=decode_bundle(c,decoder) if clips else b''
    if c.offset!=len(data):raise ValueError('Unexpected trailing AST data')
    for clip in clips:
        p=Cursor(payload);p.offset=clip.pop('offset');end=p.offset+clip.pop('size')
        streams=[];last_frame=0.
        for _ in range(clip.pop('count')):
            flag=p.byte();bone=p.uint();counts=p.read('6I')
            if bone>=bone_count:raise ValueError('AST track targets a missing bone')
            if version>=11:p.uint()
            keys=[]
            for count,width in zip(counts,KEY_WIDTHS):
                if count>1000000:raise ValueError('AST track has too many keys')
                rows=[list(p.read(str(width)+'f')) for _ in range(count)]
                if any(not all(math.isfinite(x) for x in row) for row in rows):raise ValueError('Nonfinite AST key')
                if any(a[0]>b[0] for a,b in zip(rows,rows[1:])):raise ValueError('Unsorted AST keys')
                if rows:last_frame=max(last_frame,rows[-1][0])
                keys.append(rows)
            streams.append(dict(bone=bone,streams=keys))
        if p.offset!=end:raise ValueError('AST clip byte count mismatch')
        clip.update(tracks=streams,frames=last_frame)
    return dict(version=version,bones=bones,clips=clips)


def read(path,worker):
    if worker is None:raise ValueError('AST auxiliary streams require an Oodle worker')
    worker=Path(worker).resolve(strict=True)
    command=['node',str(worker)] if worker.suffix.lower() in ('.mjs','.js') else [str(worker)]
    process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                             cwd=worker.parent,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    def exact(size):
        data=bytearray()
        while len(data)<size:
            chunk=process.stdout.read(size-len(data))
            if not chunk:raise ValueError('Oodle worker ended before returning an AST block')
            data.extend(chunk)
        return bytes(data)
    def decoder(data,size):
        process.stdin.write(struct.pack('<2I',size,len(data))+data);process.stdin.flush()
        status,length=struct.unpack('<2I',exact(8))
        if length>256*1024*1024:raise ValueError('Oodle worker returned an excessive result')
        result=exact(length)
        if status:raise ValueError('Oodle worker: '+result.decode('utf-8',errors='replace'))
        return result
    try:return parse(Path(path).read_bytes(),decoder)
    finally:
        process.stdin.close()
        try:process.wait(timeout=5)
        except subprocess.TimeoutExpired:process.kill();process.wait()
        process.stdout.close();process.stderr.close()


def sample(rows,frame,default):
    if not rows:return default
    if frame<=rows[0][0]:return tuple(rows[0][1:])
    for a,b in zip(rows,rows[1:]):
        if frame<=b[0]:
            t=(frame-a[0])/(b[0]-a[0]) if b[0]!=a[0] else 1.
            return tuple(x+(y-x)*t for x,y in zip(a[1:],b[1:]))
    return tuple(rows[-1][1:])


def pose(data,clip_name,frame):
    from mathutils import Matrix,Quaternion,Vector
    clip=next(c for c in data['clips'] if c['name']==clip_name)
    local=[Matrix([b['matrix'][i:i+4] for i in range(0,16,4)]).transposed() for b in data['bones']]
    envelopes=[1.]*len(local)
    for track in clip['tracks']:
        i=track['bone'];s=track['streams'];t,q,scale=local[i].decompose()
        t=Vector(sample(s[2],frame,t));scale=Vector(sample(s[0],frame,scale))
        if s[1]:
            x,y,z,w=sample(s[1],frame,(q.x,q.y,q.z,q.w));q=Quaternion((w,x,y,z)).normalized()
        local[i]=Matrix.LocRotScale(t,q,scale)
        if s[5]:envelopes[i]=sample(s[5],frame,(0,0,1))[-1]
    world=[None]*len(local)
    def at(i):
        if world[i] is None:
            parent=data['bones'][i]['parent'];world[i]=at(parent)@local[i] if parent!=-1 else local[i]
        return world[i]
    return [at(i) for i in range(len(local))],envelopes
