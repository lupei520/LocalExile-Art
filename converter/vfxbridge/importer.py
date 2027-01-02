"""Import unpacked, local native art. The only GLBs used are freshly exported."""
from __future__ import annotations

import json
import math
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat
import tempfile
from zipfile import ZipFile

from . import reader
from .bundles import resource_path, validate_files
from .color_maps import alpha_settings, recover_bc1
from .common import OOZ, PIPELINE, SCRIPTS, blender, digest, dump, inside, load, run


def add_parser(sub):
    p = sub.add_parser('import', help='离线导入自有原生资产到可编辑的 Blender 工程')
    p.add_argument('--input', type=Path, required=True, help='图库 native.zip、B2P 目录、清单或 .ao/.sm/.smd/.fmt')
    p.add_argument('--root', type=Path, help='含 Art 和 Metadata 的资源根目录，默认沿输入路径推断')
    p.add_argument('--out', type=Path, required=True, help='必须是新目录，生成 .blend、recipe.json 和 report.json')
    p.add_argument('--ooz', type=Path, help='本机 Oodle worker；覆盖 EXILE_OOZ，可解码 Selkie/Leviathan 动画')
    p.add_argument('--particles',action='store_true',help='将 AO 默认动作的 PET 烘焙为可播放的本地预览，并保留原始网格粒子')
    p.add_argument('--action',help='选择原生动作及其 PET 事件；默认使用 AO 中指定的动作')
    p.add_argument('--preview-seconds',type=float,help='显式烘焙循环动作的秒数（最多 60 秒，仅适用于全为无限 PET 的预览）')
    p.add_argument('--terrain-plane',type=float,help='显式使用平面地形的原生 Z 高度预览材质；不代表已导入源高度图')
    p.set_defaults(handler=import_native)


def _text(path):
    raw = path.read_bytes()
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        return raw.decode('utf-16')
    return raw.decode('utf-16-le' if b'\x00' in raw[:32] else 'utf-8-sig')


def _relative(ref):
    return resource_path(PureWindowsPath(ref).as_posix())


def _file(root, ref):
    path = inside(root, _relative(ref))
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def _name(value):
    name = re.sub('[^a-zA-Z0-9_]+', '_', value)
    if not name or re.fullmatch(r'(CON|PRN|AUX|NUL|COM\d|LPT\d)', name, re.I):
        raise ValueError(f'无效资产名 {value!r}')
    return name


def _resolve(root, src, asset=None):
    """Resolve descriptor references before handing anything to AssetPipeline."""
    src = inside(root, src.resolve())
    if not src.is_file():
        raise FileNotFoundError(src)
    strict = asset is not None
    asset = asset or {}
    mesh = src
    ast = amd = sm = None
    missing = []
    runtime = {}
    if src.suffix.lower() == '.ao':
        source_text = _text(src)
        defaults = re.findall(r'\bdefault_animation\s*=\s*"([^"\r\n]+)"', source_text)
        if len(defaults) > 1:
            raise ValueError(f'{src.name} 包含多个默认动作')
        runtime = dict(defaultAnimation=defaults[0] if defaults else None, sourceAO=source_text,
                       particles=sorted(set(re.findall(r'"([^"\r\n]+\.(?:pet|trl))"', source_text, re.I))),
                       renderPassMaterials=sorted(set(re.findall(r'"([^"\r\n]+\.mat)"', source_text, re.I))))
        refs = [inside(root, _relative(r)) for r in re.findall(r'"([^"\r\n]+\.(?:sm|smd|fmt|ast|amd))"', source_text, re.I)]
        for ref in refs:
            if not ref.is_file():
                if strict or ref.suffix.lower() not in ('.ast', '.amd'):
                    raise FileNotFoundError(ref)
                missing.append(ref.relative_to(root).as_posix())
        meshes = [p for p in refs if p.suffix.lower() in ('.sm', '.smd', '.fmt')]
        if len(meshes)>1 or (not meshes and not (runtime['particles'] and any(p.suffix.lower()=='.ast' for p in refs))):
            raise ValueError(f'{src.name} 需包含一个独立网格，找到 {len(meshes)} 个，请逐个指定 .sm 或 .fmt')
        mesh = meshes[0] if meshes else None
        for ext in ('.ast', '.amd'):
            if sum(p.suffix.lower() == ext for p in refs) > 1:
                raise ValueError(f'{src.name} 引用了多个 {ext}')
        ast = next((p for p in refs if p.suffix.lower() == '.ast'), None)
        amd = next((p for p in refs if p.suffix.lower() == '.amd'), None)
    if mesh and mesh.suffix.lower() == '.sm':
        sm = mesh
    elif mesh and mesh.suffix.lower() == '.smd' and mesh.with_suffix('.sm').is_file():
        sm = inside(root, mesh.with_suffix('.sm'))
    if sm:
        data = _text(sm)
        matches = re.findall(r'(?:Skinned|Fixed)MeshData\s+"([^"\r\n]+\.(?:smd|fmt))"', data, re.I)
        if len(matches) != 1:
            raise ValueError(f'{sm.name} 缺少唯一的网格数据路径')
        primary = _file(root, matches[0])
        if mesh != sm and primary != mesh:
            raise ValueError(f'{sm.name} 引用的网格与输入不符')
        mesh = primary
    if mesh and mesh.suffix.lower() not in ('.smd', '.fmt'):
        raise ValueError(f'仅支持原生 .ao/.sm/.smd/.fmt，收到 {src.name}')
    if mesh and mesh.suffix.lower() == '.smd':
        # An explicit missing AO dependency must not be silently substituted with
        # a same-stem skeleton or event file from another asset.
        if not ast and mesh.with_suffix('.ast').is_file():
            ast = inside(root, mesh.with_suffix('.ast'))
        if not amd and mesh.with_suffix('.amd').is_file():
            amd = inside(root, mesh.with_suffix('.amd'))
    if ast and not ast.is_file():
        ast = None
    if amd and not amd.is_file():
        amd = None
    is_fx = asset.get('kind') == 'effect' or 'effects' in [s.lower() for s in src.relative_to(root).parts]
    if not asset and ast and src.suffix.lower() in ('.sm', '.smd'):
        # Detect the matching B2P effect descriptor without scanning outside this asset root.
        parts = mesh.relative_to(root).parts
        folders = [Path('Metadata/Effects')]
        if len(parts) >= 5 and parts[2].lower() == 'mods':
            folders.append(Path('Metadata/Effects/Mods')/parts[3])
        for folder in folders:
            ao = inside(root, folder/(mesh.stem + '.ao'))
            if ao.is_file():
                refs = re.findall(r'"([^"\r\n]+\.(?:sm|smd))"', _text(ao), re.I)
                if any(inside(root, _relative(r)) in (mesh, sm) for r in refs):
                    is_fx = True
                    break
    kind = ('effect' if is_fx else 'rigged') if ast else 'static'
    name = _name(asset.get('name', src.stem))
    settings = {k: _relative(asset[k]) for k in ('artBase', 'metaBase') if asset.get(k)}
    if asset:
        suffix = '.fmt' if asset['kind'] in ('static', 'glb-static') else '.smd'
        if name != asset['name'] or mesh != _file(root, settings['artBase'] + '/' + name + suffix):
            raise ValueError(f'清单与原生网格不一致 {name}')
        if suffix == '.smd' and not ast:
            raise ValueError(f'清单缺少骨架 {name}')
    return dict(name=name, kind=kind, mesh=mesh, sm=sm, ast=ast, amd=amd, src=src, strict=strict, missing=missing,
                settings=settings, fps=asset.get('fps'), clips=asset.get('animations') or [], runtime=runtime)


def inputs(src, root=None):
    src = src.expanduser().resolve(strict=True)
    root = root.expanduser().resolve(strict=True) if root else None
    if src.is_dir():
        src = src/'b2p-manifest.json'
    if src.name.lower() == 'b2p-manifest.json':
        payload = inside(src.parent, 'payload')
        if root and root != payload:
            raise ValueError(f'B2P 的资源根必须是 {payload}')
        doc = validate_files(src.parent)
        rows = []
        names = set()
        for asset in doc['assets']:
            key = asset['name'].casefold()
            if key in names:
                raise ValueError(f'资产重名 {key}')
            names.add(key)
            ref = asset['metaBase'] + '/' + asset['name'] + '.ao'
            rows.append(_resolve(payload, _file(payload, ref), asset))
        return payload, _name(doc['mod']), rows
    if not root:
        root = next((p.parent for p in src.parents if p.name.lower() in ('art', 'metadata')), src.parent)
    return root, 'localart', [_resolve(root, src)]


def _clips(path):
    """Read AMD v3/v5 clip policies and events; reject unknown extra fields."""
    lines = iter(s.strip() for s in _text(path).splitlines() if s.strip())
    result = {}
    try:
        version = next(lines)
        if version not in ('version 3', 'version 5'):
            raise ValueError('仅支持 AMD v3/v5')
        count = int(next(lines))
        if count < 0:
            raise ValueError('动作数量为负')
        for _ in range(count):
            name, playback, duration = next(lines).strip('"'), next(lines), int(next(lines))
            modes = ('once', 'loop', 'loopnoint') if version == 'version 3' else ('once', 'loop')
            if not name or name in result or playback not in modes or duration < 0:
                raise ValueError(f'动作重名、时长或播放方式异常 {name}')
            events = []
            event_count = int(next(lines))
            if event_count < 0:
                raise ValueError(f'事件数量为负 {name}')
            for _ in range(event_count):
                label, ms = next(lines).strip('"'), int(next(lines))
                pos = list(map(float, next(lines).split()))
                if not label or not 0 <= ms <= duration + 2 or len(pos) != 3 or not all(map(math.isfinite, pos)):
                    raise ValueError(f'无效事件 {label}')
                event = dict(name=label, ms=ms)
                if any(pos):
                    event['position'] = pos
                events.append(event)
            if any(next(lines) != '0' for _ in range(1 if version == 'version 3' else 2)):
                raise ValueError('存在 B2P 尚不支持的事件字段')
            result[name] = dict(playback='loop' if playback == 'loopnoint' else playback,
                                events=events, duration_ms=duration)
            if playback == 'loopnoint':
                result[name]['source_playback'] = playback
    except (StopIteration, ValueError) as exc:
        raise ValueError(f'{path.name} 动作数据异常 {exc}') from exc
    return result


def _material(root, ref, verify, entry=None):
    source_text = _text(_file(root, ref))
    mat = json.loads(source_text)
    params = verify._param_map(mat, names=reader.SURFACE_PARAMETERS)
    graph_params = [item['parameters'][0] for graph in mat.get('graphinstances', [])
                    for item in graph.get('custom_parameters', [])]
    for tex in mat.get('textures', []):
        if tex.get('filename'):
            _relative(tex['filename'])
            inside(root, tex['filename'])
    for param in graph_params:
        if param.get('path'):
            inside(root, _relative(param['path']))
    if entry is not None:
        entry.update(alpha_settings(mat, params))
        entry['sourceMaterial'] = source_text
        entry['sourceTextures'] = sorted({_relative(tex['filename']) for tex in mat.get('textures', [])
                                          if tex.get('filename')} |
                                         {_relative(p['path']) for p in graph_params if p.get('path')})
        entry['sourceGraphs'] = [g['parent'] for g in mat.get('graphinstances', []) if g.get('parent')]
        pbr_keys = {'AlbedoTransparency_TEX', 'Emissive_TEX', 'NormalGlossAO_TEX', 'MetallicFactor',
                    'RoughnessFactor', 'EmissiveColor', 'EmissiveFactor'}
        if entry['sourceGraphs'] and not params.keys() & pbr_keys:
            entry['shaderGraphPreview'] = True
    return params


def _archive_composite(root, path, target, out, warnings):
    """Keep the source pair verbatim, even when the temporary ZIP tree is removed."""
    files = {}
    for key, suffix in (('dds', ''), ('header', '.header')):
        source = inside(root, path.with_name(path.name + suffix))
        if not source.is_file():
            if key == 'dds':
                raise FileNotFoundError(source)
            warnings.append(f'{path.name} 缺少配套 .dds.header，仅留存原始 DDS')
            continue
        dest = target.with_name(target.name + suffix)
        shutil.copyfile(source, dest)
        sha = digest(dest)
        if sha != digest(source):
            raise ValueError(f'复制复合贴图时源文件已变化 {source}')
        files[key] = dict(source=source.relative_to(root).as_posix(), path=dest.relative_to(out).as_posix(),
                          bytes=dest.stat().st_size, sha256=sha)
    return files


def _textures(root, doc, folder, verify, warnings, *, strict, out, color_cache=None,effect_preview=False):
    from PIL import Image
    if color_cache is None:
        color_cache = {}
    result = []
    for index, mat in enumerate(doc.get('materials', [])):
        ref = mat.get('extras', {}).get('poe_material')
        entry = dict(name=mat['name'], path=ref)
        result.append(entry)
        pbr = mat.get('pbrMetallicRoughness', {})
        if not ref or not inside(root, _relative(ref)).is_file():
            if strict:
                raise FileNotFoundError(f'整包缺少材质 {ref or mat["name"]}')
            if effect_preview:
                error=f'Missing native effect material source: {ref or mat["name"]}'
                entry['effectGraphError']=error
                warnings.append(f'{error}; its preview surface will be omitted')
                continue
            warnings.append(f'{ref or mat["name"]} 未找到 .mat，保留原生 GLB 的基础材质')
            params = {}
        else:
            params = _material(root, ref, verify, entry)
        for key in ('MetallicFactor', 'RoughnessFactor', 'EmissiveFactor', 'EmissiveColor'):
            if key in params:
                entry[key] = params[key]['value']
        for key in ('AlbedoTransparency_TEX', 'Emissive_TEX', 'NormalGlossAO_TEX'):
            if key not in params:
                continue
            path = inside(root, _relative(params[key]['path']))
            entry[key] = path.relative_to(root).as_posix()
            if not path.is_file():
                if strict:
                    raise FileNotFoundError(path)
                entry.setdefault('missingTextures', []).append(key)
                if effect_preview:
                    continue
                fallback = {'AlbedoTransparency_TEX': '使用基础色', 'Emissive_TEX': '停用缺图的自发光',
                            'NormalGlossAO_TEX': '使用网格法线'}[key]
                warnings.append(f'缺少 {key} {entry[key]}，{fallback}')
                continue
            png = folder/f'{index:03d}-{key}.png'
            if key != 'NormalGlossAO_TEX':
                header = recover_bc1(root, path, png, color_cache, warnings)
                if header:
                    entry.setdefault('sourceColors', {})[key] = header
                    entry[key + '_png'] = png.name
                    continue
            # Native GLB already embeds the diffuse texture decoded from the DDS.
            if key == 'AlbedoTransparency_TEX' and 'baseColorTexture' in pbr:
                continue
            try:
                with Image.open(path) as img:
                    rgba = img.convert('RGBA')
            except (OSError, NotImplementedError, ValueError) as exc:
                if key != 'NormalGlossAO_TEX' or path.suffix.lower() != '.dds':
                    raise
                entry['normalGlossArchive'] = _archive_composite(root, path, png.with_suffix('.dds'), out, warnings)
                warnings.append(f'{ref} 无法解码 NormalGlossAO，已保留原始文件，未连接着色器 {exc}')
                continue
            if key == 'NormalGlossAO_TEX':
                if path.name.lower().endswith('_flat-normal.dds') and all(a == b for a, b in rgba.getextrema()):
                    continue
                if path.suffix.lower() == '.dds':
                    entry['normalGlossArchive'] = _archive_composite(root, path, png.with_suffix('.dds'), out, warnings)
                warnings.append(f'{ref} 的 NormalGlossAO 已打包为未连接的分通道数据。配套留档可在配方导出时勾选复用并验证')
            rgba.save(png)
            entry[key + '_png'] = png.name
        if effect_preview and entry.get('missingTextures'):
            missing=', '.join(f'{key}={entry[key]}' for key in entry['missingTextures'])
            error='Missing native effect texture sources: '+missing
            entry['effectGraphError']=error
            warnings.append(f'{error}; its preview surface will be omitted')
            continue
        # A plain colour must remain a real Base Color texture. Otherwise B2P
        # flattens the entire shader, discarding a surviving emission map too.
        if 'baseColorTexture' not in pbr and 'AlbedoTransparency_TEX_png' not in entry:
            color = pbr.get('baseColorFactor', [1., 1., 1., 1.])
            rgb = [12.92*x if x <= .0031308 else 1.055*x**(1/2.4)-.055 for x in color[:3]]
            png = folder/f'{index:03d}-base-color.png'
            Image.new('RGB', (8, 8), tuple(round(x*255) for x in rgb)).save(png)
            entry['AlbedoTransparency_TEX_png'] = png.name
            entry['baseColorFallback'] = True
    return result


def _input_hashes(root, sources):
    """Track every DDS companion, including flat normals and embedded GLB colours."""
    paths = dict.fromkeys(sources)
    missing = []
    for path in list(paths):
        if path.suffix.lower() != '.dds':
            continue
        header = inside(root, path.with_name(path.name + '.header'))
        if header.is_file():
            paths[header] = None
        else:
            missing.append(header.relative_to(root).as_posix())
    return {p.relative_to(root).as_posix(): digest(p) for p in paths}, sorted(missing)


def _export(root, row, out, verify, color_cache=None, *, ooz=None, particles=False):
    if row['mesh'] is None:
        if not particles:raise ValueError('纯粒子 AO 需要 --particles 和显式配置的 Oodle worker')
        return _export_particle_only(root,row,out,ooz)
    name, mesh, ast, sm = (row[k] for k in ('name', 'mesh', 'ast', 'sm'))
    folder = out/'work'/name
    folder.mkdir(parents=True)
    warnings = [f'AO 引用文件缺失 {ref}' for ref in row['missing']]
    runtime = row.get('runtime', {})
    if runtime.get('particles') and not particles:
        warnings.append(f'AO 引用的 {len(runtime["particles"])} 项粒子/拖尾未转换；当前工程仅含网格与骨骼动作')
    def inspect(path, log):
        cmd = [PIPELINE, 'inspect-mesh', '--in', path]
        if ooz is not None:
            cmd.extend(['--ooz', ooz])
        header = inside(root, path.with_name(path.name + '.header'))
        if header.is_file():
            cmd.extend(['--header', header])
        run(cmd, folder/log)
        return (folder/log).read_text('utf-8', errors='replace')

    info = inspect(mesh, 'mesh.log')
    # Some loose effect AOs carry a skin descriptor solely as a placeholder.
    # Require the inspector's complete zero-geometry signature; export errors
    # and partially empty meshes must still fail through the ordinary path.
    empty_skin = re.fullmatch(r'SMD v[0-9]+: 0 verts, 0 tris, 0 shape\(s\)',
                              info.splitlines()[0] if info else '')
    if (empty_skin and particles and not row['strict'] and row['src'].suffix.lower() == '.ao'
            and row['kind'] == 'effect' and ast and mesh.suffix.lower() == '.smd'
            and any(ref.lower().endswith('.pet') for ref in runtime.get('particles', []))):
        evidence = dict(path=mesh.relative_to(root).as_posix(), vertices=0, triangles=0, shapes=0,
                        inspector='AssetPipeline inspect-mesh',
                        report=(folder/'mesh.log').relative_to(out).as_posix())
        return _export_particle_only(root, row, out, ooz, empty_skin=evidence)
    refs = re.findall(r"mat='([^']+)'", info)
    if sm:
        refs.extend(re.findall(r'"([^"\r\n]+\.mat)"', _text(sm), re.I))
    for ref in set(refs):
        if inside(root, _relative(ref)).is_file():
            _material(root, ref, verify)
    glb = folder/'native.glb'
    cmd = [PIPELINE, 'export-glb', '--in', mesh, '--root', root, '--out', glb]
    if ooz is not None:
        cmd.extend(['--ooz', ooz])
    rates = {}
    if ast:
        report = inspect(ast, 'skeleton.log')
        rates = {n: (int(fps), p) for n, fps, p in re.findall(r"Anim '(.*?)': fps=(\d+) playback='(.)'", report)}
        cmd.extend(['--ast', ast])
        if ooz is not None:
            from .effect_animation import read as read_effect_animation
            try:
                runtime['animationData']=read_effect_animation(ast,ooz)
            except ValueError as exc:
                warnings.append(f'AST 辅助动画流未转换: {exc}')
    elif mesh.suffix.lower() == '.smd':
        warnings.append('缺少配套 AST，按静态网格导入和再导出')
    if sm:
        cmd.extend(['--sm', sm])
    run(cmd, folder/'export.log')
    doc = verify.read_glb_json(glb)
    inv = verify.glb_inventory(doc)
    if not inv['triangles'] or bool(inv['skins']) != bool(ast):
        raise ValueError(f'{name} 缺少三角面或骨架与 AST 不符')
    fps = max((r[0] for r in rates.values()), default=int(row['fps'] or 30))
    if not 1 <= fps <= 255:
        raise ValueError(f'{name} 帧率超出 B2P 范围 {fps}')
    if len({r[0] for r in rates.values()}) > 1:
        warnings.append(f'各动作帧率不同，再导出会统一采样为 {fps} fps')
    if ast and not row['amd'] and inv['animations']:
        warnings.append('缺少配套 AMD，按 AST 播放模式导入，不含事件')
    clips = _clips(row['amd']) if ast and row['amd'] else {}
    actions = {}
    for anim in inv['animations']:
        key = anim['name']
        if not key.strip() or key != key.strip() or ',' in key or key in actions or not anim['channels']:
            raise ValueError(f'动作无效或 B2P 无法区分 {key!r}')
        policy = clips.get(key, {})
        if policy and abs(policy['duration_ms'] - anim['duration_ms']) > 2:
            raise ValueError(f'{key} 的 AMD 时长与 AST 不符')
        fallback = 'loop' if rates.get(key, (fps, 'o'))[1] == 'l' else 'once'
        actions[key] = dict(playback=policy.get('playback', fallback), events=policy.get('events', []))
        if policy.get('source_playback'):
            actions[key]['sourcePlayback'] = policy['source_playback']
            warnings.append(f'{key} 的原始 loopnoint 按 loop 导入；不保留运行时不可中断语义')
    if (ast and row['amd'] and clips.keys() != actions.keys()) or (rates and rates.keys() != actions.keys()):
        raise ValueError(f'{name} 回读动作清单与 AST 或 AMD 不符')
    if row['clips'] and {c['name'] for c in row['clips']} != actions.keys():
        raise ValueError(f'{name} 回读动作与清单不符')
    if runtime.get('defaultAnimation') and runtime['defaultAnimation'] not in actions:
        raise ValueError(f'{name} 缺少 AO 默认动作 {runtime["defaultAnimation"]}')
    # AMD stores a zero vector both for absent offsets and for an explicitly
    # authored origin. Use the manifest only to distinguish these two cases.
    for clip in row['clips']:
        for native, declared in zip(actions[clip['name']]['events'], clip.get('events') or []):
            if ('position' not in native and isinstance(declared, dict) and declared.get('position') == [0, 0, 0] and
                    native['name'] == declared.get('name') and native['ms'] == declared.get('ms')):
                native['position'] = [0, 0, 0]
    sources = [row[k] for k in ('src', 'mesh', 'sm', 'ast', 'amd') if row[k]]
    header = inside(root, mesh.with_name(mesh.name + '.header'))
    if header.is_file():
        sources.append(header)
    materials = _textures(root, doc, folder, verify, warnings, strict=row['strict'], out=out, color_cache=color_cache,
                          effect_preview=row['kind']=='effect')
    from .effect_sources import collect, render_passes
    try:
        appended=render_passes(runtime.get('sourceAO',''))
    except (ValueError,KeyError) as exc:
        appended=[]
        warnings.append(f'AnimatedRender 未转换: {exc}')
    for mat in materials:
        if mat.get('effectGraphError') or not mat.get('shaderGraphPreview'):continue
        try:
            mat['effectGraph']=collect(root,json.loads(mat['sourceMaterial']),folder,appended=appended)
            sources.extend(_file(root,ref) for ref in mat['effectGraph']['inputs'])
        except (OSError,ValueError,KeyError,NotImplementedError) as exc:
            mat['effectGraphError']=str(exc)
            warnings.append(f'{mat["path"]} 效果材质图未转换: {exc}')
    if particles and runtime.get('particles'):
        if not runtime.get('defaultAnimation'):
            raise ValueError('AO 没有默认动作；请使用 --action 选择 PET 事件所属动作，可用动作: '+', '.join(actions))
        if not runtime.get('animationData'):
            raise ValueError('PET 烘焙需要通过 --ooz 读取原始 AST 辅助数据')
        from .particle_sources import collect as collect_particles
        runtime['particleData']=collect_particles(root,runtime['sourceAO'],runtime.get('defaultAnimation'),folder)
        if runtime.get('previewSeconds') is not None:
            from .particle_runtime import preview_end
            runtime['previewFrames']=preview_end(runtime['previewSeconds'],fps,
                actions[runtime['defaultAnimation']]['playback'],runtime['particleData']['emitters'])
        sources.extend(_file(root,ref) for ref in runtime['particleData']['inputs'])
        trails=[ref for ref in runtime['particles'] if ref.lower().endswith('.trl')]
        if trails:warnings.append('TRL 拖尾尚未转换: '+', '.join(trails))
    for mat in materials:
        sources.extend(inside(root, ref) for ref in mat.get('sourceTextures', []) if inside(root, ref).is_file())
        sources.extend(_file(root, header) for header in mat.get('sourceColors', {}).values())
        for archived in mat.get('normalGlossArchive', {}).values():
            sources.append(_file(root, archived['source']))
        for key in ('path', 'AlbedoTransparency_TEX', 'Emissive_TEX', 'NormalGlossAO_TEX'):
            if mat.get(key):
                path = inside(root, _relative(mat[key]))
                if path.is_file():
                    sources.append(path)
    files, missing_headers = _input_hashes(root, sources)
    return dict(name=name, kind=row['kind'], fps=fps, inputs=files, native=inv, actions=actions,
                materials=materials, missingDdsHeaders=missing_headers, warnings=warnings,
                runtime=runtime, defaultAnimation=runtime.get('defaultAnimation'),
                glb=glb.relative_to(out).as_posix(), glbSha256=digest(glb))


def _export_particle_only(root,row,out,ooz,*,empty_skin=None):
    from .effect_animation import read as read_animation
    from .particle_sources import collect as collect_particles
    folder=out/'work'/row['name'];folder.mkdir(parents=True,exist_ok=empty_skin is not None)
    animation=read_animation(row['ast'],ooz)
    if not animation['clips']:raise ValueError('纯粒子 AO 缺少可播放 AST 动作')
    runtime=dict(row.get('runtime',{}));runtime['animationData']=animation
    if empty_skin is not None:runtime['emptySkinMesh']=empty_skin
    default=runtime.get('defaultAnimation') or animation['clips'][0]['name'];runtime['defaultAnimation']=default
    if default not in {c['name'] for c in animation['clips']}:raise ValueError('AO 默认动作不在 AST 中')
    fps=max(c['fps'] for c in animation['clips'])
    runtime['particleData']=collect_particles(root,runtime['sourceAO'],default,folder)
    policies=_clips(row['amd']) if row['amd'] else {}
    actions={c['name']:dict(playback=policies.get(c['name'],{}).get('playback','loop' if c['playback']=='l' else 'once'),
                           events=policies.get(c['name'],{}).get('events',[])) for c in animation['clips']}
    if runtime.get('previewSeconds') is not None:
        from .particle_runtime import preview_end
        runtime['previewFrames']=preview_end(runtime['previewSeconds'],fps,actions[default]['playback'],
                                            runtime['particleData']['emitters'])
    source=[row[k] for k in ('src','mesh','sm','ast','amd') if row.get(k)]
    if row.get('mesh'):
        header=inside(root,row['mesh'].with_name(row['mesh'].name+'.header'))
        if header.is_file():source.append(header)
    source.extend(_file(root,ref) for ref in runtime['particleData']['inputs'])
    files,missing_headers=_input_hashes(root,source)
    native=dict(triangles=0,skins=[len(animation['bones'])],animations=[dict(name=c['name'],seconds=c['frames']/c['fps']) for c in animation['clips']])
    warnings=['Pure PET AO: source AST rig and offline particle bake; native export of this runtime assembly is not implemented']
    if empty_skin is not None:
        warnings.append('Source skin has zero vertices, triangles and shapes; imported its AST and PET as a particle-only effect')
    return dict(name=row['name'],kind='effect',fps=fps,inputs=files,native=native,actions=actions,materials=[],
                missingDdsHeaders=missing_headers,warnings=warnings,
                runtime=runtime,defaultAnimation=default,glb=None,glbSha256=None,pureParticles=True)


def _unpack(archive, stage):
    """Only accept the portable bundle layout emitted by native.package."""
    with ZipFile(archive) as z:
        entries, seen = {}, set()
        for item in z.infolist():
            raw = item.orig_filename
            path = resource_path(raw[:-1] if item.is_dir() else raw)
            mode = stat.S_IFMT(item.external_attr >> 16)
            if (raw != item.filename or path.casefold() in seen
                    or mode not in (0, stat.S_IFDIR if item.is_dir() else stat.S_IFREG)
                    or item.external_attr & 0x400):
                raise ValueError(f'压缩包包含非法、重复路径或链接 {raw!r}')
            seen.add(path.casefold())
            if item.is_dir():
                if path != 'payload' and not path.startswith('payload/'):
                    raise ValueError(f'未知目录 {path}')
                continue
            if path != 'b2p-manifest.json' and not path.startswith('payload/'):
                raise ValueError(f'图库包包含无关文件 {path}')
            entries[path] = item
        if 'b2p-manifest.json' not in entries:
            raise ValueError('图库包缺少 b2p-manifest.json')
        manifest = entries.pop('b2p-manifest.json')
        if sum(e.file_size for e in entries.values()) + manifest.file_size > shutil.disk_usage(stage).free:
            raise ValueError('临时目录空间不足')
        with z.open(manifest) as src, (stage/'b2p-manifest.json').open('xb') as dest:
            shutil.copyfileobj(src, dest)
        doc = load(stage/'b2p-manifest.json')
        if doc.get('schema') != 'b2p.bundle/2' or doc.get('ok') is not True or not doc.get('assets'):
            raise ValueError('图库包清单无效')
        declared = {'payload/' + _relative(f['path']): f['bytes'] for f in doc['files']}
        if (len(declared) != len(doc['files']) or len(declared) != doc['fileCount']
                or declared != {path: item.file_size for path, item in entries.items()}
                or sum(declared.values()) != doc['totalBytes']):
            raise ValueError('图库包的文件列表或大小与清单不一致')
        for path, item in entries.items():
            target = inside(stage, path)
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(item) as src, target.open('xb') as dest:
                shutil.copyfileobj(src, dest)
    # inputs() verifies each SHA-256 before running any conversion.


def import_native(args):
    out = args.out.expanduser().resolve()
    if out.exists():
        raise FileExistsError(f'输出目录已存在，拒绝覆盖 {out}')
    ooz = getattr(args, 'ooz', None) or OOZ
    if ooz is not None:
        ooz = Path(ooz).expanduser().resolve(strict=True)
        if not ooz.is_file():
            raise ValueError(f'Oodle worker 不是文件 {ooz}')
    src = args.input.expanduser().resolve(strict=True)
    if src.is_file() and src.suffix.lower() == '.zip':
        if args.root:
            raise ValueError('图库包使用内嵌 payload，请省略 --root')
        with tempfile.TemporaryDirectory(prefix='vfx-import-') as temp:
            stage = Path(temp)
            _unpack(src, stage)
            return _convert(*inputs(stage), out, archive=src, ooz=ooz,particles=getattr(args,'particles',False),action=getattr(args,'action',None),preview_seconds=getattr(args,'preview_seconds',None),terrain_plane=getattr(args,'terrain_plane',None))
    return _convert(*inputs(src, args.root), out, ooz=ooz,particles=getattr(args,'particles',False),action=getattr(args,'action',None),preview_seconds=getattr(args,'preview_seconds',None),terrain_plane=getattr(args,'terrain_plane',None))


def _convert(root, mod, rows, out, archive=None, *, ooz=None,particles=False,action=None,preview_seconds=None,terrain_plane=None):
    if terrain_plane is not None and (type(terrain_plane) not in (int,float) or not math.isfinite(terrain_plane)):
        raise ValueError('Terrain plane native height must be finite')
    if preview_seconds is not None:
        if not particles:raise ValueError('--preview-seconds requires --particles')
        if not math.isfinite(preview_seconds) or not 0<preview_seconds<=60:
            raise ValueError('Preview seconds must be finite and within (0, 60]')
    if root.name.lower() == 'payload' and out.is_relative_to(root):
        raise ValueError('输出不能写入原生包 payload 内')
    out.mkdir(parents=True, exist_ok=False)
    report = dict(schema='vfxbridge.import/1', ok=False, root=str(root), assets=[])
    if ooz is not None:
        report['oodleWorker'] = dict(path=str(ooz), sha256=digest(ooz))
    if archive:
        report.update(root='payload', archive=str(archive), archiveSha256=digest(archive))
    try:
        color_cache = {}
        for row in rows:
            if terrain_plane is not None:
                row.setdefault('runtime',{})['terrainPlaneNativeHeight']=terrain_plane
            if preview_seconds is not None:
                runtime=row.setdefault('runtime',{})
                if not row['ast'] or not any(p.lower().endswith('.pet') for p in runtime.get('particles',[])):
                    raise ValueError('--preview-seconds requires an AO with AST and PET references')
                runtime['previewSeconds']=preview_seconds
            if action:
                row.setdefault('runtime',{})['sourceDefaultAnimation']=row['runtime'].get('defaultAnimation')
                row['runtime']['defaultAnimation']=action
            print('回读', row['name'], flush=True)
            report['assets'].append(_export(root, row, out, reader, color_cache, ooz=ooz,particles=particles))
        dump(out/'work/job.json', report)
        blender(SCRIPTS/'import_scene.py', [out], out/'work/blender.log')
        recipe = dict(schemaVersion=2, mod=mod, assets=[])
        for row, asset in zip(rows, report['assets']):
            name = row['name']
            scene = load(out/'work'/name/'scene.json')
            blend = out/(name + '.blend')
            asset.update(blend=blend.name, blendSha256=digest(blend), scene=scene)
            if scene.get('particleBake'):
                asset['warnings'].extend(scene['particleBake']['limitations'])
                asset['warnings'].extend(str(error) for error in scene['particleBake']['errors'])
            for material in scene['materials']:
                if material.get('effectGraphError'):
                    asset['warnings'].append(f'{material["path"]} 效果材质图未转换: {material["effectGraphError"]}')
                if material.get('effectGraph'):
                    asset['warnings'].extend(material['effectGraph'].get('warnings',[]))
            # B2P auto rejects colour multipliers. Its preserve mode lets the
            # glTF exporter carry the separate RGB factors without flattening.
            mode = 'preserve' if any(m['emissionTinted'] for m in scene['materials']) else 'auto'
            spec = dict(name=name, kind=row['kind'], source=blend.name, fps=asset['fps'],
                        materialMode=mode, **row['settings'])
            if scene.get('particleBake'):
                spec['runtimePreview']=True
            if row['ast']:
                spec.update(armature=scene['armature'], actions=list(asset['actions']), animations=asset['actions'])
            recipe['assets'].append(spec)
            print(blend, scene['triangles'], '三角面', len(scene['bones']), '骨骼', len(scene['actions']), '动作')
            for warning in asset['warnings']:
                print('注意', warning)
        dump(out/'recipe.json', recipe)
        report.update(ok=True, recipeSha256=digest(out/'recipe.json'))
    except Exception as exc:
        report['error'] = str(exc)
        raise
    finally:
        dump(out/'report.json', report)
    print('导入完成', out/'report.json', flush=True)
