"""Read, verify and publish portable B2P bundles."""
import json
from pathlib import Path, PureWindowsPath
import re
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

from .common import B2P, B2P_ROOT, PIPELINE, digest, inside, load, run


def resource_path(ref):
    """Require one unambiguous, portable path for each resource on disk and in ZIPs."""
    if not isinstance(ref, str):
        raise ValueError('资源路径必须是文本')
    path = PureWindowsPath(ref)
    if (path.anchor or not path.parts or ref != path.as_posix()
            or any(p in ('..', '.') or p.endswith((' ', '.')) or re.search(r'[<>:"|?*\x00-\x1f]', p)
                   or re.fullmatch(r'(?:CON|NUL|PRN|AUX|COM\d|LPT\d)(?:\..*)?', p, re.I)
                   for p in path.parts)):
        raise ValueError(f'资源路径无效 {ref!r}')
    return ref


def validate_files(folder):
    folder = Path(folder).resolve()
    doc = load(inside(folder, 'b2p-manifest.json'))
    if (not isinstance(doc, dict) or doc.get('schema') != 'b2p.bundle/2' or doc.get('ok') is not True
            or not isinstance(doc.get('assets'), list) or not doc['assets'] or not isinstance(doc.get('files'), list)):
        raise ValueError('B2P 清单无效或构建未通过')
    payload = inside(folder, 'payload')
    wanted, total = set(), 0
    for row in doc['files']:
        ref = resource_path(row['path'])
        path = inside(payload, ref)
        if (ref.casefold() in wanted or path.relative_to(payload).as_posix().casefold() != ref.casefold()
                or not path.is_file() or type(row['bytes']) is not int or path.stat().st_size != row['bytes']
                or digest(path) != row['sha256']):
            raise ValueError(f'文件缺失、重复或已变化 {ref}')
        wanted.add(ref.casefold())
        total += row['bytes']
    actual = [p.relative_to(payload).as_posix().casefold() for p in payload.rglob('*') if p.is_file()]
    if (not actual or wanted != set(actual) or doc.get('fileCount') != len(wanted) or len(actual) != len(wanted)
            or doc.get('totalBytes', total) != total):
        raise ValueError('payload 的文件集或总大小与清单不一致')
    return doc


def portable_manifest(doc):
    # B2P uses the absolute recipe path as the title if the artist supplied no name.
    export = {k: doc[k] for k in ('schema', 'generator', 'createdUtc', 'mod', 'ok', 'files', 'fileCount', 'totalBytes')}
    label = str(doc.get('name') or doc['mod'])
    export['name'] = doc['mod'] if re.search(r'[:/\\]', label) else label
    export['assets'] = []
    for row in doc['assets']:
        if row['verification'].get('ok') is not True:
            raise ValueError(f'未通过校验 {row["name"]}')
        item = {k: row[k] for k in ('name', 'kind', 'fps', 'artBase', 'metaBase', 'animations')}
        # Warnings may mention local work directories. Their full text stays in the build log.
        item['warnings'] = [w for w in row.get('warnings', []) if not re.search(r'[/\\:]', w)]
        item['verification'] = {'ok': True, 'errors': [], 'warnings': []}
        export['assets'].append(item)
    return export


def write_package(bundle, dest, doc):
    """Serialize only the verified payload and a minimal manifest, publish on success."""
    export = portable_manifest(doc)
    if dest.exists():
        raise FileExistsError(dest)
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        path = Path(temp)/'native.zip'
        with ZipFile(path, 'x', ZIP_DEFLATED) as z:
            z.writestr('b2p-manifest.json', json.dumps(export, ensure_ascii=False, indent=2))
            for row in doc['files']:
                ref = resource_path(row['path'])
                z.write(inside(bundle/'payload', ref), 'payload/'+ref)
        with ZipFile(path) as z:
            if z.testzip() is not None:
                raise ValueError('原生 ZIP 写入校验失败')
        path.rename(dest)


def verify_bundle(path):
    """Run native checks against the submitted payload in a fresh scratch directory."""
    from .importer import _unpack, inputs
    path = path.expanduser().resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix='vfx-verify-') as temp:
        stage = Path(temp)
        if path.is_file() and path.suffix.lower() == '.zip':
            folder = stage/'unpacked'
            folder.mkdir()
            _unpack(path, folder)
        elif path.is_dir():
            folder = path
        elif path.name.lower() == 'b2p-manifest.json':
            folder = path.parent
        else:
            raise ValueError('复检请选择 ZIP、B2P 目录或 b2p-manifest.json')
        _, _, assets = inputs(folder)
        manifest = folder/'b2p-manifest.json'
        run([sys.executable, '-B', '-X', 'utf8', B2P/'b2p.py', 'verify', '--manifest', manifest,
             '--pipeline', PIPELINE, '--work-dir', stage/'check'], stage/'verify.log', cwd=B2P_ROOT, timeout=5400)
        print('原生包复检通过', path, len(assets), '项', load(manifest)['fileCount'], '份文件', flush=True)
