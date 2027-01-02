"""Compile authored Blender/GLB files or a B2P recipe to a fresh offline directory."""
from argparse import Namespace
from pathlib import Path
import re
import sys

from .common import BLENDER, B2P, B2P_ROOT, PIPELINE, SCRIPTS, blender, digest, dump, load, run
from .bundles import resource_path, validate_files, write_package
from .assembly import is_preview


def add_parser(sub):
    p = sub.add_parser('export', help='将 .blend、GLB 或 B2P 配方转成原生资产包')
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True, help='新建的导出目录')
    p.add_argument('--kind', choices=['static','rigged','effect','auto-rig','animated'])
    p.add_argument('--name', help='原生资产英文名')
    p.add_argument('--mod', default='localart')
    p.add_argument('--armature')
    p.add_argument('--actions', help='要保留的动作名，逗号分隔')
    p.add_argument('--fps', type=int, choices=range(1, 256), metavar='FPS')
    p.add_argument('--span', type=float)
    p.add_argument('--material-mode', choices=['auto','solid','preserve'], default='auto',
                   help='无骨骼动画可用 preserve 保留直连 PNG 和 UV，auto 不支持时回退为纯色')
    p.add_argument('--restore-normal-maps', action='store_true',
                   help='仅限导入配方，按材质原样回填已留档的 NormalGlossAO 和配对头文件')
    p.set_defaults(handler=export)


def safe_recipe(recipe):
    names = set()
    for asset in recipe['assets']:
        if asset.get('runtimePreview'):
            raise ValueError('PET 运行时预览尚不支持无损原生导回；请使用基础网格配方或显式的场景动画烘焙')
        for k, prefix in [('artBase','Art'), ('metaBase','Metadata')]:
            if asset.get(k):
                parts = resource_path(asset[k].replace(chr(92), '/')).split('/')
                if parts[0].lower()!=prefix.lower():
                    raise ValueError(f'无效资源目录 {k}')
        if asset.get('saveBlend'):
            raise ValueError('离线构建请移除外部写入参数 saveBlend')
        name = re.sub('[^A-Za-z0-9_]', '', str(asset.get('name', '')))
        if not name or name.casefold() in names:
            raise ValueError(f'资产名为空或在 Windows 上重名 {name!r}')
        names.add(resource_path(name).casefold())


def bake_motion(src, spec, mod, scratch):
    if any(k in spec for k in ('armature','actions','span')):
        raise ValueError('无骨骼动画按场景范围采样，不能指定骨架、动作或 span')
    folder = scratch/'baked'
    folder.mkdir()
    job = dict(id=spec['name'], mod=mod, mode='animated', fps=spec.get('fps'),
               materialMode=spec['materialMode'], sourceSha256=digest(src))
    dump(folder/'job.json', job)
    blender(SCRIPTS/'bake.py', [folder], folder/'bake.log', src)
    if digest(src) != job['sourceSha256']:
        raise ValueError('采样期间源工程发生变化')
    report = load(folder/'bake.json')
    count = report['objects'] if isinstance(report['objects'], int) else len(report['objects'])
    print('已采样', count, '件物体', report['samples'], '帧')
    if report.get('paintedMaterials'):
        print('保留 UV 与静态材质', len(report['paintedMaterials']), '种')
    elif report.get('materialFallback'):
        print('注意：全部材质已改用纯色发光近似。原因：', report['materialFallback'])
    else:
        print('材质近似为纯色发光')
    if report['approximatedShear']:
        print('注意：含剪切变换，骨骼近似', report['approximatedShear'])
    return folder/'recipe.json'


def export(args):
    src = args.input.resolve(strict=True)
    out = args.out.resolve()
    if out.exists():
        raise FileExistsError(f'输出目录已存在，请指定新目录 {out}')
    typ = src.suffix.lower()
    if is_preview(src):
        raise ValueError('同步预览是链接工程，请改用原分层目录的 recipe.json 导出')
    restore = getattr(args, 'restore_normal_maps', False)
    if restore and (typ != '.json' or not src.with_name('report.json').is_file()):
        raise ValueError('复用复合贴图需要导入生成的 recipe.json、report.json 和 work 留档')
    if typ == '.json':
        recipe = load(src)
        for item in recipe.get('assets', []):
            if item.get('source') and is_preview((src.parent / item['source']).resolve()):
                raise ValueError('配方不能引用同步预览，请改用各层的源工程')
    elif typ in ('.blend', '.glb'):
        if not args.kind:
            raise ValueError('单文件导出请指定 --kind static / rigged / effect / auto-rig / animated')
        name = args.name or src.stem.replace('-', '_')
        if not re.fullmatch('[A-Za-z0-9_]+', name) or not re.fullmatch('[A-Za-z0-9_]+',args.mod):
            raise ValueError('请用 --name 和 --mod 指定只含字母、数字和下划线的名称')
        if typ == '.glb' and (args.kind in ('auto-rig','animated') or args.armature):
            raise ValueError('自动绑骨、动画烘焙和骨架选择需要 .blend')
        spec = dict(name=name, kind=args.kind, source=str(src), materialMode=args.material_mode)
        for k in ('armature','actions','fps','span'):
            if getattr(args, k) is not None:
                spec[k] = getattr(args, k)
        if typ == '.glb':
            spec['kind'] = 'glb-static' if args.kind == 'static' else 'glb-rigged'
            spec['effect'] = args.kind == 'effect'
            if args.kind == 'static':
                spec['metaBase'] = f'Metadata/MiscellaneousObjects/Mods/{args.mod}'
        recipe = dict(name=name, mod=args.mod, schemaVersion=2, assets=[spec])
    else:
        raise ValueError('输入应为 .blend、.glb 或 JSON 配方')
    safe_recipe(recipe)
    if typ == '.glb':
        # build_asset supports GLB sources, the recipe parser in B2P 2.0 accepts Blender only.
        sys.path.insert(0, str(B2P))
        import b2p
        out.mkdir(parents=True)
        row = b2p.build_asset(spec, out/'payload', out/'work', args.mod, str(PIPELINE), str(BLENDER))
        row['kind'] = args.kind
        info = b2p.tools_snapshot(Namespace(pipeline=str(PIPELINE), blender=str(BLENDER)))
        data = b2p.bundle_manifest(out/'payload', args.mod, [row], info)
        data['name'] = name
        dump(out/'b2p-manifest.json', data)
    else:
        # Preserve relative paths in artist recipes. Put the log in the output only after
        # B2P has initialized its empty working tree.
        import tempfile
        out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out.parent) as scratch:
            rp = src
            baked = typ == '.blend' and args.kind == 'animated'
            if baked:
                try:
                    rp = bake_motion(src, spec, args.mod, Path(scratch))
                except (OSError, RuntimeError, ValueError) as exc:
                    # The temporary folder goes away on exit. Keep the diagnostic
                    # for the artist, without publishing partially built layers.
                    failed_log = Path(scratch) / 'baked/bake.log'
                    if not failed_log.is_file() or out.exists():
                        raise
                    out.mkdir()
                    saved_log = out / 'bake.log'
                    failed_log.rename(saved_log)
                    raise RuntimeError(str(exc).replace(str(failed_log), str(saved_log))) from exc
            elif typ == '.blend':
                rp = Path(scratch)/'recipe.json'
                dump(rp, recipe)
            log = Path(scratch)/'build.log'
            try:
                run([sys.executable, '-B', '-X', 'utf8', B2P/'b2p.py', 'build', '--file', rp, '--out', out,
                     '--blender', BLENDER, '--pipeline', PIPELINE, '--fail-fast'], log, cwd=B2P_ROOT, timeout=5400)
            finally:
                if out.is_dir() and log.is_file():
                    log.rename(out/'build.log')
                if baked and out.is_dir():
                    rp.parent.rename(out/'baked')
            if typ == '.blend':
                if baked:
                    recipe = load(out/'baked/recipe.json')
                    for asset in recipe['assets']:
                        asset['source'] = 'baked/' + asset['source']
                    dump(out/'recipe.json', recipe)
                else:
                    rp.rename(out/'recipe.json')
                manifest = load(out/'b2p-manifest.json')
                manifest['sourceRecipe'] = str(out/'recipe.json')
                if baked:
                    # The build ran in scratch. Keep the local provenance usable once it is moved.
                    sources = {a['name']: out/a['source'] for a in recipe['assets']}
                    for row in manifest['assets']:
                        source = sources[row['name']]
                        if digest(source) != row['sourceSha256']:
                            raise ValueError(f'烘焙工程与清单不一致 {source.name}')
                        row['source'] = str(source)
                dump(out/'b2p-manifest.json', manifest)
    doc = validate_files(out)
    if restore:
        from .composite import restore_maps
        restore_maps(src, out)
        doc = validate_files(out)
    write_package(out, out/'native.zip', doc)
    print('导出通过', out/'b2p-manifest.json', len(doc['assets']), '项', doc['fileCount'], '份原生文件')
    print('可导回的原生包', out/'native.zip')
