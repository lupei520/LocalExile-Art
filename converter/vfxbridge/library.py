"""Read published bridge receipts. No converters or subprocesses in HTTP handlers."""
from functools import lru_cache
from pathlib import Path
import re
from .common import STATE, digest, inside, load

MEDIA = {'native': ('native.webm','video/webm'), 'package': ('native.zip','application/zip'),
         'rig': ('roundtrip.blend','application/octet-stream')}
ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError)


@lru_cache(maxsize=3)
def _index(path, stamp):
    doc = load(path)
    if not isinstance(doc.get('links'), dict) or not isinstance(doc.get('items'), dict):
        raise ValueError('invalid index')
    return doc


def references(state=STATE):
    try:
        path = state/'references/index.json'
        return _index(path, path.stat().st_mtime_ns)
    except ERRORS:
        return {'links':{},'items':{}}


def candidate_paths():
    links = references()['links']
    return {uid:path for path, ids in links.items() if isinstance(ids, list) for uid in ids
            if isinstance(uid,str) and path.startswith('metadata/') and path.endswith('.ao')}


def reference_image(path, state=STATE):
    try:
        rel = references(state)['items'][path]['image']
        if not re.fullmatch('[0-9a-f]{12}/'+re.escape(path+'.png'), rel):
            return None
        root = state/'references'
        f = inside(root, rel)
        if f.suffix == '.png' and f.is_file() and 0 < f.stat().st_size <= 12*1024*1024:
            return f, 'image/png'
    except ERRORS:
        pass
    return None


@lru_cache(maxsize=256)
def _sha(path, size, modified):
    return digest(path)


def checked_hash(path):
    st = path.stat()
    return _sha(path, st.st_size, st.st_mtime_ns)


def attach(item, files, state=STATE):
    try:
        uid = item['id']
        if not re.fullmatch('ART-[A-Z0-9_-]{2,60}', uid) or not files.get('blend'):
            return
        root = state/'builds'/uid
        build = load(root/'current.json')['build']
        if not re.fullmatch('[0-9a-f]{12}', build):
            return
        folder = inside(state/'builds', root/build)
        doc = load(folder/'ready.json')
        if (doc['id'] != uid or doc['build'] != build or doc['frames'] != item['frames'] or
                doc['fps'] != item['fps'] or doc['source'] != checked_hash(files['blend'])):
            return
        paths = {}
        for kind,(name, _) in MEDIA.items():
            p = inside(folder, name)
            if p.name != name or doc['files'][name] != checked_hash(p):
                return
            paths[kind] = p
        item['native'] = {k:int(doc[k]) for k in ('layers','bones','triangles','fileCount','procedural')}
        files.update(paths)
        item['media'].update({k:f'/media/{uid}/{k}?v={build}' for k in paths})
    except ERRORS:
        return
