from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import uuid

from .settings import (ART, B2P, B2P_ROOT, BLENDER, CWD, FFMPEG, GALLERY, GALLERY_LOCAL,
                       LOCAL, OOZ, PIPELINE, ROOT, SCRIPTS, SHAPER, STATE, child_environment, require_gallery)


def load(path):
    return json.loads(Path(path).read_text('utf-8-sig'))


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name('.' + path.name + uuid.uuid4().hex + '.tmp')
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + chr(10), 'utf-8')
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def inside(root, rel):
    root = Path(root).resolve()
    path = (root / rel).resolve()
    if path == root or not path.is_relative_to(root):
        raise ValueError(f'路径超出目录 {root}: {rel}')
    return path


def works():
    require_gallery()
    from art.spells.ledger import read_score
    items = {}
    for work in [*load(ART / 'works.json')['works'], *read_score()]:
        uid = work['id']
        if not re.fullmatch('ART-[A-Z0-9_-]{2,60}', uid) or uid in items:
            raise ValueError(f'作品 ID 缺失或重复 {uid}')
        items[uid] = work
    return items


def _media_path(work, key, base):
    """Ledger paths always start at .local even with a separate output home."""
    folder = 'spells' if work.get('code') else 'vfx'
    relative = Path(work[key]).relative_to(Path('.local') / folder)
    return inside(base / folder, relative)


def workfile(work):
    """Prefer an explicit workspace copy, then the gallery's original source."""
    require_gallery()
    override = _media_path(work, 'blendFile', LOCAL)
    if override.is_file() or LOCAL == GALLERY_LOCAL:
        return override
    original = _media_path(work, 'blendFile', GALLERY_LOCAL)
    return original if original.is_file() else override


def workdir(work):
    return workfile(work).parent


def run(cmd, log, *, cwd=CWD, env=None, timeout=1800):
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open('wb') as out:
        child = {**os.environ, **child_environment(), 'PYTHONDONTWRITEBYTECODE': '1',
                 'PYTHONUTF8': '1', **(env or {})}
        proc = subprocess.run(list(map(str, cmd)), cwd=cwd, env=child, stdout=out,
                              stderr=subprocess.STDOUT, timeout=timeout)
    if proc.returncode:
        raise RuntimeError(f'{Path(cmd[0]).name} 退出码 {proc.returncode}，日志 {log}' + chr(10) +
                           log.read_text('utf-8', errors='replace')[-1400:])


def blender(script, args, log, blend=None):
    cmd = [BLENDER, '-b', '--factory-startup', '--disable-autoexec', '--python-exit-code', 1]
    if blend:
        cmd.append(blend)
    run([*cmd, '-P', script, '--', *args], log, timeout=5400)


def encode(pattern, first, count, fps, output, log):
    for i in range(first, first + count):
        if not Path(str(pattern) % i).is_file():
            raise FileNotFoundError(str(pattern) % i)
    run([FFMPEG, '-nostdin', '-v', 'error', '-framerate', fps, '-start_number', first,
         '-i', pattern, '-frames:v', count, '-an', '-c:v', 'libvpx-vp9', '-row-mt', 1,
         '-threads', 6, '-cpu-used', 4, '-crf', 21, '-b:v', 0, '-pix_fmt', 'yuv420p',
         '-g', fps, '-y', output], log)


def prepare(work):
    """Complete missing original media, preserving artist files."""
    if work.get('code'):
        raise ValueError('法术工程请先通过 art/spells 的生产流程生成。')
    src = inside(ART, ROOT / work['sourceFile'])
    if not src.is_file():
        raise FileNotFoundError(src)
    blend = workfile(work)
    dst = blend.parent
    target = _media_path(work, 'blendFile', LOCAL)
    base = LOCAL if blend == target else GALLERY_LOCAL
    video, cover = [inside(dst, _media_path(work, k, base)) for k in ('previewFile', 'coverFile')]
    frames = dst / 'frames'
    start, end = work['frames']
    if all(f.is_file() and f.stat().st_size for f in (blend, video, cover)):
        print(work['id'], '已有原作', flush=True)
        return
    if blend != target:
        raise ValueError(f'{dst} 的原作预览不完整。请将整套工程复制到 {target.parent} 后重试，或使用原图库输出目录。')
    dst.parent.mkdir(parents=True, exist_ok=True)
    logs = STATE / 'logs' / work['id']
    with tempfile.TemporaryDirectory(dir=dst.parent, prefix='prepare-') as tmp:
        stage = Path(tmp)
        seq = frames
        if frames.exists():
            settings = load(frames / 'settings.json')
            if not blend.is_file() or any(settings.get(k) != work[k] for k in ('id', 'version', 'seed')):
                raise ValueError(f'{dst} 现有帧与工程不一致，请单独复查')
        else:
            if any(p.exists() for p in (blend, video, cover)):
                raise ValueError(f'{dst} 已有独立工程或预览，不自动替换')
            blender(ART / 'render.py', [work['generator'], stage, '--frames', 'all'], logs/'original.log')
            seq = stage / 'frames'
        pic = seq / ('frame-%04d.png' % work['coverFrame'])
        if cover.exists() and digest(pic) != digest(cover):
            raise ValueError(f'{cover} 与封面帧不一致')
        if not video.exists():
            encode(seq/'frame-%04d.png', start, end-start+1, 24, stage/video.name, logs/'encode.log')
        if not cover.exists():
            shutil.copyfile(pic, stage/cover.name)
        dst.mkdir(exist_ok=True)
        for target in (frames, blend, cover, video):
            if (stage/target.name).exists():
                if target.exists():
                    raise FileExistsError(target)
                (stage/target.name).rename(target)
    print(work['id'], '原作预览已就绪', flush=True)
