"""Resolve trusted local tools separately from source files and output paths."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys

SCRIPTS = Path(__file__).resolve().parent
USER_DIR = Path.home() / '.exile-bridge'
KEYS = ('BLENDER_EXE', 'EXILE_B2P', 'EXILE_PIPELINE', 'EXILE_SHAPER', 'EXILE_OOZ',
        'FFMPEG_EXE', 'EXILE_ART_ROOT', 'EXILE_HOME')
_explicit_config = os.environ.get('EXILE_CONFIG')
CONFIG = Path(_explicit_config or USER_DIR / 'config.json').expanduser().resolve()


def read_config(path: Path) -> dict[str, Path]:
    """Use the user-selected configuration, never a file next to input assets."""
    try:
        data = json.loads(path.read_text('utf-8-sig'))
        if not isinstance(data, dict):
            raise ValueError('顶层应为 JSON 对象')
        result = {}
        for key, value in data.items():
            if key not in KEYS or not isinstance(value, str) or not value.strip():
                raise ValueError(f'未知设置或路径为空 {key}')
            result[key] = (path.parent / Path(value).expanduser()).resolve()
        return result
    except (OSError, ValueError) as exc:
        raise ValueError(f'无法读取配置 {path}，请检查 EXILE_CONFIG 与 JSON 路径。{exc}') from exc


VALUES = read_config(CONFIG) if _explicit_config or CONFIG.is_file() else {}


def configured(key: str, default: Path | str) -> Path:
    value = os.environ.get(key) or VALUES.get(key, default)
    return Path(value).expanduser().resolve()


def is_gallery(path: Path) -> bool:
    return all((path / rel).is_file() for rel in ('art/vfx/works.json', 'art/spells/ledger.py', 'browse.py'))


# Installed wheels must not infer executable locations from an input file or working directory.
source = SCRIPTS.parents[1]
embedded = SCRIPTS.parent.name == 'converter' and is_gallery(source)
ROOT = configured('EXILE_ART_ROOT', source if embedded else Path.home())
_explicit_gallery = bool(os.environ.get('EXILE_ART_ROOT') or VALUES.get('EXILE_ART_ROOT'))
GALLERY = (embedded or _explicit_gallery) and is_gallery(ROOT)
# A missing optional gallery must not break independent Blender/CLI processes.
CWD = ROOT if GALLERY else SCRIPTS
GALLERY_LOCAL = ROOT / '.local'
LOCAL = configured('EXILE_HOME', GALLERY_LOCAL if GALLERY else USER_DIR)
STATE = LOCAL / 'bridge'
ART = ROOT / 'art' / 'vfx'


def require_gallery():
    if not GALLERY:
        raise ValueError('此命令需要 LocalExile-Art 完整源码。请设置 EXILE_ART_ROOT 指向画廊根目录。')
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))


def default_blender() -> Path:
    executable = os.environ.get('BLENDER') or shutil.which('blender')
    if executable:
        return Path(executable)
    if os.name == 'nt':
        base = Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / 'Blender Foundation'
        for path in sorted(base.glob('Blender */blender.exe'), reverse=True):
            if path.is_file():
                return path
        if embedded:
            return Path(source.anchor) / 'Blender/blender.exe'
    return USER_DIR / 'tools' / ('blender.exe' if os.name == 'nt' else 'blender')


# Keep legacy defaults for the full checkout only. Portable installs use explicit paths.
TOOLS = USER_DIR / 'tools'
SHAPER = configured('EXILE_SHAPER', ROOT.parent / 'LocalExile-RE-Database/Tools/re/out/shaper'
                    if GALLERY else TOOLS / 'shaper')
B2P = configured('EXILE_B2P', ROOT.parent / 'local exile/Vyraks-Arena/tools/blender_to_poe'
                 if GALLERY else TOOLS / 'blender_to_poe')
B2P_ROOT = B2P.parents[2] if len(B2P.parents) >= 3 and B2P.parent.name == 'tools' and GALLERY else B2P
PIPELINE_NAME = 'LocalExile.Client.AssetPipeline.exe'
PIPELINE = configured('EXILE_PIPELINE', shutil.which(PIPELINE_NAME) or
                      (B2P_ROOT / 'Client/nativemods-host' / PIPELINE_NAME if GALLERY else TOOLS / PIPELINE_NAME))
# Animation decoders are explicitly selected local tools, never inferred from assets.
_ooz = os.environ.get('EXILE_OOZ') or VALUES.get('EXILE_OOZ')
OOZ = Path(_ooz).expanduser().resolve() if _ooz else None
BLENDER = configured('BLENDER_EXE', default_blender())
FFMPEG = configured('FFMPEG_EXE', shutil.which('ffmpeg') or TOOLS / ('ffmpeg.exe' if os.name == 'nt' else 'ffmpeg'))


def child_environment() -> dict[str, str]:
    """Keep relative environment overrides stable when Blender switches its cwd."""
    paths = dict(BLENDER_EXE=BLENDER, EXILE_B2P=B2P, EXILE_PIPELINE=PIPELINE,
                 EXILE_SHAPER=SHAPER, FFMPEG_EXE=FFMPEG, EXILE_HOME=LOCAL)
    if OOZ is not None:
        paths['EXILE_OOZ'] = OOZ
    # Preserve explicit missing paths too. Reinterpreting a relative override
    # in a child could silently enable an unrelated gallery after a cwd change.
    if GALLERY or _explicit_gallery:
        paths['EXILE_ART_ROOT'] = ROOT
    if _explicit_config:
        paths['EXILE_CONFIG'] = CONFIG
    return {name: str(path) for name, path in paths.items()}
