"""Make relative, linked Blender previews for the successful smoke_roundtrips imports."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from converter.vfxbridge.common import blender, digest, dump, inside, load, run, works


def cover(folder):
    import bpy
    scene = bpy.context.scene
    if not scene.get('poe_assembly') or not scene.camera:
        raise ValueError('缺少预览相机或配方')
    if any(l.is_missing for l in bpy.data.libraries):
        raise ValueError('分层链接丢失')
    image = folder/'cover.png'
    if image.exists():
        raise FileExistsError(image)
    scene.render.resolution_x = 768
    scene.render.resolution_y = 432
    scene.render.resolution_percentage = 100
    scene.render.filepath = str(image)
    if 'FINISHED' not in bpy.ops.render.render(write_still=True) or not image.is_file():
        raise RuntimeError('预览渲染失败')
    dump(folder/'cover.json', dict(frame=scene.frame_current, fps=scene.render.fps, sha256=digest(image)))


def create(uid, src, dest):
    target = dest/uid
    run([sys.executable, '-B', '-X', 'utf8', ROOT/'bridge.py', 'assemble', '--input', src/uid/'first',
         '--out', target], dest/(uid+'.log'), timeout=5400)
    doc = load(target/'report.json')
    expected = load(src/uid/'report.json')['summary']
    if (not doc['ok'] or doc['scene']['vertices'] != expected['vertices'][0]
            or len(doc['layers']) != expected['assets'] or doc['scene']['triangles']*3 != expected['corners']):
        raise ValueError(f'{uid} 同步预览与回读统计不符')
    return doc['previewSha256']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--render', action='store_true', help='also render one PNG per preview')
    args = parser.parse_args()
    src, out = args.input.resolve(strict=True), args.out.resolve()
    data = load(src/'audit.json')
    ids = sorted(k for k,v in data['works'].items() if v['ok'])
    if (not ids or set(ids)-works().keys() or len(ids) != data['summary']['passed']
            or len(data['works']) != len(load(src/'sources.json'))):
        parser.error('需要运行完的 smoke_roundtrips 结果目录')
    out.mkdir(parents=True, exist_ok=False)
    rows = {}
    errors = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = {pool.submit(create, k, src, out): k for k in ids}
        for task in as_completed(jobs):
            uid = jobs[task]
            try:
                rows[uid] = dict(sha256=task.result())
            except Exception as exc:
                errors[uid] = str(exc)
            print('assemble', uid, 'FAIL' if uid in errors else 'OK', flush=True)
            dump(out/'previews.json', dict(works=rows, errors=errors))
    if args.render:
        for uid in ids:
            if uid not in rows:
                continue
            folder = inside(out,uid)
            try:
                blender(Path(__file__).resolve(), [folder], folder/'cover.log', folder/'preview.blend')
                rows[uid]['cover'] = load(folder/'cover.json')
            except Exception as exc:
                errors[uid] = str(exc)
            print('render', uid, 'FAIL' if uid in errors else 'OK', flush=True)
            dump(out/'previews.json', dict(works=rows, errors=errors))
    print(len(rows), 'previews,', len(errors), 'failures')
    return int(bool(errors))


if __name__ == '__main__':
    if 'bpy' in sys.modules and '--' in sys.argv:
        cover(Path(sys.argv[-1]))
    else:
        sys.exit(main())
