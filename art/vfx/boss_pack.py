"""Build the licensed boss studies using Blender and/or local FFmpeg, with no game files."""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
LOCAL = ROOT / '.local' / 'vfx'
PUBLIC = ROOT / 'public' / 'art'
COMMON = ['common.py', 'render.py', 'boss_pack.py', 'verify_bosses.py', 'BOSSES.md', 'player.html',
          'bosses/actions.py', 'bosses/brushes.py', 'bosses/elements.py']
SUFFIX = {'blendFile': '.blend', 'coverFile': '.png', 'previewFile': '.webm'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def manifest():
    doc = json.loads((HERE / 'works.json').read_text('utf-8'))
    # This specific edition has a fixed licence scope, independent of future submissions.
    edition = {f'ART-VFX-{i:03}' for i in range(5, 24)}
    doc['works'] = [w for w in doc['works'] if w.get('id') in edition]
    seen = set()
    for w in doc['works']:
        uid, name = w['id'], w['generator']
        require(uid not in seen and uid.startswith('ART-VFX-') and uid[8:].isdigit(), uid)
        seen.add(uid)
        require(w['author'] and w['license'] == 'MIT' and w['sourceLicense'] == 'MIT', f'Check rights for {uid}')
        require(name.isidentifier() and w['sourceFile'] == f'art/vfx/bosses/{name}.py', uid)
        require(w['frames'][0] == 1 and w['coverFrame'] in range(1, w['frames'][1]+1), uid)
        points = w['stageStarts']
        require(points[0] == 1 and points[-1] <= w['frames'][1] and points == sorted(set(points)), uid)
        require(len(points) == len(w['stages']) == len(w['markers']), uid)
    require(seen == edition, f'Missing licensed works: {sorted(edition-seen)}')
    return doc


def workdir(w):
    return LOCAL / (w['id'] + '-' + w['generator'])


def run(*args):
    subprocess.run(args, check=True, cwd=ROOT)


def verify_video(video, frames):
    cmd = ['ffprobe', '-v', 'error', '-count_frames', '-show_streams', '-show_format', '-of', 'json', video]
    meta = json.loads(subprocess.check_output(cmd))
    streams = meta['streams']
    require(len(streams) == 1, f'{video} must have a single video stream, no sound')
    track = streams[0]
    require((track['codec_name'], track['width'], track['height'], track['r_frame_rate']) ==
            ('vp9', 1280, 720, '24/1'), f'Wrong video format in {video}')
    require(int(track['nb_read_frames']) == frames and
            abs(float(meta['format']['duration']) - frames / 24) < .003, f'Incomplete video {video}')


def encode(w):
    path = workdir(w)
    frames = path / 'frames'
    count = w['frames'][1]
    settings = json.loads((frames / 'settings.json').read_text('utf-8'))
    require(settings == dict(id=w['id'], version=w['version'], seed=w['seed'], energy=1),
            f'Use neutral energy and the manifest seed for {w["id"]}')
    require(all((frames / f'frame-{f:04}.png').is_file() for f in range(1, count+1)),
            f'Incomplete frame sequence in {frames}')
    require((path / (w['generator']+'.blend')).is_file(), f'Missing .blend in {path}')
    # Replace the previous preview only after a complete decode and frame count.
    with tempfile.TemporaryDirectory(dir=path) as temp:
        video = Path(temp) / 'preview.webm'
        cover = Path(temp) / 'cover.png'
        run('ffmpeg', '-v', 'error', '-nostdin', '-framerate', '24', '-start_number', '1', '-i',
            frames / 'frame-%04d.png', '-frames:v', str(count), '-an', '-map_metadata', '-1',
            '-vf', 'scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p',
            '-color_primaries', 'bt709', '-colorspace', 'bt709', '-color_trc', 'bt709',
            '-c:v', 'libvpx-vp9', '-threads', '6', '-row-mt', '1', '-tile-columns', '1',
            '-crf', '19', '-b:v', '0', '-g', '24', '-deadline', 'good', '-cpu-used', '3', video)
        verify_video(video, count)
        shutil.copyfile(frames / f'frame-{w["coverFrame"]:04}.png', cover)
        os.replace(video, path / video.name)
        os.replace(cover, path / cover.name)
    print(f'{w["id"]}  {count} frames  VP9  24 fps  cover {w["coverFrame"]}', flush=True)


def stage(w):
    """Stage only the three documented files. Do not recurse through a private directory."""
    src = workdir(w)
    for field, suffix in SUFFIX.items():
        basename = {'blendFile': w['generator']+'.blend', 'coverFile': 'cover.png',
                    'previewFile': 'preview.webm'}[field]
        source = src / basename
        target = PUBLIC / (w['id'] + suffix)
        require(source.is_file() and source.stat().st_size, f'Missing {source}')
        if field == 'previewFile':
            verify_video(source, w['frames'][1])
        if field == 'coverFile':
            frame = src / 'frames' / f'frame-{w["coverFrame"]:04}.png'
            require(frame.read_bytes() == source.read_bytes(), f'Cover mismatch for {w["id"]}')
        if not target.exists() or source.read_bytes() != target.read_bytes():
            temp = target.with_suffix(suffix+'.part')
            shutil.copyfile(source, temp)
            os.replace(temp, target)
        w[field] = target.relative_to(ROOT).as_posix()


def populate(doc):
    PUBLIC.mkdir(exist_ok=True, parents=True)
    staged = deepcopy(doc)
    for w in staged['works']:
        stage(w)
    path = PUBLIC / 'works.json'
    current = json.loads(path.read_text('utf-8')) if path.exists() else deepcopy(staged)
    ids = {w['id'] for w in staged['works']}
    current['works'] = [w for w in current['works'] if w['id'] not in ids] + staged['works']
    path.write_text(json.dumps(current, ensure_ascii=False, indent=2)+'\n', 'utf-8')
    template = (HERE / 'player.html').read_text('utf-8')
    payload = json.dumps(staged['works'], ensure_ascii=False).replace('<', r'\u003c')
    (PUBLIC / 'bosses.html').write_text(template.replace('/*WORKS*/[]', payload), 'utf-8')
    return staged


def bundle(staged, dest):
    files = {'LICENSE': (ROOT / 'LICENSE').read_bytes(),
             'README.md': (HERE / 'BOSSES.md').read_bytes().replace(b'../../LICENSE', b'LICENSE'),
             'public/art/bosses.html': (PUBLIC / 'bosses.html').read_bytes()}
    for name in COMMON:
        files['art/vfx/'+name] = (HERE / name).read_bytes()
    for w in staged['works']:
        for field in ['sourceFile', *SUFFIX]:
            files[w[field]] = (ROOT / w[field]).read_bytes()
    for subdir in ['art/vfx', 'public/art']:
        files[subdir+'/works.json'] = (json.dumps(staged, ensure_ascii=False, indent=2)+'\n').encode()
    files['SHA256SUMS'] = ''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n'
                                 for name, data in sorted(files.items())).encode()
    dest = dest.resolve()
    dest.parent.mkdir(exist_ok=True, parents=True)
    temp = dest.with_suffix('.zip.part')
    with zipfile.ZipFile(temp, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=4) as archive:
        for name, data in sorted(files.items()):
            archive.writestr(name, data)
    with zipfile.ZipFile(temp) as archive:
        require(archive.testzip() is None, 'Damaged archive')
    os.replace(temp, dest)
    print(f'{dest}  {len(files)} files  {dest.stat().st_size:,} bytes')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--blender', help='Render from scratch with this Blender executable')
    parser.add_argument('--only', nargs='+', help='Limit rendering/encoding to named generators')
    parser.add_argument('--force', action='store_true', help='Re-render all selected frames')
    parser.add_argument('--encode', action='store_true', help='Encode selected works from full PNG sequences')
    parser.add_argument('--pack', type=Path, help='Stage the complete licensed set and write its portable ZIP')
    args = parser.parse_args()
    doc = manifest()
    if not (args.blender or args.encode or args.pack):
        parser.error('Choose --blender, --encode and/or --pack')
    if args.only and not set(args.only) <= {w['generator'] for w in doc['works']}:
        parser.error('Unknown work in --only')
    if args.pack and args.pack.suffix.lower() != '.zip':
        parser.error('--pack should name a .zip file')
    for w in doc['works']:
        if args.only and w['generator'] not in args.only:
            continue
        if args.blender:
            run(args.blender, '-b', '--factory-startup', '--python-exit-code', '1', '-P', HERE/'render.py',
                '--', w['generator'], workdir(w), '--frames', 'all', *(['--force'] if args.force else []))
        if args.encode:
            encode(w)
    if args.pack:
        bundle(populate(doc), args.pack)


if __name__ == '__main__':
    main()
