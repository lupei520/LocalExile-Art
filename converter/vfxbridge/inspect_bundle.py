"""Read-only, streaming integrity checks for portable native and editing bundles."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import stat
import sys
from zipfile import BadZipFile, ZipFile
import zlib

from .bundles import resource_path
from .importer import _name, _relative

NATIVE = 'b2p-manifest.json'
PROJECT = 'project.json'
RECIPE = 'recipe.json'
PREVIEW = 'preview/preview.blend'
REPORT = 'preview/report.json'
PROJECT_FILES = {RECIPE, PREVIEW, REPORT, '使用说明.txt'}


def add_parser(sub):
    p = sub.add_parser('inspect', help='离线核对原生包或编辑工程包的清单、文件集和 SHA-256',
                       description='只用 Python 标准库检查文件完整性。原生引擎复检请用 verify。')
    p.add_argument('--input', type=Path, required=True, help='ZIP、解压目录、b2p-manifest.json 或 project.json')
    p.add_argument('--json', action='store_true', help='输出单个 JSON 对象，失败时退出码为 1')
    p.set_defaults(handler=execute)


def execute(args):
    try:
        result = inspect_bundle(args.input)
    except (ValueError, OSError) as exc:
        if args.json:
            print(json.dumps(dict(ok=False, error=str(exc)), ensure_ascii=False))
        else:
            print(f'完整性检查失败：{exc}', file=sys.stderr)
        raise SystemExit(1) from None
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        label = '原生包' if result['kind'] == 'native' else '编辑工程包'
        print(f"{label}完整性通过，{result['assets']} 项，{result['files']} 个文件，{result['bytes']} 字节。")


def _manifest(names):
    found = {NATIVE, PROJECT}.intersection(names)
    if len(found) != 1:
        raise ValueError(f'包根目录应有且仅有一份 {NATIVE} 或 {PROJECT}')
    return found.pop()


def _zip_files(archive):
    sizes, seen, dirs = {}, set(), set()
    for info in archive.infolist():
        raw = info.orig_filename
        name = resource_path(raw[:-1] if info.is_dir() else raw)
        mode = stat.S_IFMT(info.external_attr >> 16)
        if (raw != info.filename or name.casefold() in seen or info.flag_bits & 1
                or mode not in (0, stat.S_IFDIR if info.is_dir() else stat.S_IFREG)
                or info.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError(f'ZIP 包含重复、加密、链接或异常条目 {raw!r}')
        seen.add(name.casefold())
        if info.is_dir():
            if info.file_size:
                raise ValueError(f'ZIP 目录条目包含文件数据 {name}')
            dirs.add(name)
        else:
            sizes[name] = info.file_size
    files = {name.casefold() for name in sizes}
    parents = set()
    for name in sizes:
        parent = name.rpartition('/')[0]
        while parent and parent not in parents:
            if parent.casefold() in files:
                raise ValueError(f'ZIP 文件和目录重名 {parent}')
            parents.add(parent)
            parent = parent.rpartition('/')[0]
    if dirs - parents:
        raise ValueError(f'ZIP 包含无关目录 {min(dirs - parents)}')
    return sizes


def _directory_files(root):
    # Local native builds keep logs, work/ and native.zip alongside the payload.
    entries = list(root.iterdir())
    if _manifest(p.name for p in entries) == NATIVE:
        entries = [p for p in entries if p.name in (NATIVE, 'payload')]
    sizes, seen = {}, set()
    while entries:
        path = entries.pop()
        name = resource_path(path.relative_to(root).as_posix())
        metadata = path.lstat()
        if (name.casefold() in seen or stat.S_ISLNK(metadata.st_mode)
                or getattr(metadata, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError(f'目录包含重复条目或链接 {name}')
        seen.add(name.casefold())
        if stat.S_ISDIR(metadata.st_mode):
            entries.extend(path.iterdir())
        elif stat.S_ISREG(metadata.st_mode):
            sizes[name] = metadata.st_size
        else:
            raise ValueError(f'只支持普通文件 {name}')
    return sizes


def _json(data, name):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f'字段重复 {key!r}')
            result[key] = value
        return result

    try:
        doc = json.loads(data.decode('utf-8-sig'), object_pairs_hook=unique)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f'{name} JSON 无效，{exc}') from exc
    if not isinstance(doc, dict):
        raise ValueError(f'{name} 需要 JSON 对象')
    return doc


def _assets(doc):
    assets = doc.get('assets')
    if not isinstance(assets, list) or not assets:
        raise ValueError('资产列表为空或格式不正确')
    names = set()
    for row in assets:
        name = row.get('name') if isinstance(row, dict) else None
        if not isinstance(name, str) or _name(name) != name or name.casefold() in names:
            raise ValueError(f'资产名缺失、无效或重复 {name!r}')
        names.add(name.casefold())
    return assets


def _native_files(doc, sizes):
    if (doc.get('schema') != 'b2p.bundle/2' or doc.get('ok') is not True
            or not isinstance(doc.get('files'), list) or not doc['files']):
        raise ValueError('B2P 清单无效或构建未通过')
    hashes = {}
    for entry in doc['files']:
        if not isinstance(entry, dict):
            raise ValueError('B2P 清单的文件记录应为对象')
        name = 'payload/' + resource_path(entry.get('path'))
        if name in hashes or type(entry.get('bytes')) is not int or sizes.get(name) != entry['bytes']:
            raise ValueError(f'文件重复、缺失或大小不符 {name}')
        hashes[name] = entry.get('sha256')
    if (type(doc.get('fileCount')) is not int or doc['fileCount'] != len(hashes)
            or type(doc.get('totalBytes')) is not int or doc['totalBytes'] != sum(sizes[name] for name in hashes)):
        raise ValueError('原生清单的文件数量或总大小不符')
    return hashes


def _descriptor(data):
    # AO and SM use the same text formats accepted by importer._text on disk.
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode('utf-16')
    return data.decode('utf-16-le' if b'\0' in data[:32] else 'utf-8-sig')


def _native_assets(doc, hashes, descriptors):
    """Check descriptor links without invoking the native mesh decoder."""
    if not isinstance(doc.get('mod'), str) or not doc['mod'].strip():
        raise ValueError('原生清单缺少 mod')
    _name(doc['mod'])
    assets = _assets(doc)
    for row in assets:
        name, kind = row['name'], row.get('kind')
        if (kind not in ('static', 'glb-static', 'rigged', 'glb-rigged', 'auto-rig', 'effect')
                or any(not isinstance(row.get(k), str) or not row[k] for k in ('metaBase', 'artBase'))):
            raise ValueError(f'{name} 缺少有效的类型、metaBase 或 artBase')
        # Older importable manifests may omit per-asset verification and clip records.
        verification = row.get('verification')
        if 'verification' in row and (not isinstance(verification, dict) or verification.get('ok') is not True):
            raise ValueError(f'{name} 清单记录的构建未通过')
        if 'fps' in row and (type(row['fps']) is not int or not 1 <= row['fps'] <= 255):
            raise ValueError(f'{name} 的帧率无效')
        clips = row.get('animations', [])
        if (not isinstance(clips, list) or any(not isinstance(c, dict) or not isinstance(c.get('name'), str)
                                               or not c['name'].strip() for c in clips)
                or len({c['name'] for c in clips}) != len(clips)):
            raise ValueError(f'{name} 的动作列表无效')
        ao = 'payload/' + _relative(row['metaBase'] + '/' + name + '.ao')
        base = 'payload/' + _relative(row['artBase'] + '/' + name)
        mesh = base + ('.fmt' if kind in ('static', 'glb-static') else '.smd')
        if ao not in hashes or mesh not in hashes:
            raise ValueError(f'{name} 缺少原生文件 {ao if ao not in hashes else mesh}')
        refs = ['payload/' + _relative(ref) for ref in re.findall(
            r'"([^"\r\n]+\.(?:sm|smd|fmt|ast|amd))"', descriptors[ao], re.I)]
        for ref in refs:
            if ref not in hashes:
                raise ValueError(f'{ao} 引用的文件缺失 {ref}')
        meshes = [p for p in refs if p.lower().endswith(('.fmt', '.smd', '.sm'))]
        ast = [p for p in refs if p.lower().endswith('.ast')]
        if len(meshes) != 1 or len(ast) > 1 or sum(p.lower().endswith('.amd') for p in refs) > 1:
            raise ValueError(f'{ao} 中的网格、骨架或动作引用数无效')
        target = meshes[0]
        if target.lower().endswith('.smd') and target == mesh and base + '.sm' in descriptors:
            target = base + '.sm'
        if target.lower().endswith('.sm'):
            data = re.findall(r'(?:Skinned|Fixed)MeshData\s+"([^"\r\n]+\.(?:smd|fmt))"', descriptors[target], re.I)
            if len(data) != 1:
                raise ValueError(f'{target} 缺少唯一的网格数据路径')
            target = 'payload/' + _relative(data[0])
        if target != mesh:
            raise ValueError(f'{name} 的网格引用与清单不符 {target}')
        if mesh.endswith('.smd') and not ast and base + '.ast' not in hashes:
            raise ValueError(f'{name} 缺少骨架文件')
    return len(assets)


def _project_files(doc):
    if (doc.get('schema') != 'vfxbridge.project/1' or doc.get('recipe') != RECIPE
            or doc.get('preview') != PREVIEW or not isinstance(doc.get('files'), dict)
            or not PROJECT_FILES.issubset(doc['files'])):
        raise ValueError('工程清单、配方或预览入口无效')
    return {resource_path(name): sha for name, sha in doc['files'].items()}


def _project_layers(recipe, report, hashes):
    assets = _assets(recipe)
    if recipe.get('schemaVersion') != 2:
        raise ValueError('工程包需要 B2P v2 配方')
    layers = report.get('layers')
    action, playback = report.get('action'), report.get('playback')
    if (report.get('schema') != 'vfxbridge.assembly/1' or report.get('ok') is not True
            or report.get('requirePacked') is not True or report.get('preview') != 'preview.blend'
            or report.get('recipe') != '../recipe.json' or report.get('recipeSha256') != hashes[RECIPE]
            or report.get('previewSha256') != hashes[PREVIEW] or not isinstance(layers, list)
            or len(layers) != len(assets) or not isinstance(action, str) or not action.strip()
            or playback not in ('once', 'loop') or type(report.get('fps')) is not int or not 1 <= report['fps'] <= 255):
        raise ValueError('同步预览报告与工程包不一致')
    for row, layer in zip(assets, layers, strict=True):
        source = resource_path(row.get('source'))
        if (row.get('kind') != 'effect' or source not in hashes or '/' in source
                or source != row['name'] + '.blend'):
            raise ValueError(f'配方引用的分层工程缺失或无效 {source}')
        rig, animations = row.get('armature'), row.get('animations')
        if (not isinstance(layer, dict) or layer.get('source') != '../' + source
                or layer.get('name') != row['name'] or layer.get('sha256') != hashes[source]
                or not isinstance(rig, str) or not rig.strip() or layer.get('armature') != rig
                or type(row.get('fps')) is not int or row['fps'] != report['fps'] or row.get('actions') != [action]
                or not isinstance(animations, dict) or set(animations) != {action}
                or not isinstance(animations[action], dict) or animations[action].get('playback') != playback):
            raise ValueError(f'分层工程与同步预览报告不符 {source}')
    if set(hashes) != PROJECT_FILES | {row['source'] for row in assets}:
        raise ValueError('工程包包含未被配方引用的文件')
    return len(assets)


def _check_hash(name, expected, open_file):
    if not isinstance(expected, str) or not re.fullmatch('[0-9a-f]{64}', expected):
        raise ValueError(f'清单中的 SHA-256 无效 {name}')
    digest = hashlib.sha256()
    # Retain only text descriptors. Large meshes, textures and .blend files stay streamed.
    data = bytearray() if name in (RECIPE, REPORT) or name.lower().endswith(('.ao', '.sm')) else None
    with open_file(name) as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
            if data is not None:
                data.extend(chunk)
    if digest.hexdigest() != expected:
        raise ValueError(f'SHA-256 不符 {name}')
    return data


def _inspect(sizes, open_file):
    manifest = _manifest(sizes)
    sizes.pop(manifest)
    with open_file(manifest) as stream:
        doc = _json(stream.read(), manifest)
    if manifest == NATIVE:
        hashes = _native_files(doc, sizes)
    else:
        hashes = _project_files(doc)
    if hashes.keys() != sizes.keys():
        raise ValueError(f'清单与实际文件集不一致，请检查 {min(hashes.keys() ^ sizes.keys())}')
    metadata = {}
    for name, expected in hashes.items():
        if not sizes[name] and name.lower().endswith(('.blend', '.fmt', '.smd', '.ast')):
            raise ValueError(f'工程、网格或骨架文件为空 {name}')
        data = _check_hash(name, expected, open_file)
        if data is not None:
            metadata[name] = _json(data, name) if name in (RECIPE, REPORT) else _descriptor(data)
    if manifest == NATIVE:
        assets = _native_assets(doc, hashes, metadata)
    else:
        assets = _project_layers(metadata[RECIPE], metadata[REPORT], hashes)
    return dict(ok=True, kind='native' if manifest == NATIVE else 'project', assets=assets,
                files=len(hashes), bytes=sum(sizes.values()))


def inspect_archive(archive: ZipFile) -> dict:
    """Validate the open ZIP and leave its handle available to the caller."""
    return _inspect(_zip_files(archive), archive.open)


def inspect_bundle(path):
    """Check exactly the files covered by the manifest without extracting the ZIP."""
    path = Path(path).expanduser().absolute()
    if path.is_file() and path.name in (NATIVE, PROJECT):
        path = path.parent
    if path.is_dir():
        return _inspect(_directory_files(path), lambda name: (path / name).open('rb'))
    if not path.is_file():
        raise ValueError(f'找不到文件或目录 {path}')
    if path.suffix.lower() != '.zip':
        raise ValueError(f'请选择 ZIP、包目录、{NATIVE} 或 {PROJECT}')
    try:
        with ZipFile(path) as archive:
            return inspect_archive(archive)
    except (BadZipFile, RuntimeError, EOFError, zlib.error) as exc:
        raise ValueError(f'无法读取 ZIP 文件 {path.name}，{exc}') from exc
