"""Build a relative-linked Blender preview of the effect layers in an import."""
from __future__ import annotations

import os
from pathlib import Path
import re

from .bundles import resource_path
from .common import SCRIPTS, blender, digest, dump, inside, load


def is_preview(path):
    """Distinguish our linked preview from unrelated Blender files of the same name."""
    path = Path(path)
    if path.name.casefold() != 'preview.blend':
        return False
    for file in ('report.json', 'job.json'):
        try:
            report = load(path.with_name(file))
        except (OSError, ValueError):
            continue
        if isinstance(report, dict) and report.get('schema') == 'vfxbridge.assembly/1':
            return True
    return False


def add_parser(sub):
    p = sub.add_parser('assemble', help='把同步特效层链接到一个 Blender 预览工程')
    p.add_argument('--input', type=Path, required=True, help='导入目录或其中的 recipe.json')
    p.add_argument('--out', type=Path, required=True, help='同盘新目录，生成 preview.blend 和 report.json')
    p.set_defaults(handler=assemble)


def _relative(path, out):
    try:
        return Path(os.path.relpath(path, out)).as_posix()
    except ValueError as exc:
        raise ValueError('相对链接要求预览与导入工程在同一磁盘，请选择同盘新目录') from exc


def _plan(src, out):
    src = src.expanduser().resolve(strict=True)
    if src.is_dir():
        src = inside(src, 'recipe.json')
    if src.name.lower() != 'recipe.json' or not src.is_file():
        raise ValueError('请选择导入目录或其中的 recipe.json')
    report = dict(schema='vfxbridge.assembly/1', ok=False, recipe=_relative(src, out),
                  recipeSha256=digest(src), layers=[])
    recipe = load(src)
    if (not isinstance(recipe, dict) or recipe.get('schemaVersion') != 2
            or not isinstance(recipe.get('assets'), list) or not recipe['assets']):
        raise ValueError('需要非空的 B2P v2 导入配方')
    names, sources = set(), set()
    for asset in recipe['assets']:
        if not isinstance(asset, dict) or asset.get('kind') != 'effect':
            raise ValueError('同步预览只接受全为 effect 的分层配方，混合包请分别打开工程')
        name = asset.get('name')
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_]+', name) or name.casefold() in names:
            raise ValueError(f'无效或重复的特效层名 {name!r}')
        names.add(name.casefold())
        fps, rig = asset.get('fps'), asset.get('armature')
        if type(fps) is not int or not 1 <= fps <= 255 or not isinstance(rig, str) or not rig.strip():
            raise ValueError(f'{name} 帧率或骨架名无效')
        actions, animations = asset.get('actions'), asset.get('animations')
        if (not isinstance(actions, list) or len(actions) != 1 or not isinstance(actions[0], str)
                or not actions[0].strip() or not isinstance(animations, dict) or set(animations) != set(actions)):
            raise ValueError(f'{name} 同步预览每层需有一个动作及对应的 animations 设置')
        action = actions[0]
        policy = animations[action]
        if not isinstance(policy, dict) or policy.get('playback') not in ('loop', 'once'):
            raise ValueError(f'{name} 缺少有效播放模式')
        for key, value in [('fps', fps), ('action', action), ('playback', policy['playback'])]:
            if report.setdefault(key, value) != value:
                raise ValueError(f'{name} 的 {key} 与其他层不同，无法同步预览')

        path = inside(src.parent, resource_path(asset.get('source')))
        if path.suffix.lower() != '.blend' or not path.is_file():
            raise ValueError(f'{name} 需要导入目录中的 .blend 工程 {path}')
        if path in sources:
            raise ValueError(f'{name} 重复引用工程 {path}')
        sources.add(path)
        report['layers'].append(dict(name=name, source=_relative(path, out), armature=rig, sha256=digest(path)))
    return report


def assemble(args):
    out = args.out.expanduser().resolve()
    if out.exists():
        raise FileExistsError(f'输出目录已存在，拒绝覆盖 {out}')
    report = _plan(args.input, out)
    report['requirePacked'] = bool(getattr(args, 'require_packed', False))
    out.mkdir(parents=True, exist_ok=False)
    pending = out / 'checking.blend'
    preview = out / 'preview.blend'
    try:
        dump(out / 'job.json', report)
        print('链接特效工程', len(report['layers']), '层', report['action'], report['fps'], 'fps', flush=True)
        blender(SCRIPTS / 'assembly_scene.py', [out], out / 'blender.log')
        result = load(out / 'scene.json')
        if digest(out / report['recipe']) != report['recipeSha256']:
            raise ValueError('生成预览时配方已变化')
        for row, linked in zip(report['layers'], result['layers'], strict=True):
            if row['name'] != linked['name'] or digest(out / row['source']) != row['sha256']:
                raise ValueError(f'生成预览时工程已变化 {row["name"]}')
        if preview.exists():
            raise FileExistsError(preview)
        report.update(scene=result, preview=preview.name, previewSha256=digest(pending))
        pending.rename(preview)
        report['ok'] = True
    except Exception as exc:
        report['error'] = str(exc)
        raise
    finally:
        dump(out / 'report.json', report)
        pending.unlink(missing_ok=True)
    print('同步预览', preview, result['frames'], result['triangles'], '三角面', flush=True)
    print('编辑请打开各层的原工程，保存后重开预览。移动时请保持预览与各层的相对位置。', flush=True)
