"""Collect local effect graph inputs into a portable Blender worker job."""
from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path

from .effect_graph import UnsupportedGraph


def render_passes(text):
    result=[]
    for raw in re.findall(r"\bRenderPasses\s*=\s*'([^']*)'",text):
        data=json.loads(raw)
        for row in data.get('passes',[]):
            if row.get('type')!='Append' or not row.get('is_main'):
                raise UnsupportedGraph('Only the main Append render pass is implemented')
            result.append(row['filename'])
    return result


def collect(root, material, folder, *, appended=()):
    from PIL import Image
    from .importer import _file, _relative, _text
    from .common import digest
    root,folder=Path(root),Path(folder)
    document=copy.deepcopy(material)
    sources=set()
    for ref in appended:
        path=_file(root,ref);sources.add(path)
        extra=json.loads(_text(path))
        document.setdefault('graphinstances',[]).extend(extra.get('graphinstances',[]))
    graphs={}
    texture_refs=set()
    def textures(doc):
        texture_refs.update(_relative(t['filename']) for t in doc.get('textures',[]) if t.get('filename'))
        for node in doc.get('nodes',[]):
            texture_refs.update(_relative(p['path']) for p in node.get('parameters',[]) if p.get('path'))
        for instance in doc.get('graphinstances',[]):
            for parameter in instance.get('custom_parameters',[]):
                texture_refs.update(_relative(p['path']) for p in parameter.get('parameters',[]) if p.get('path'))
    textures(document)
    default=document.get('defaultgraph') or {}
    if default.get('nodes') or default.get('links'):
        graphs['__defaultgraph__']=copy.deepcopy(default)
        document.setdefault('graphinstances',[]).insert(0,dict(parent='__defaultgraph__'))
    for instance in document.get('graphinstances',[]):
        ref=instance['parent']
        if ref=='__defaultgraph__':continue
        path=_file(root,ref);sources.add(path)
        graph=json.loads(_text(path))
        graphs[_relative(ref).lower()]=graph
        textures(graph)
    maps={}
    for ref in sorted(texture_refs):
        path=_file(root,ref);sources.add(path)
        token=hashlib.sha256(ref.lower().encode('utf-8')).hexdigest()[:16]
        target=folder/('fx-'+token+'.png')
        if not target.exists():
            with Image.open(path) as image:image.convert('RGBA').save(target)
        maps[ref.lower()]=target.name
    return dict(schema='vfxbridge.effect-graph/1',document=document,graphs=graphs,textures=maps,
                inputs={p.relative_to(root).as_posix():digest(p) for p in sorted(sources)})
