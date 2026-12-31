"""Build clean public media copies from this project's approved render manifests."""
from collections import defaultdict
import argparse
from pathlib import Path
import hashlib
import json
import subprocess
import sys
from tempfile import TemporaryDirectory

from clean_media import clean_cover, clean_scene

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from art.spells.ledger import read_score

# Independent themed downloads. All members are selected by the score, never by scanning a user directory.
GROUPS = {
    '01-Projectiles': 'fireball chain nova missile orbfield sparknet channel',
    '02-Elements': 'rain strike front cyclone wave geyser',
    '03-Blasts': 'blast',
    '04-Auras': 'aura',
    '05-Wards': 'guard curse bond brand',
    '06-Summons': 'summon',
    '07-Devices': 'device',
    '08-Rituals': 'portal travel blade tendril offering banner runes',
}
FIELDS = {'blendFile': '.blend', 'coverFile': '.png', 'previewFile': '.webm'}


def entries():
    vfx = json.loads((ROOT/'art/vfx/works.json').read_text('utf-8'))['works']
    for w in vfx:
        yield '00-Studies', w
    for w in read_score():
        group, = [k for k, motions in GROUPS.items() if w['motion'] in motions.split()]
        yield group, w


def write_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + chr(10), 'utf-8')


def stage(target, blender):
    from PIL import Image
    from io import BytesIO
    import av
    import zstandard
    groups = defaultdict(list)
    seen = set()
    for group, w in entries():
        uid = w['id']
        if w['license'] != 'MIT' or not w['author'] or uid in seen:
            raise ValueError('Check rights and identifier: '+uid)
        seen.add(uid)
        rel = Path('public/art')
        if 'code' in w:
            rel /= 'spells/'+group
            folder = ROOT/'.local/spells'/w['code']
            receipt = json.loads((folder/'ready.json').read_text('utf-8'))
            if receipt['id'] != uid:
                raise ValueError('Receipt mismatch for '+uid)
        else:
            folder = ROOT/'.local/vfx'/(uid+'-'+w['generator'])
        (target/rel).mkdir(parents=True, exist_ok=True)
        item = w.copy()
        for field, suffix in FIELDS.items():
            path = (ROOT/w[field]).resolve()
            if path.parent != folder or path.suffix != suffix:
                raise ValueError('Unexpected source for '+uid)
            if suffix == '.blend' and 'code' not in w and 'candidate' not in w:
                # The earliest studies predate embedded credits and the final cover choices.
                with TemporaryDirectory() as tmp:
                    subprocess.run([blender, '-b', '--factory-startup', '--disable-autoexec',
                                    '--python-exit-code', '1', '-P', ROOT/'art/vfx/render.py', '--',
                                    w['generator'], tmp, '--frames', str(w['coverFrame'])], check=True)
                    data = (Path(tmp)/path.name).read_bytes()
                    frame = Path(tmp)/'frames'/('frame-%04d.png' % w['coverFrame'])
                    from PIL import ImageChops, ImageStat
                    diff = ImageChops.difference(Image.open(frame).convert('RGB'),
                                                 Image.open(folder/'cover.png').convert('RGB'))
                    error = max(ImageStat.Stat(diff).mean)
                    print('Cover error', uid, error, flush=True)
                    if error > 1:
                        raise ValueError('Cover does not match rebuilt study: '+uid)
            else:
                data = path.read_bytes()
            if 'code' in w and hashlib.sha256(data).hexdigest() != receipt['sha256'][path.name]:
                raise ValueError('Checksum mismatch: '+uid)
            if suffix == '.blend':
                data = clean_scene(data)
                with zstandard.ZstdDecompressor().stream_reader(data, read_across_frames=True) as stream:
                    decoded = stream.read().lower().replace(bytes([92]), b'/')
                if any(tag in decoded for tag in (b'/users/', b'.local/', b'/home/', b'xwechat')):
                    raise ValueError('Private path in '+uid)
            elif suffix == '.png':
                cleaned = clean_cover(data)
                if Image.open(BytesIO(data)).tobytes() != Image.open(BytesIO(cleaned)).tobytes():
                    raise ValueError('Pixel mismatch: '+uid)
                data = cleaned
            else:
                with av.open(BytesIO(data)) as film:
                    stream, = film.streams
                    if (stream.type, stream.codec_context.width, stream.codec_context.height, stream.average_rate) != ('video', 1280, 720, 24):
                        raise ValueError('Unexpected stream: '+uid)
                    if set(film.metadata | stream.metadata) - {'ENCODER', 'DURATION'}:
                        raise ValueError('Review video tags for '+uid)
            item[field] = (rel/(uid+suffix)).as_posix()
            (target/item[field]).write_bytes(data)
        groups[group].append(item)
        if len(seen) % 100 == 0:
            print('Prepared', len(seen), flush=True)
    for group, items in groups.items():
        parent = (target/items[0]['blendFile']).parent
        write_json(parent/'works.json', {'schemaVersion': 1, 'preview': {'fps': 24}, 'works': items})
        print(group, len(items))

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', type=Path, help='New directory for clean copies')
    parser.add_argument('blender', nargs='?', default='blender')
    args = parser.parse_args()
    target = args.target.resolve()
    if target == ROOT or (target/'public').exists():
        parser.error('Use a new staging directory, not the working tree or an existing media export')
    stage(target, args.blender)
