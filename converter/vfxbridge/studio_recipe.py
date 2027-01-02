"""Recipe and pose marker handling, shared by the Blender sidebar and offline tests."""
import json
from pathlib import Path
import re


def defaults(blend, scene_name, rigs, fps):
    asset = {}
    mod = 'localart'
    if blend:
        path = Path(blend).resolve()
        recipe = path.with_name('recipe.json')
        if recipe.is_file():
            data = json.loads(recipe.read_text('utf-8-sig'))
            for item in data.get('assets', []):
                if item.get('source') and (path.parent/item['source']).resolve() == path:
                    asset = item
                    mod = data.get('mod', mod)
                    break
    kind = asset.get('kind', 'rigged' if rigs else 'static')
    if kind not in ('rigged', 'effect', 'static', 'auto-rig'):
        kind = 'rigged' if rigs else 'static'
    name = Path(blend).stem if blend else scene_name
    name = re.sub('[^A-Za-z0-9_]+', '_', name).strip('_') or 'Artwork'
    actions = asset.get('actions', [])
    return dict(name=asset.get('name') or name, mod=mod, kind=kind, fps=asset.get('fps') or round(fps),
                armature=asset.get('armature') or (rigs[0] if len(rigs)==1 else ''),
                actions=actions if isinstance(actions,str) else ','.join(actions),
                material=asset.get('materialMode', 'auto'), art=asset.get('artBase',''), meta=asset.get('metaBase',''))


def event_policy(action, rate, use_markers=True):
    """Keep sub-frame milliseconds and XYZ until the corresponding marker is moved."""
    original = json.loads(action.get('poe_events', '[]'))
    playback = action.get('poe_playback', 'once')
    if playback not in ('once', 'loop') or not isinstance(original, list):
        raise ValueError(f'无法读取动作设置 {action.name}')
    if not use_markers:
        return dict(playback=playback, events=original)
    available = list(original)
    result = []
    for marker in sorted(action.pose_markers, key=lambda m: m.frame):
        if marker.frame < 0 or not marker.name.strip():
            raise ValueError(f'事件需有名称且帧数不能为负 {action.name}')
        candidates = [e for e in available if e['name']==marker.name]
        event = dict(name=marker.name)
        if candidates:
            match = min(candidates, key=lambda e: abs(e['ms']*rate/1000-marker.frame))
            event.update(match)
            available.remove(match)
        if 'ms' not in event or round(event['ms']*rate/1000) != marker.frame:
            event['ms'] = round(marker.frame*1000/rate)
        result.append(event)
    return dict(playback=playback, events=result)


def snapshot_recipe(settings, actions, rate):
    for label, token in [('资产名', settings.asset), ('模块名', settings.mod)]:
        if not re.fullmatch(r'[A-Za-z0-9_]+', token):
            raise ValueError(f'{label}仅允许英文字母、数字与下划线')
    spec = dict(name=settings.asset, kind=settings.kind, source='source.blend', materialMode=settings.material)
    if settings.kind != 'static':
        spec['fps'] = settings.fps
    if settings.kind in ('rigged','effect'):
        if settings.armature:
            spec['armature'] = settings.armature
        if actions:
            spec['actions'] = [a.name for a in actions]
            spec['animations'] = {a.name: event_policy(a, rate, settings.markers) for a in actions}
    if settings.art:
        spec['artBase'] = settings.art
    if settings.meta:
        spec['metaBase'] = settings.meta
    return dict(schemaVersion=2, name=settings.asset, mod=settings.mod, assets=[spec])
