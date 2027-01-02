"""Verify published gallery builds, including every file in the downloadable ZIP.

Run without IDs to check every published work. Print JSON to a new report with
--report PATH. Requires the original projects and both native toolchains.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from converter.vfxbridge.bundles import portable_manifest
from converter.vfxbridge.common import STATE, load, works
from converter.vfxbridge.native import current, verify_work


def inspect(work):
    uid = work['id']
    folder = current(uid)
    verify_work(work)
    info = load(folder / 'ready.json')
    doc = load(folder / 'bundle/b2p-manifest.json')
    layers = load(folder / 'layers.json')
    expected = dict(build=folder.name, layers=len(layers), fileCount=doc['fileCount'],
                    bones=sum(row['bones'] for row in layers),
                    triangles=sum(row['triangles'] for row in layers))
    if any(info[key] != value for key, value in expected.items()):
        raise ValueError('发布统计和回读结果不符')
    with ZipFile(folder / 'native.zip') as archive:
        manifest = 'b2p-manifest.json'
        if json.loads(archive.read(manifest)) != portable_manifest(doc):
            raise ValueError('下载清单与本机构建不符')
        files = {'payload/' + row['path']: row for row in doc['files']}
        if sorted(archive.namelist()) != sorted([manifest, *files]):
            raise ValueError('ZIP 文件集不符')
        for path, row in files.items():
            digest = hashlib.sha256()
            with archive.open(path) as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(block)
            if digest.hexdigest() != row['sha256']:
                raise ValueError(f'ZIP 内容不符 {path}')
    if current(uid) != folder:
        raise ValueError('复检时发布批次已切换，请重试')
    return dict(id=uid, **expected, frames=info['frames'], fps=info['fps'],
                zipBytes=(folder / 'native.zip').stat().st_size)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ids', nargs='*')
    parser.add_argument('--report', type=Path, help='新建 JSON 报告，不覆盖已有文件')
    args = parser.parse_args()
    if args.report and args.report.exists():
        parser.error('报告已存在，请指定新路径')
    items = works()
    ids = sorted(set(args.ids) or {p.parent.name for p in (STATE / 'builds').glob('*/current.json')})
    if not ids:
        parser.error('未找到已发布的作品')
    rows, failed = [], {}
    for uid in ids:
        try:
            rows.append(inspect(items[uid]))
        except Exception as exc:
            failed[uid] = str(exc)
            print(uid, '复检失败', exc, file=sys.stderr, flush=True)
    totals = {key: sum(row[key] for row in rows)
              for key in ('layers', 'fileCount', 'bones', 'triangles', 'frames', 'zipBytes')}
    totals.update(verified=len(rows), failed=len(failed))
    print(json.dumps(totals))
    if args.report:
        with args.report.open('x', encoding='utf-8') as out:
            json.dump(dict(totals=totals, works=rows, failures=failed), out, ensure_ascii=False, indent=2)
    return int(bool(failed))


if __name__ == '__main__':
    raise SystemExit(main())
