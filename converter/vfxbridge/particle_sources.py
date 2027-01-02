"""Local PET text, AO visual events, and their actual mesh/material dependencies."""
from __future__ import annotations

import hashlib
import json
import math
import re

from .effect_sources import collect as collect_material


def parse_pet(text):
    lines=[line.strip() for line in text.replace('\r','\n').splitlines() if line.strip() and not line.lstrip().startswith('//')]
    version=1
    if lines and lines[0].startswith('version '):version=int(lines.pop(0).split()[1])
    if version not in (1,2,3):raise ValueError(f'Unsupported PET version {version}')
    count=int(lines.pop(0));emitters=[]
    if count<0 or count>10000:raise ValueError('Invalid PET emitter count')
    for index in range(count):
        if not lines or lines.pop(0)!='{':raise ValueError('PET emitter must start with {')
        kind=lines.pop(0);material=json.loads(lines.pop(0));fields={}
        while lines and lines[0]!='}':
            tokens=re.findall(r'"[^"\n]*"|[^\s]+',lines.pop(0))
            key=tokens.pop(0)
            if key in fields:raise ValueError(f'Duplicate PET field {key}')
            fields[key]=[json.loads(t) if t.startswith('"') else t for t in tokens]
        if not lines or lines.pop(0)!='}':raise ValueError('Unclosed PET emitter')
        emitters.append(dict(index=index,type=kind,material=material,fields=fields,version=version))
    if lines:raise ValueError('Unexpected trailing PET data')
    return emitters


def section(text,name):
    match=re.search(r'\b'+re.escape(name)+r'\s*\{',text)
    if not match:return ''
    start=match.end();depth=1;quote=None;escape=False
    for i in range(start,len(text)):
        c=text[i]
        if quote:
            if escape:escape=False
            elif c==chr(92):escape=True
            elif c==quote:quote=None
        elif c in ('"',"'"):quote=c
        elif c=='{':depth+=1
        elif c=='}':
            depth-=1
            if depth==0:return text[start:i]
    raise ValueError(f'Unclosed AO section {name}')


def events(text,clip):
    groups={}
    for raw in re.findall(r'\bbone_group\s*=\s*"([^"\n]+)"',section(text,'BoneGroups')):
        parts=raw.split()
        if len(parts)<2:raise ValueError('Invalid AO bone group')
        groups[parts[0]]=parts[2:]
    body=section(text,'ParticleEffects');result=[]
    for raw in re.findall(r"\banimations\s*=\s*'([^']*)'",body):
        for animation in json.loads(raw):
            if animation['name']!=clip:continue
            for event in animation.get('events',[]):
                ref=event.get('filename','')
                if ref.lower().endswith('.pet'):
                    result.append(dict(path=ref,time=float(event.get('time',0)),bones=groups.get(event.get('bone_group'),[])))
    for raw in re.findall(r'\bparticle_effect\s*=\s*"([^"\n]+\.pet)"',body,re.I):
        result.append(dict(path=raw,time=0.,bones=[]))
    return result


def curve(emitter,key):
    tokens=emitter['fields'].get(key,[])
    if not tokens:return []
    if key in ('colour','color') and emitter['version']==1:
        values=[]
        for token in tokens:
            color=int(token,16)
            values.append(((color>>16&255)/255.,(color>>8&255)/255.,(color&255)/255.,(color>>24&255)/255.))
        return [(i/max(1,len(values)-1),v,'Linear') for i,v in enumerate(values)]
    if emitter['version']==1:
        values=[(float(t),) for t in tokens]
        return [(i/max(1,len(values)-1),v,'Linear') for i,v in enumerate(values)]
    width,count=map(int,tokens[:2]);data=tokens[2:]
    if not 1<=width<=4 or count<1 or len(data)!=count*(width+2):raise ValueError(f'Invalid PET curve {key}')
    rows=[]
    for i in range(count):
        row=data[i*(width+2):(i+1)*(width+2)];interp=row[-1]
        if interp not in ('Linear','Step','Constant'):raise ValueError(f'Unsupported PET interpolation {interp}')
        values=tuple(float(v) for v in row[1:-1]);time=float(row[0])
        if not all(math.isfinite(v) for v in (*values,time)):raise ValueError('Nonfinite PET curve')
        rows.append((time,values,interp))
    if any(a[0]>b[0] for a,b in zip(rows,rows[1:])):raise ValueError('Unsorted PET curve')
    return rows


def collect(root,text,clip,folder):
    from .importer import _file,_text
    from .common import PIPELINE,run,digest
    result=dict(schema='vfxbridge.particles/1',clip=clip,emitters=[],materials={},meshes={},inputs={},errors=[])
    def source(ref):
        path=_file(root,ref);result['inputs'][path.relative_to(root).as_posix()]=digest(path)
        return path
    for event_index,event in enumerate(events(text,clip)):
        try:emitters=parse_pet(_text(source(event['path'])))
        except (OSError,ValueError) as exc:
            result['errors'].append(dict(path=event['path'],error=str(exc)));continue
        for emitter in emitters:
            emitter.update(event=event,event_index=event_index)
            try:
                ref=emitter['material']
                if ref not in result['materials']:
                    payload=collect_material(root,json.loads(_text(source(ref))),folder)
                    result['materials'][ref]=payload;result['inputs'].update(payload['inputs'])
                model=(emitter['fields'].get('mesh_filename') or [''])[0]
                if model and model not in result['meshes']:
                    native=source(model)
                    token=hashlib.sha256(model.lower().encode('utf-8')).hexdigest()[:16]
                    path=folder/('particle-'+token+'.glb')
                    run([PIPELINE,'export-glb','--in',native,'--root',root,'--out',path],path.with_suffix('.log'))
                    result['meshes'][model]=path.name
                result['emitters'].append(emitter)
            except (OSError,ValueError,RuntimeError) as exc:
                result['errors'].append(dict(path=event['path'],emitter=emitter['index'],error=str(exc)))
    return result
