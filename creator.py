"""Local Exile player works v1. Standard library only; never executes submitted files."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from localexile_api import respond, same_origin

LIMIT = 64 * 1024 * 1024
FILES = {'video': ('preview.webm', 'previewFile'), 'cover': ('cover.png', 'coverFile'),
         'blend': ('source.blend', 'blendFile')}


class Conflict(ValueError):
    """The existing project always wins."""


def check_blend(data):
    if not isinstance(data,bytes) or len(data)<32 or not data.startswith((
            b'BLENDER',bytes.fromhex('28b52ffd'),bytes.fromhex('1f8b'))):
        raise ValueError('请选择 Blender 工程')


def attach(root, uid, blend):
    """Supply a missing project without replacing the work or any existing file."""
    check_blend(blend)
    if not re.fullmatch('MOD-[A-Z0-9][A-Z0-9_-]{0,43}',uid):
        raise ValueError('作品标识无效')
    folder = Path(root).resolve()/'.local/player'/uid
    paths = [folder/name for name in ('work.json','preview.webm','cover.png')]
    if any(p.resolve()!=p or not p.is_file() for p in paths):
        raise ValueError('未找到完整的本机作品')
    if paths[0].stat().st_size>16384 or json.loads(paths[0].read_text('utf-8')).get('id')!=uid:
        raise ValueError('作品信息不符')
    if sum(p.stat().st_size for p in paths[1:])+len(blend)>LIMIT:
        raise ValueError('单件作品合计不能超过 64 MiB')
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        pending = Path(tmp)/'source.blend'
        pending.write_bytes(blend)
        try:
            # Publish only the complete file; link fails atomically on name collision.
            os.link(pending, folder/'source.blend')
        except FileExistsError as exc:
            raise Conflict('工程已经存在，已保留原文件') from exc
    return uid


def metadata(info):
    if not isinstance(info, dict):
        raise ValueError('作品信息格式错误')
    def field(key, label, default='', length=80):
        value = info.get(key, default)
        if not isinstance(value, str) or len(value) > length or not value.isprintable():
            raise ValueError(f'{label}请使用不超过 {length} 个可见字符')
        return value.strip()
    title, author = field('title', '作品名'), field('author', '作者')
    if not title or not author:
        raise ValueError('请填写作品名和作者')
    name = field('key', '作品标识', length=44).upper()
    if not name:
        name = hashlib.sha256((author+chr(0)+title).encode()).hexdigest()[:16].upper()
    if not re.fullmatch('[A-Z0-9][A-Z0-9_-]{0,43}', name):
        raise ValueError('自定义标识请以字母或数字开头，可用英文、数字、下划线和短横线')
    fps, frames, cover = (info.get(k, d) for k, d in [('fps',24), ('frames',0), ('cover',1)])
    if not all(type(v) is int for v in (fps, frames, cover)) or not (
            1 <= fps <= 120 and 1 <= cover <= frames <= fps * 600):
        raise ValueError('帧率需为 1–120，封面帧需在片内，视频限 10 分钟')
    skill = field('skill', '候选技能')
    return dict(id='MOD-'+name, titleZh=title, author=author, license='仅本机使用',
                category=field('category', '分类', length=16) or '玩家自制',
                status='本机自制', frames=[1, frames], coverFrame=cover, fps=fps,
                candidateSkillIds=[skill] if skill else [], candidate={'lookup':skill},
                relatedEffectIds=[], schemaVersion=1)


def install(root, info, video, cover, blend=None):
    """Install a local work atomically and return its stable ID. Inputs are bytes."""
    w = metadata(info)
    if len(video)+len(cover)+len(blend or b'') > LIMIT:
        raise ValueError('单件作品合计不能超过 64 MiB')
    if len(video)<32 or not video.startswith(bytes.fromhex('1a45dfa3')) or b'webm' not in video[:256].lower():
        raise ValueError('请选择 WebM 预览视频')
    if len(cover)<33 or not cover.startswith(bytes.fromhex('89504e470d0a1a0a0000000d49484452')):
        raise ValueError('请提供 PNG 封面')
    if blend is not None:
        check_blend(blend)
    directory = Path(root).resolve()/'.local/player'
    if directory.resolve()!=directory:
        raise ValueError('请使用项目内的本地作品目录')
    directory.mkdir(parents=True, exist_ok=True)
    target = directory/w['id']
    if target.exists():
        raise Conflict('此标识已存在，原作已保留。请修改作品名或自定义标识')
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        work = Path(tmp)/'item'
        work.mkdir()
        for kind,data in [('video',video),('cover',cover),('blend',blend)]:
            if data is not None:
                (work/FILES[kind][0]).write_bytes(data)
        (work/'work.json').write_text(json.dumps(w,ensure_ascii=False,indent=2),'utf-8')
        work.rename(target)
    return w['id']


def sources(root):
    directory = root/'.local/player'
    if directory.resolve()!=directory:
        return
    for folder in sorted(directory.glob('MOD-*')):
        try:
            path = folder/'work.json'
            if (not re.fullmatch('MOD-[A-Z0-9][A-Z0-9_-]{0,43}',folder.name) or
                    path.resolve()!=path or path.stat().st_size>16384):
                continue
            w=json.loads(path.read_text('utf-8'))
            if not isinstance(w,dict) or w.get('id')!=folder.name or w.get('schemaVersion')!=1:
                continue
            for filename,field in FILES.values():
                f=folder/filename
                if f.resolve()!=f:
                    raise ValueError('不支持文件链接')
                w[field]=f.relative_to(root).as_posix()
            yield w,w['fps']
        except (ValueError,KeyError,OSError,RuntimeError):
            continue


def receive(handler,root):
    match = re.fullmatch('/api/v1/player-works/(MOD-[A-Z0-9][A-Z0-9_-]{0,43})/blend', handler.path)
    if handler.path!='/api/v1/player-works' and not match:
        return handler.send_error(404)
    if not same_origin(handler):
        # On Windows, closing with a pending large POST can reset the connection before
        # the caller reads the 403. Drain a bounded fixed-length body without decoding it.
        raw = handler.headers.get('Content-Length','')
        if not handler.headers.get('Transfer-Encoding') and re.fullmatch('[0-9]{1,8}',raw):
            remaining = int(raw)
            if remaining<=LIMIT*4//3+16384:
                handler.connection.settimeout(5)
                try:
                    while remaining:
                        part=handler.rfile.read(min(remaining,65536))
                        if not part:
                            break
                        remaining-=len(part)
                except OSError:
                    pass
        return respond(handler,{'error':'请通过本机画廊导入'},403)
    try:
        size=int(handler.headers.get('Content-Length','0'))
        if not 0<size<=LIMIT*4//3+16384:
            return respond(handler,{'error':'单件作品合计不能超过 64 MiB'},413)
        obj=json.loads(handler.rfile.read(size))
        def decode(key):
            return base64.b64decode(obj[key],validate=True)
        if match:
            uid=attach(root,match[1],decode('blend'))
        else:
            uid=install(root,obj['info'],decode('video'),decode('cover'),decode('blend') if 'blend' in obj else None)
    except (KeyError,TypeError,AttributeError,json.JSONDecodeError,UnicodeError,RecursionError):
        return respond(handler,{'error':'请检查作品信息和文件格式'},400)
    except Conflict as e:
        return respond(handler,{'error':str(e)},409)
    except ValueError as e:
        return respond(handler,{'error':str(e)},400)
    except OSError:
        return respond(handler,{'error':'无法保存，请检查重复标识和本机目录权限'},409)
    with handler.server.library.lock:
        handler.server.library.stamp=-10
    respond(handler,{'id':uid,'url':'/?work='+uid},201)
