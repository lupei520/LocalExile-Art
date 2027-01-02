"""Explicit re-use of archived NormalGlossAO maps in a fresh B2P build."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from .bundles import resource_path, validate_files
from .common import B2P, B2P_ROOT, PIPELINE, digest, dump, inside, load, run
from .importer import _text


def _unique(rows):
    result = {}
    seen = set()
    for row in rows:
        label = row.get('name')
        if not label or label.casefold() in seen:
            raise ValueError(f'复合贴图的资产或材质对应关系不唯一 {label!r}')
        seen.add(label.casefold())
        result[label] = row
    return result


def _checked_pair(edit, asset, mat, scratch):
    """Prove both archived files belong to the same LECE RGBA8 encoding."""
    pair = mat.get('normalGlossArchive') or {}
    if set(pair) != {'dds', 'header'}:
        raise ValueError(f'{mat["path"]} 缺少完整的 DDS 与 .dds.header 留档')
    source = resource_path(mat['NormalGlossAO_TEX'])
    path = resource_path(pair['dds']['path'])
    if (not source.lower().endswith('.dds') or not path.endswith('-NormalGlossAO_TEX.dds') or
            Path(path).parent != Path('work')/asset['name']):
        raise ValueError(f'复合贴图归档位置不符 {path}')
    originals = []
    for key, suffix in (('dds', ''), ('header', '.header')):
        row = pair[key]
        file = inside(edit, path + suffix)
        if (row['source'] != source + suffix or row['path'] != path + suffix or file != edit/(path + suffix)
                or not file.is_file() or file.stat().st_size != row['bytes'] or not row['bytes']
                or digest(file) != row['sha256'] or row['sha256'] != asset['inputs'].get(row['source'])):
            raise ValueError(f'复合贴图留档缺失、来源或 SHA-256 与报告不一致 {path + suffix}')
        originals.append(file)

    # The native verifier checks header presence. Re-encoding independently
    # confirms the dimensions, mip chain and header belong to this very image.
    from PIL import Image

    scratch.mkdir()
    png, probe = scratch/'probe.png', scratch/'probe.dds'
    with Image.open(originals[0]) as image:
        if image.format != 'DDS' or image.mode != 'RGBA' or all(lo == hi for lo, hi in image.getextrema()):
            raise ValueError(f'只可复用含非平面数据的 RGBA8 DDS {source}')
        image.save(png)
    run([PIPELINE, 'convert-dds', '--in', png, '--out', probe, '--format', 'rgba8'], scratch/'dds.log')
    if digest(probe) != pair['dds']['sha256'] or digest(probe.with_suffix('.dds.header')) != pair['header']['sha256']:
        raise ValueError(f'DDS 或头文件与 LECE RGBA8 编码不符，无法确认配对 {source}')
    return originals


def _matches(recipe, bundle, doc):
    """Join imported and rebuilt materials by name, binding and native path."""
    report = load(inside(recipe.parent, 'report.json'))
    if (report.get('schema') != 'vfxbridge.import/1' or report.get('ok') is not True
            or digest(recipe) != report.get('recipeSha256')):
        raise ValueError('需要导入时的原始配方及配套成功报告，配方摘要不匹配')
    imported = _unique(report['assets'])
    specs = _unique(load(recipe)['assets'])
    compiled = _unique(doc['assets'])
    if imported.keys() != compiled.keys() or specs.keys() != compiled.keys():
        raise ValueError('资产清单与导入报告或配方不一致')
    for asset in imported.values():
        archived = {m['path'] for m in asset['materials'] if 'normalGlossArchive' in m}
        for material in asset['scene']['materials']:
            if material.get('dataTextures') and material['path'] not in archived:
                raise ValueError(f'{material["path"]} 缺少复合贴图留档')
    if not any('normalGlossArchive' in m for a in imported.values() for m in a['materials']):
        raise ValueError('导入报告中没有可复用的 NormalGlossAO 归档')
    sys.path.insert(0, str(B2P))
    try:
        from b2p_verify import read_glb_json
    finally:
        sys.path.pop(0)
    seen = set()
    for name, original in imported.items():
        if not any('normalGlossArchive' in m for m in original['materials']):
            continue
        asset, spec = compiled[name], specs[name]
        blend = inside(recipe.parent, resource_path(spec['source']))
        if (original['blend'] != spec['source'] or blend != Path(asset['source']).resolve()
                or digest(blend) != asset['sourceSha256'] or original['kind'] != asset['kind']):
            raise ValueError(f'{name} 的导出来源与导入工程不符')
        glb = inside(bundle, resource_path(f'work/{name}/{name}.roundtrip.glb'))
        rebuilt = _unique(read_glb_json(glb)['materials'])
        scene = _unique(original['scene']['materials'])
        mats = _unique(original['materials'])
        counts = Counter((m.get('extras', {}).get('poe_material') or '').casefold() for m in rebuilt.values())
        previous = Counter((m.get('path') or '').casefold() for m in mats.values())
        for label, mat in mats.items():
            if 'normalGlossArchive' not in mat:
                continue
            before = scene.get(label, {})
            target = rebuilt.get(label, {}).get('extras', {}).get('poe_material')
            ref = resource_path(mat['path'])
            expected = resource_path(f'{asset["artBase"]}/textures/{Path(ref).name}')
            if (not ref.lower().endswith('.mat') or ref not in original['inputs'] or before.get('path') != ref
                    or before.get('dataTextures') != [mat.get('NormalGlossAO_TEX')]
                    or expected != target or target.casefold() in seen or counts[target.casefold()] != 1
                    or previous[ref.casefold()] != 1):
                raise ValueError(f'{name}/{label} 无法唯一匹配回读材质 {ref}')
            seen.add(target.casefold())
            yield original, mat, target


def _rebind(payload, ref, name, originals, pair):
    """Write a per-material texture so other users of the flat map stay untouched."""
    file = inside(payload, ref)
    data = json.loads(_text(file))
    params = [cp['parameters'][0] for group in data['graphinstances'] for cp in group['custom_parameters']
              if cp['name'] == 'NormalGlossAO_TEX' and cp.get('parameters')]
    old = (Path(ref).parent/f'{name}_flat-normal.dds').as_posix()
    refs = [t for t in data['textures'] if t['filename'] == old]
    if (len(params) != 1 or len(refs) != 1 or params[0].get('path') != old
            or params[0].get('srgb') is not False or params[0].get('format') != 'Uncompressed'
            or refs[0].get('format') != 'Uncompressed'):
        raise ValueError(f'{ref} 缺少唯一的原生非颜色平法线占位绑定')
    target = (Path(ref).parent/(Path(ref).stem + '_normal-gloss-ao.dds')).as_posix()
    for source, key, suffix in zip(originals, ('dds', 'header'), ('', '.header'), strict=True):
        dest = inside(payload, target + suffix)
        with source.open('rb') as src, dest.open('xb') as dst:
            shutil.copyfileobj(src, dst)
        if digest(dest) != pair[key]['sha256']:
            raise ValueError(f'回填中原件发生变化 {source.name}')
    refs[0]['filename'] = params[0]['path'] = target
    file.write_bytes(json.dumps(data, separators=(',', ':')).encode('utf-16-le'))
    return old, target


def _verify(stage, bundle, doc, restored):
    """Check the final native bindings, including meshes with shared texture directories."""
    payload = stage/'payload'
    files = [dict(path=f.relative_to(payload).as_posix(), bytes=f.stat().st_size, sha256=digest(f))
             for f in sorted(payload.rglob('*')) if f.is_file()]
    doc.update(files=files, fileCount=len(files), totalBytes=sum(f['bytes'] for f in files),
               normalGlossRestored=restored)
    manifest = stage/'b2p-manifest.json'
    dump(manifest, doc)
    validate_files(stage)
    report = inside(bundle, 'work/normal-maps-verify.json')
    run([sys.executable, '-B', '-X', 'utf8', B2P/'b2p.py', 'verify', '--manifest', manifest,
         '--pipeline', PIPELINE, '--work-dir', stage/'verify', '--json-out', report],
        inside(bundle, 'work/normal-maps-verify.log'), cwd=B2P_ROOT, timeout=5400)
    result = load(report)
    if result.get('ok') is not True:
        raise ValueError(f'复合贴图原生复检失败 {report}')
    verified = _unique(result['assets'])
    if verified.keys() != {a['name'] for a in doc['assets']} or any(a['ok'] is not True for a in verified.values()):
        raise ValueError(f'原生复检未覆盖全部资产 {report}')
    for row in restored:
        mats = verified[row['asset']]['diagnostics']['materials']
        matches = [m for m in mats if m['path'] == row['material'] and row['texture'] in m['textures']]
        if len(matches) != 1:
            raise ValueError(f'原生复检未确认材质绑定 {row["material"]}')
    validate_files(stage)


def restore_maps(recipe_path: Path, bundle: Path) -> dict:
    """Opt-in restoration before ZIP creation. A failed request leaves no valid bundle."""
    recipe = Path(recipe_path).resolve(strict=True)
    bundle = Path(bundle).resolve(strict=True)
    manifest = inside(bundle, 'b2p-manifest.json')
    payload = inside(bundle, 'payload')
    if (recipe.is_relative_to(bundle) or manifest != bundle/'b2p-manifest.json' or payload != bundle/'payload'
            or (bundle/'native.zip').exists()):
        raise ValueError('复合贴图仅可在独立的新导出目录中、封装 ZIP 前恢复')
    doc = validate_files(bundle)
    # Invalidate the fresh flat-normal build before any further work. Only a
    # staged bundle with verified native bindings may replace that manifest.
    failed = dict(doc, ok=False, normalGlossError='复合贴图回填尚未完成')
    dump(manifest, failed)
    try:
        matches = list(_matches(recipe, bundle, doc))
        with TemporaryDirectory(dir=bundle, prefix='restore-') as tmp:
            stage = inside(bundle, tmp)
            candidate = stage/'payload'
            for row in doc['files']:
                rel = row['path']
                dest = inside(candidate, rel)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(inside(payload, rel), dest)
                if digest(dest) != row['sha256']:
                    raise ValueError(f'复制时原生文件已变化 {rel}')
            restored, placeholders = [], set()
            for index, (asset, mat, ref) in enumerate(matches):
                originals = _checked_pair(recipe.parent, asset, mat, stage/f'pair-{index}')
                pair = mat['normalGlossArchive']
                old, target = _rebind(candidate, ref, asset['name'], originals, pair)
                placeholders.add(old)
                restored.append(dict(asset=asset['name'], material=ref, texture=target,
                                     sha256=pair['dds']['sha256'], headerSha256=pair['header']['sha256']))
            # Keep a flat map if even one material still refers to it.
            for file in candidate.rglob('*.mat'):
                material = json.loads(_text(file))
                placeholders.difference_update(t['filename'] for t in material['textures'])
            for ref in placeholders:
                inside(candidate, ref).unlink()
                inside(candidate, ref + '.header').unlink()
            _verify(stage, bundle, doc, restored)
            # Swap only the fresh output. No files under the import workspace
            # are opened for writing, even if the native build fails.
            backup = stage/'flat-build'
            payload.rename(backup)
            try:
                candidate.rename(payload)
                dump(manifest, doc)
                validate_files(bundle)
            except BaseException:
                if payload.exists():
                    payload.rename(candidate)
                backup.rename(payload)
                raise
    except Exception as exc:
        failed['normalGlossError'] = str(exc)
        dump(manifest, failed)
        raise
    print('复合贴图已回填并完成原生复检', len(restored), '项', flush=True)
    return doc
