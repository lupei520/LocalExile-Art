"""Full native → editable → native → editable stress test for published local works.

Use --out a new directory. Requires Blender, native pipeline and the B2P compiler.
Reports and all editable projects stay on the selected disk, not in the gallery.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from converter.vfxbridge.common import STATE, digest, dump, load, run, works
from converter.vfxbridge.native import current


def inspect(uid, folder, out):
    source = folder/'native.zip'
    sha = digest(source)
    target = out/uid
    log = out/f'{uid}.log'
    try:
        run([sys.executable, '-B', '-X', 'utf8', ROOT/'bridge.py', 'roundtrip',
             '--input', source, '--out', target], log, timeout=14400)
        if digest(source) != sha or current(uid) != folder:
            raise ValueError('检查期间发布批次变化')
        doc = load(target/'report.json')
        if not doc.get('ok') or doc['operation'] != 'roundtrip':
            raise ValueError('缺少完整往返结果')
        return dict(ok=True, build=folder.name, zipSha256=sha, **doc['summary'])
    except Exception as exc:
        return dict(ok=False, build=folder.name, zipSha256=sha, error=str(exc)[-500:])


def summary(rows):
    passed = [r for r in rows.values() if r['ok']]
    counts = {k: sum(r[k] for r in passed) for k in ('assets','corners','splits','joins','materialChanges','samples')}
    counts['vertices'] = [sum(r['vertices'][i] for r in passed) for i in (0, 1)]
    for k in ('maxCornerErrors','maxMotionErrors'):
        counts[k] = {field: max(r[k][field] for r in passed) for field in passed[0][k]} if passed else {}
    return dict(checked=len(rows), passed=len(passed), failed=[k for k,r in rows.items() if not r['ok']], **counts)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('ids', nargs='*')
    p.add_argument('--out', required=True, type=Path)
    p.add_argument('--jobs', choices=(1, 2), type=int, default=1)
    args = p.parse_args()
    ids = set(args.ids) or {path.parent.name for path in (STATE/'builds').glob('*/current.json')}
    if not ids or ids - works().keys():
        p.error('请选择已有原生包的作品编号')
    folders = {uid: current(uid) for uid in sorted(ids)}
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    dump(out/'sources.json', {k: v.name for k, v in folders.items()})
    ordered = sorted(folders, key=lambda uid: (folders[uid]/'native.zip').stat().st_size, reverse=True)
    rows = {}
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = {pool.submit(inspect, uid, folders[uid], out): uid for uid in ordered}
        for task in as_completed(futures):
            uid = futures[task]
            try:
                rows[uid] = task.result()
            except Exception as exc:
                rows[uid] = dict(ok=False, error=str(exc))
            print(f'{len(rows)}/{len(ids)}', uid, 'OK' if rows[uid]['ok'] else 'FAILED', flush=True)
            dump(out/'audit.json', dict(summary=summary(rows), works=rows))
    stats = summary(rows)
    print(stats)
    return int(bool(stats['failed']))


if __name__ == '__main__':
    sys.exit(main())
