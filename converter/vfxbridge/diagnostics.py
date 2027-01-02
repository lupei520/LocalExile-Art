"""Report capability-level prerequisites without importing external tool code."""
from __future__ import annotations

from importlib.util import find_spec
import json
import os
import platform
import subprocess
import sys

from . import __version__
from . import settings as cfg

REQUIREMENTS = {
    'inspect': (),
    'unpack-project': (),
    'desktop': ('tkinter',),
    'studio': ('BLENDER_EXE',),
    'demo': ('BLENDER_EXE',),
    'assemble': ('BLENDER_EXE',),
    'pack-project': ('BLENDER_EXE',),
    'import': ('BLENDER_EXE', 'EXILE_PIPELINE', 'Pillow', 'EXILE_OOZ'),
    'export': ('BLENDER_EXE', 'EXILE_PIPELINE', 'EXILE_B2P'),
    'verify': ('EXILE_PIPELINE', 'EXILE_B2P'),
    'compare': ('BLENDER_EXE', 'numpy'),
    'roundtrip': ('BLENDER_EXE', 'EXILE_PIPELINE', 'EXILE_B2P', 'Pillow', 'numpy', 'EXILE_OOZ'),
    'prepare': ('EXILE_ART_ROOT', 'BLENDER_EXE', 'FFMPEG_EXE'),
    'references': ('EXILE_ART_ROOT', 'EXILE_SHAPER', 'Pillow', 'numpy'),
    'verify-work': ('EXILE_ART_ROOT', 'EXILE_SHAPER', 'EXILE_PIPELINE', 'EXILE_B2P', 'Pillow', 'numpy'),
    'gallery': ('EXILE_ART_ROOT', 'EXILE_SHAPER', 'FFMPEG_EXE', 'BLENDER_EXE',
                'EXILE_PIPELINE', 'EXILE_B2P', 'Pillow', 'numpy'),
}
B2P_FILES = ('b2p.py', 'b2p_verify.py', 'b2p_install.py', 'blender/b2p_common.py',
             'blender/export_static.py', 'blender/export_rigged.py')
SHAPER_FILES = ('boss_tool.py', 'fxrender.py', 'fx_scene.py', 'rig_anim.py', 'fx2gltf.py', 'fx_effect_spec.py')


def dependencies():
    tools = {}
    tools['EXILE_OOZ'] = dict(path=str(cfg.OOZ) if cfg.OOZ else '', optional=True,
                              configured=cfg.OOZ is not None, ok=cfg.OOZ is None or cfg.OOZ.is_file())
    for key, path in [('BLENDER_EXE', cfg.BLENDER), ('EXILE_PIPELINE', cfg.PIPELINE), ('FFMPEG_EXE', cfg.FFMPEG)]:
        tools[key] = dict(path=str(path), ok=path.is_file() and os.access(path, os.X_OK))
    for key, folder, files in [('EXILE_B2P', cfg.B2P, B2P_FILES), ('EXILE_SHAPER', cfg.SHAPER, SHAPER_FILES)]:
        missing = [file for file in files if not (folder / file).is_file()]
        tools[key] = dict(path=str(folder), ok=not missing, missing=missing)
    tools['EXILE_ART_ROOT'] = dict(path=str(cfg.ROOT), ok=cfg.GALLERY)
    for key, name in [('Pillow', 'PIL'), ('numpy', 'numpy'), ('tkinter', 'tkinter')]:
        tools[key] = dict(module=name, ok=find_spec(name) is not None)
    return tools


def require(*keys):
    if not keys:
        return
    tools = dependencies()
    missing = [k for k in dict.fromkeys(keys) if not tools[k]['ok']]
    if missing:
        raise ValueError('缺少依赖 ' + '、'.join(missing) + '。请运行 check 查看各功能所需的配置。')


def _probe(tools):
    """Run known version probes only on explicit request. No client or gallery startup."""
    for name, cmd in [('BLENDER_EXE', [cfg.BLENDER, '--version']), ('FFMPEG_EXE', [cfg.FFMPEG, '-version']),
                      ('EXILE_B2P', [sys.executable, '-B', '-X', 'utf8', cfg.B2P / 'b2p.py', 'check',
                                     '--blender', cfg.BLENDER, '--pipeline', cfg.PIPELINE])]:
        if not tools[name]['ok'] or (name == 'EXILE_B2P' and not all(
                tools[k]['ok'] for k in ('BLENDER_EXE', 'EXILE_PIPELINE'))):
            continue
        try:
            proc = subprocess.run(cmd, cwd=cfg.B2P_ROOT if name == 'EXILE_B2P' else cfg.CWD,
                                  capture_output=True, text=True, encoding='utf8', errors='replace',
                                  timeout=45, check=True, env={**os.environ, **cfg.child_environment()})
            if name == 'EXILE_B2P':
                result = json.loads(proc.stdout)
                if result.get('ok') is not True:
                    raise ValueError('B2P check failed')
                version = result['b2p']
            else:
                version = proc.stdout.strip().splitlines()[0]
                if not version.lower().startswith('blender ' if name == 'BLENDER_EXE' else 'ffmpeg '):
                    raise ValueError('无法确认工具版本')
            tools[name]['version'] = version
        except (subprocess.SubprocessError, OSError, ValueError, IndexError, KeyError, AttributeError) as exc:
            tools[name].update(ok=False, error=str(exc))


def check(args):
    tools = dependencies()
    if args.probe:
        _probe(tools)
    missing = {name: [key for key in keys if not tools[key]['ok']] for name, keys in REQUIREMENTS.items()}
    report = dict(schema='vfxbridge.check/1', version=__version__, python=platform.python_version(),
                  config=str(cfg.CONFIG), workspace=str(cfg.LOCAL), probe=args.probe,
                  requires=args.require, ok=not missing[args.require], dependencies=tools, missing=missing)
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print(f'LocalExile-Art {__version__}   Python {report["python"]}')
        print('配置文件', cfg.CONFIG, '（可选）' if not cfg.CONFIG.is_file() else '')
        print('本机输出', cfg.LOCAL)
        for tool, item in tools.items():
            print('  +' if item['ok'] else '  -', tool, item.get('path', ''), item.get('version', ''))
            if item.get('missing'):
                print('    缺少文件', '、'.join(item['missing']))
            if item.get('error'):
                print('   ', item['error'])
        for name, keys in missing.items():
            print(f'{name:14}', '缺少 ' + '、'.join(keys) if keys else '依赖齐全')
        print('检查范围', args.require, '通过' if report['ok'] else '未通过')
        if not args.probe:
            print('当前仅检查文件和模块。可用 check --probe 核实本地工具版本。')
    return 0 if report['ok'] else 1


def add_parser(sub):
    cmd = sub.add_parser('check', help='列出各功能依赖和本机路径，默认检查完整往返')
    cmd.add_argument('--require', default='roundtrip', choices=list(REQUIREMENTS), help='决定退出码的功能')
    cmd.add_argument('--json', action='store_true', help='输出机器可读报告')
    cmd.add_argument('--probe', action='store_true', help='附加运行已配置的 Blender、FFmpeg 版本及 B2P 自检')
    cmd.set_defaults(handler=check)
