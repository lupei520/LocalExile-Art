"""LocalExile-Art offline commands. No installation or game launch operations."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import BadZipFile

from . import __version__


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        return _dispatch(argv)
    except KeyboardInterrupt:
        print('任务已中断，请检查本次输出目录。', file=sys.stderr)
        return 130
    except (OSError, ValueError, ImportError, RuntimeError, KeyError, TypeError, IndexError,
            subprocess.SubprocessError, BadZipFile) as exc:
        if '--debug' in argv:
            raise
        if '--json' in argv:
            print(json.dumps({'ok': False, 'error': str(exc)}, ensure_ascii=False))
        else:
            print(f'LocalExile-Art · {exc}', file=sys.stderr)
        return 1


def _dispatch(argv):
    parser = argparse.ArgumentParser(prog='python bridge.py', description='LocalExile-Art · Blender 与 POE 1 离线美术互转')
    parser.add_argument('--version', action='version', version=f'LocalExile-Art {__version__}')
    parser.add_argument('--debug', action='store_true', help='在命令前指定，显示详细错误栈')
    if argv == ['--version']:
        parser.parse_args(argv)
    from . import exporter, importer, assembly, compare, project, studio_launch, inspect_bundle, diagnostics
    from .common import prepare, works, require_gallery
    sub = parser.add_subparsers(dest='cmd', required=True)
    for module in (diagnostics, inspect_bundle, importer, exporter, assembly, project, compare, studio_launch):
        module.add_parser(sub)
    ui = sub.add_parser('desktop', help='打开桌面转换器')
    ui.add_argument('--check-ui', action='store_true', help='后台检查桌面组件并退出')
    demo = sub.add_parser('demo', help='用 Blender 生成潮汐星盘双层示例、同步预览与工程 ZIP')
    demo.add_argument('--out', type=Path, required=True, help='全新目录')
    demo.add_argument('--native', action='store_true', help='再用 B2P 与 AssetPipeline 导出并复检原生包')
    ref = sub.add_parser('references', help='[画廊] 按完整资源路径关联本机预览')
    ref.add_argument('--render-missing', action='store_true', help='为已有候选关联补渲染缺失的静态参考图')
    for name, desc in [('prepare', '[画廊] 补齐原创特效的预览'), ('build', '[画廊] 从原创工程构建并回读'),
                       ('verify', '调用原生引擎复检 ZIP、目录或画廊作品')]:
        cmd = sub.add_parser(name, help=desc)
        cmd.add_argument('ids', nargs='*' if name == 'verify' else '+', metavar='ID', help='画廊作品 ID 或 shaper 组')
        if name == 'verify':
            cmd.add_argument('--input', type=Path, help='ZIP、包目录或清单，无需画廊')
    args = parser.parse_args(argv)
    if args.cmd == 'verify' and bool(args.input) == bool(args.ids):
        parser.error('请指定作品 ID 或使用 --input 指定原生包，两者只能选一项')
    if args.cmd == 'desktop':
        diagnostics.require('tkinter')
        from .desktop import main as desktop
        return desktop(check=args.check_ui)
    if args.cmd == 'demo':
        from .settings import SCRIPTS, child_environment
        diagnostics.require(*diagnostics.REQUIREMENTS['export' if args.native else 'demo'])
        example = SCRIPTS.parent / 'examples/tide_dial.py'
        command = [sys.executable, '-B', '-u', '-X', 'utf8', example, '--out', args.out.expanduser().resolve()]
        if args.native:
            command.append('--native')
        return subprocess.run(command, env={**os.environ, **child_environment()}).returncode
    if hasattr(args, 'handler'):
        required = diagnostics.REQUIREMENTS.get(args.cmd, ())
        if args.cmd == 'compare' and any(not compare.is_import(src) for src in (args.before, args.after)):
            required += diagnostics.REQUIREMENTS['import']
        if args.cmd == 'export' and args.input.suffix.lower() == '.glb':
            required = diagnostics.REQUIREMENTS['verify']
        if getattr(args, 'restore_normal_maps', False):
            required += ('Pillow',)
        if args.cmd == 'import' and getattr(args, 'ooz', None):
            # The selected worker overrides a stale optional environment path.
            # import_native validates the actual file before creating output.
            required = tuple(key for key in required if key != 'EXILE_OOZ')
        diagnostics.require(*required)
        return args.handler(args)
    if args.cmd != 'verify' or not args.input:
        require_gallery()
    if args.cmd == 'references':
        diagnostics.require(*diagnostics.REQUIREMENTS['references'])
        if args.render_missing:
            diagnostics.require('BLENDER_EXE')
        from .references import sync
        return sync(args.render_missing)
    if args.cmd == 'verify':
        if args.input:
            diagnostics.require(*diagnostics.REQUIREMENTS['verify'])
            from .bundles import verify_bundle
            return verify_bundle(args.input)
    from .native import build, verify_work
    items = works()
    group = [k for k, w in items.items() if w.get('candidate',{}).get('boss') == 'Shaper']
    requested = dict.fromkeys(k for uid in args.ids for k in (group if uid.lower() == 'shaper' else [uid.upper()]))
    if not requested or requested.keys()-items.keys():
        parser.error('未找到作品 ' + ', '.join(sorted(requested.keys()-items.keys())))
    scope = {'build': 'gallery', 'prepare': 'prepare', 'verify': 'verify-work'}[args.cmd]
    diagnostics.require(*diagnostics.REQUIREMENTS[scope])
    failures = []
    for uid in requested:
        try:
            {'prepare':prepare, 'build':build, 'verify':verify_work}[args.cmd](items[uid])
        except Exception as exc:
            print(uid, str(exc), file=sys.stderr, flush=True)
            failures.append(uid)
    if failures:
        raise SystemExit('失败 ' + ', '.join(failures))
