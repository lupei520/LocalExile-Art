"""Start a separate Blender session with a POE sidebar, without installing anything."""
from pathlib import Path
import os
import subprocess
import sys

from .settings import child_environment
from .common import BLENDER, CWD, SCRIPTS


def launch(source=None, *, check=False, detached=False):
    python = Path(sys.executable)
    if python.name.lower() == 'pythonw.exe':
        python = python.with_name('python.exe')
    cmd = [str(BLENDER), '--disable-autoexec']
    if check:
        cmd.extend(['--background', '--factory-startup', '--python-exit-code', '1'])
    if source:
        source = Path(source).expanduser().resolve(strict=True)
        if source.suffix.lower() != '.blend' or not source.is_file():
            raise ValueError('工作台只能直接打开 .blend，其他资产请从 POE 面板导入')
        cmd.append(str(source))
    cmd += ['--python', str(SCRIPTS/'studio.py')]
    env = dict({**os.environ, **child_environment()}, EXILE_BRIDGE_PYTHON=str(python), BLENDER_EXE=str(BLENDER), PYTHONDONTWRITEBYTECODE='1')
    if detached:
        return subprocess.Popen(cmd, cwd=CWD, env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    subprocess.run(cmd, cwd=CWD, env=env, check=True)


def add_parser(sub):
    p = sub.add_parser('studio', help='启动带 POE 美术面板的独立 Blender 窗口')
    p.add_argument('--input', type=Path, help='启动时打开的 .blend 工程')
    p.add_argument('--check-ui', action='store_true', help='仅在后台测试面板注册')
    p.set_defaults(handler=lambda args: launch(args.input, check=args.check_ui))
