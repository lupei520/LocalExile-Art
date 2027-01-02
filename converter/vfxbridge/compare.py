"""Offline verification across two native imports or an unedited round trip."""
from argparse import Namespace
from pathlib import Path
import re

from .common import SCRIPTS, blender, digest, dump, inside, load
from .compare_scene import LINEAR_TOLERANCE, POSITION_TOLERANCE, WEIGHT_TOLERANCE


def add_parser(sub):
    for command, help_text in [('compare', '按角点和时间对比两次导入结果或两个原生包'),
                               ('roundtrip', '导入原生包、按配方重建、复检、再次导入并逐帧对比')]:
        p = sub.add_parser(command, help=help_text)
        if command == 'compare':
            for key in ('--before', '--after'):
                p.add_argument(key, type=Path, required=True, help='未改动的导入目录，或 ZIP、原生包目录、清单')
        else:
            p.add_argument('--input', type=Path, required=True, help='ZIP、原生包目录或清单')
            p.add_argument('--restore-normal-maps', action='store_true', help='在配方重建时验证并回填复合贴图')
        p.add_argument('--out', type=Path, required=True, help='全新目录，生成 report.json、对照报告.md 及日志')
        p.add_argument('--frames-only', action='store_true', help='只测整数帧及末端，默认还测每个半帧')
        p.set_defaults(handler=execute)


def _assets(path):
    report = load(inside(path, 'report.json'))
    if (report.get('schema') != 'vfxbridge.import/1' or report.get('ok') is not True
            or not report.get('assets') or digest(inside(path, 'recipe.json')) != report.get('recipeSha256')):
        raise ValueError(f'请使用完整、未修改的导入结果 {path}')
    table = {}
    for asset in report['assets']:
        name = asset['name']
        if not re.fullmatch('[A-Za-z0-9_]+', name) or name in table:
            raise ValueError(f'导入报告的资产名无效或重复 {name!r}')
        for key, ext in [('blend', '.blend'), ('glb', '.glb')]:
            src = inside(path, asset[key])
            if src.suffix.lower() != ext or digest(src) != asset[key+'Sha256']:
                raise ValueError(f'导入后文件发生变化，无法代表原生回读结果 {src}')
        table[name] = asset
    return table


def is_import(src):
    src = Path(src).expanduser()
    return src.is_dir() and (src/'report.json').is_file() and (src/'recipe.json').is_file()


def _prepare(src, dest, allow_import=True):
    from .importer import import_native
    src = src.expanduser().resolve(strict=True)
    if allow_import and is_import(src):
        return src
    if not (src.is_dir() or src.suffix.lower() == '.zip' or src.name.lower() == 'b2p-manifest.json'):
        raise ValueError(f'请指定原生包、清单或 ZIP {src}')
    import_native(Namespace(input=src, root=None, out=dest))
    return dest


def _materials(a, b):
    def subset(row):
        return {k: v for k, v in row['inputs'].items() if k.lower().endswith(('.mat', '.dds', '.dds.header'))}
    left, right = subset(a), subset(b)
    # Older import/1 reports only tracked headers used to recover colours or
    # archive data maps. A missing legacy hash cannot establish a file change.
    headers = {k + '.header' for k in left.keys() & right.keys() if k.lower().endswith('.dds')}
    unchecked = set()
    for row in (a, b):
        if 'missingDdsHeaders' not in row:
            unchecked.update(headers - row['inputs'].keys())
    compared = (left.keys() | right.keys()) - unchecked
    changed = sorted(k for k in compared if left.get(k) != right.get(k))
    return dict(files=len(left.keys() - unchecked), changed=changed, uncheckedHeaders=sorted(unchecked))


def _evaluate(first, second, out, report):
    from .corners import geometry, LIMITS
    left, right = _assets(first), _assets(second)
    if left.keys() != right.keys():
        raise ValueError(f'资产列表不同 {sorted(left.keys() ^ right.keys())}')
    job = []
    report['limits'] = dict(corners=LIMITS, world=POSITION_TOLERANCE, rotationScale=LINEAR_TOLERANCE,
                            weight=WEIGHT_TOLERANCE)
    for index, (name, a) in enumerate(left.items(), 1):
        b = right[name]
        print('角点对照', name, flush=True)
        result = dict(name=name, ok=False, materials=_materials(a, b))
        report['assets'].append(result)
        try:
            for key in ('kind', 'fps', 'actions'):
                if a[key] != b[key]:
                    raise ValueError(f'{name} 的 {key} 不同')
            result['geometry'] = geometry(inside(first, a['glb']), inside(second, b['glb']))
            job.append(dict(name=name, fps=a['fps'], animations=a['native']['animations'],
                            substeps=report['substeps'], output=f'motion-{index:04}.json',
                            first=str(inside(first, a['blend'])), second=str(inside(second, b['blend']))))
        except (OSError, ValueError, IndexError, KeyError, TypeError) as exc:
            result['error'] = str(exc) or type(exc).__name__
    if job:
        dump(out/'job.json', dict(assets=job))
        print('Blender 逐帧对照', len(job), '项', flush=True)
        blender(SCRIPTS/'compare_scene.py', [out], out/'blender.log')
        by_name = {a['name']: a for a in report['assets']}
        for row in job:
            item = by_name[row['name']]
            motion = item['motion'] = load(inside(out, row['output']))
            if motion['name'] != row['name']:
                raise ValueError('动作检查结果对应了错误的资产')
            issues = []
            if not motion['ok']:
                issues.append(motion['error'])
            if not item['geometry']['ok']:
                issues.append('角点误差超过容差 ' + ', '.join(item['geometry']['exceeded']))
            if item['materials']['changed']:
                issues.append(f"{len(item['materials']['changed'])} 份材质或纹理文件不同")
            item['ok'] = not issues
            if issues:
                item['error'] = '，'.join(issues)
    if _assets(first) != left or _assets(second) != right:
        raise ValueError('检查期间导入结果已变化')
    report['ok'] = all(a['ok'] for a in report['assets'])


def _summary(report):
    rows = report['assets']
    shapes = [a['geometry'] for a in rows if 'geometry' in a]
    samples = [a['motion'] for a in rows if a.get('motion', {}).get('ok')]
    return dict(assets=len(rows), passed=sum(a['ok'] for a in rows), corners=sum(s['corners'] for s in shapes),
                vertices=[sum(s['vertices'][i] for s in shapes) for i in (0, 1)],
                splits=sum(s['splits'] for s in shapes), joins=sum(s['joins'] for s in shapes),
                materialChanges=len({k for a in rows for k in a['materials']['changed']}),
                uncheckedHeaders=len({k for a in rows for k in a['materials'].get('uncheckedHeaders', [])}),
                samples=sum(r['samples'] for r in samples),
                maxCornerErrors={k: max(s['errors'][k] for s in shapes) for k in ('position','normal','uv','weight')} if shapes else {},
                maxMotionErrors={k: max(s['errors'].get(k, 0) for s in samples)
                                 for k in ('world','bounds','translation','rotationScale','weight')} if samples else {})


def _header_warning(count):
    return f'旧导入报告缺少 {count} 份 DDS 头文件记录，未纳入对照。请重新导入原生包以补全检查。'


def markdown(report):
    s = report['summary']
    status = '通过' if report['ok'] else '未通过'
    lines = [f'# 原生资产往返对照 · {status}', '', f"{s['passed']} / {s['assets']} 项通过。已比较 {s['corners']:,} 个三角形角点，"
             f"{s['samples']:,} 个分层采样时刻。材质及纹理文件差异 {s['materialChanges']} 份。",
             f"顶点数 {s['vertices'][0]:,} → {s['vertices'][1]:,}，拆点 {s['splits']:,}，合并 {s['joins']:,}。", '']
    if s.get('uncheckedHeaders'):
        lines.extend(['> ' + _header_warning(s['uncheckedHeaders']), ''])
    if report.get('error'):
        lines.extend([report['error'], ''])
    lines += ['| 资产 | 顶点数 | 角点 | 法线差 | 采样数 | 世界坐标差 | 包围盒差 | 结果 |',
              '| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |']
    for row in report['assets']:
        g, m = row.get('geometry', {}), row.get('motion', {})
        def metric(obj, key):
            value = obj.get('errors', {}).get(key)
            return f'{value:.7g}' if value is not None else '—'
        count = ' → '.join(map(str, g.get('vertices', []))) or '—'
        msg = row.get('error', '通过' if row['ok'] else '未完成').replace('|', '/').replace(chr(10), ' ')
        lines.append(f"| {row['name']} | {count} | {g.get('corners', '—')} | {metric(g,'normal')} | "
                     f"{m.get('samples','—')} | {metric(m,'world')} | {metric(m,'bounds')} | {msg} |")
    lines += ['', '法线差为最大向量长度差。坐标和包围盒使用 Blender 单位，按分量取最大绝对值。'
              '检查按原生图元及三角形顺序逐角对应，拆点或合并单独记录。面序调整可能导致对照失败。', '',
              '这里只检查能回读的几何、蒙皮、动作、事件和材质文件。未测试游戏客户端或评判渲染效果。', '']
    return chr(10).join(lines)


def execute(args):
    from .exporter import export
    from .bundles import verify_bundle
    out = args.out.expanduser().resolve()
    if out.exists():
        raise FileExistsError(f'请使用新目录 {out}')
    out.mkdir(parents=True)
    report = dict(schema='vfxbridge.compare/1', operation=args.cmd, ok=False, assets=[],
                  substeps=1 if args.frames_only else 2)
    try:
        if args.cmd == 'roundtrip':
            first = _prepare(args.input, out/'first', False)
            rebuilt = out/'rebuilt'
            export(Namespace(input=first/'recipe.json', out=rebuilt, restore_normal_maps=args.restore_normal_maps))
            verify_bundle(rebuilt/'native.zip')
            second = _prepare(rebuilt/'native.zip', out/'second')
        else:
            first = _prepare(args.before, out/'first')
            second = _prepare(args.after, out/'second')
        if first == second:
            raise ValueError('请指定两个不同的导入目录')
        report.update(before=str(first), after=str(second))
        _evaluate(first, second, out, report)
    except Exception as exc:
        report.update(ok=False, error=str(exc) or type(exc).__name__)
        raise
    finally:
        report['summary'] = _summary(report)
        if report['summary']['uncheckedHeaders']:
            print('注意', _header_warning(report['summary']['uncheckedHeaders']), flush=True)
        dump(out/'report.json', report)
        (out/'对照报告.md').write_text(markdown(report), 'utf-8')
        print('对照报告', out/'对照报告.md', flush=True)
    if not report['ok']:
        raise ValueError('往返对照有差异，请查看报告中的失败项')
    print('往返对照通过', len(report['assets']), '项')
