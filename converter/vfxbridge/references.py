"""Resolve local reference frames by full AO -> skin path, never by an effect basename."""
import math
from pathlib import Path
import shutil
import sys
import tempfile
import uuid

from .common import BLENDER, SHAPER, STATE, blender, digest, dump, inside, load, run, works


def key(path):
    return str(path).replace(chr(92), '/').lower()


def old_skin(path):
    # Batch files often predate a workspace move. Do not open their absolute source paths.
    text = '/' + key(path).lstrip('/')
    return text.rpartition('/art2/')[2] if '/art2/' in text else ''


def quality(path):
    from PIL import Image, ImageStat
    with Image.open(path) as frame:
        img = frame.convert('L')
        img.thumbnail((192, 192))
        stats = ImageStat.Stat(img)
        clipped = sum(img.histogram()[250:]) / (img.width*img.height)
        if stats.stddev[0] < 1 or clipped > .86:
            return -1
        return (stats.stddev[0] + math.sqrt(stats.mean[0])) * (1-clipped)**2


def cache_images():
    from collections import defaultdict
    images = defaultdict(set)
    root = SHAPER/'glb/fx'
    for batch in sorted(root.glob('*/batch.json')):
        for row in load(batch):
            skin = old_skin(row.get('sm', ''))
            if not skin or not row.get('ok') or not row.get('image'):
                continue
            path = inside(root, SHAPER/row['image'])
            if path.suffix.lower() == '.png' and path.is_file():
                images[skin].add(path)
    return images


def render(ao, mesh, tmp):
    import fxrender
    out = tmp/'render'
    env = dict(BLENDER=str(BLENDER), FX_TEXCACHE=str(tmp/'textures'))
    if mesh:
        length, _ = fxrender.timeline_frames(mesh)
        frames = sorted({1, *[max(1, round(length*f)) for f in (.17, .38, .56, .79)]})
        cmd = [sys.executable, '-B', '-X', 'utf8', SHAPER/'fxrender.py', mesh, '--frames',
               ','.join(map(str, frames)), '--size', '640x360', '--out', out]
    else:
        # Discover the actual particle timeline first, even for an AO without geometry.
        import json
        cmd = [BLENDER, '-b', '--factory-startup', '--disable-autoexec', '--python-exit-code', 1,
               '-P', SHAPER/'fx_scene.py', '--', '--ao', ao, '--out', out, '--size', '480']
        run([*cmd, '--build-only'], tmp/'probe.log', cwd=SHAPER, env=env)
        entries = [json.loads(s[9:]) for s in (tmp/'probe.log').read_text('utf8',errors='replace').splitlines()
                   if s.startswith('HEADLESS ')]
        n = next(o['frames'] for o in entries if isinstance(o.get('frames'), int))
        frames = sorted({max(1, round(n*f)) for f in (.2, .4, .55, .7, .85)})
        cmd += ['--frames', ','.join(map(str, frames))]
    run(cmd, tmp/'render.log', cwd=SHAPER, env=env)
    return sorted((out/'frames').glob('frame_*.png'))


def sync(render_missing=False):
    from .common import require_gallery
    require_gallery()
    import browse
    from contextlib import closing
    sys.path.insert(0, str(SHAPER))
    import fx_effect_spec as spec
    import boss_tool
    art = SHAPER/'art2'
    if not (art/'metadata').is_dir():
        raise FileNotFoundError(art/'metadata')
    with closing(browse.open_catalog(browse.catalog.DB)) as db:
        paths = {r[0] for r in db.execute("SELECT path FROM effects WHERE ext = 'ao'")}
    links = {}
    for work in works().values():
        candidate = work.get('candidate', {})
        suffix = key(candidate.get('lookup', ''))
        if not suffix:
            continue
        matches = [p for p in paths if p.endswith('/'+suffix)]
        if len(matches) == 1:
            links.setdefault(matches[0], []).append(work['id'])
    folders = STATE/'references'
    build = folders/uuid.uuid4().hex[:12]
    build.mkdir(parents=True)
    images = cache_images()
    previous = load(folders/'index.json')['items'] if (folders/'index.json').is_file() else {}
    rows = {}
    found = 0
    for ao in sorted((art/'metadata').rglob('*.ao')):
        rel = key(ao.relative_to(art))
        if rel not in paths:
            continue
        found += 1
        parsed = spec.B.parse_ao(str(ao))
        skins = [key(s) for s in parsed.get('assets', []) if key(s).endswith('.sm')]
        if len(skins) > 1:
            continue
        skin = skins[0] if skins else None
        mesh = inside(art, skin) if skin else None
        if mesh and not mesh.is_file():
            continue
        boss = next((b for b in boss_tool.BOSS if '/'+b+'/' in rel), '')
        choices = sorted(images.get(skin, []))
        source = 'batch'
        with tempfile.TemporaryDirectory(dir=build) as scratch:
            prior = previous.get(rel, {})
            if not choices and prior.get('aoHash') == digest(ao) and prior.get('source') == 'sample':
                cached = inside(folders, prior['image'])
                if cached.is_file():
                    choices = [cached]
                    source = 'sample'
            if not choices and render_missing and rel in links and (mesh or parsed.get('particle_clips')):
                choices = render(ao, mesh, Path(scratch))
                source = 'sample'
            if not choices:
                continue
            score, frame = max((quality(p), p) for p in choices)
            if score < 0:
                continue
            dest = inside(build, rel+'.png')
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(frame, dest)
            rows[rel] = dict(image=dest.relative_to(folders).as_posix(), source=source, aoHash=digest(ao),
                             skin=skin, boss=boss, works=links.get(rel, []), review='candidate')
    if not rows:
        raise ValueError('没有通过检查的预览，保留已有索引')
    dump(folders/'index.json', dict(items=rows, matched=found, links=links))
    print('匹配 AO', found, '本地预览', len(rows), '已关联候选', [w for r in rows.values() for w in r['works']])
