"""Local Exile preview mods. Game writes are explicit, via the installed Waypoint API only."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
TOOL = ROOT/'tools/LocalExileMod'
DEFAULT_GAME = Path(os.environ.get('LOCAL_EXILE_ROOT') or ROOT.parent/'local exile').expanduser().resolve()
MAX_BYTES = 64 * 1024**2
ID = re.compile(r'(?:ART-(?:VFX-[0-9]{3}|SP-G[0-9]{4})|MOD-[A-Z0-9][A-Z0-9_-]{0,43})')


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024**2), b''):
            h.update(chunk)
    return h.hexdigest()


def identity(uid):
    if not isinstance(uid, str) or not ID.fullmatch(uid):
        raise ValueError('请选择有效的原创作品编号')
    key = hashlib.sha256(uid.encode('ascii')).hexdigest()[:12]
    # Waypoint recognises Mods/<last hyphenated segment> as a package namespace.
    cmd = 'vfx' + (uid.split('-')[-1].lower() if uid.startswith('ART-') else 'm'+key[:10])
    return 'exileart-'+key+'-localart', cmd


def asset_name(uid):
    identity(uid)
    return uid.replace('-', '_') if uid.startswith('ART-') else 'MOD_' + identity(uid)[0].split('-')[1].upper()


def read(path):
    return json.loads(path.read_text('utf-8-sig'))


def write(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2)+'\n', 'utf-8')
    tmp.replace(path)


def safe(root, rel):
    path = root/rel
    if not path.is_relative_to(root) or path.resolve() != path:
        raise ValueError('不接受目录链接或外部路径')
    return path


def run(args, *, env=None, timeout=120):
    p = subprocess.run(list(map(str,args)), cwd=ROOT, env=env, capture_output=True,
                       encoding='utf-8', errors='replace', timeout=timeout)
    if p.returncode:
        raise ValueError((p.stderr.strip() or p.stdout.strip() or '工具执行失败')[-1200:])
    return p.stdout.strip()


def game_files(game):
    host = game/'Client/nativemods-host'
    server = game/'src/GameServer.Gateway/bin'
    choices = [server/x for x in ('Debug/net10.0', 'Release/net10.0', 'Debug/net10.0/win-x64', 'Release/net10.0/win-x64')]
    candidates = [p for p in [*choices, game, game/'Server'] if (p/'GameServer.Gateway.dll').is_file()]
    rules = game/'Modules/Core/Game/bin/game.dll'
    if not shutil.which('dotnet') or not (host/'LocalExile.Client.Waypoint.dll').is_file():
        raise ValueError('需要 .NET 10 SDK 和 Local Exile 客户端的 LECE / Waypoint 组件')
    if not candidates or not rules.is_file():
        raise ValueError('请先构建 Local Exile 的 Gateway 和 Game 模块')
    return host, max(candidates, key=lambda d:(d/'GameServer.Gateway.dll').stat().st_mtime_ns), rules


def waypoint(cache, game, target, action, mod_id, package):
    host, gateway, rules = game_files(game)
    files = [TOOL/'LocalExileMod.csproj', TOOL/'Program.cs', *host.glob('LocalExile.Client.*.dll'),
             *gateway.glob('GameServer.*.dll'), *gateway.glob('Microsoft.CodeAnalysis*.dll')]
    key = hashlib.sha256(str([(str(f),f.stat().st_mtime_ns,f.stat().st_size) for f in files]).encode()).hexdigest()[:16]
    folder = safe(cache, 'sdk/'+key)
    helper = folder/'out/LocalExileMod.dll'
    if not (folder/'ready').is_file() or not helper.is_file():
        folder.mkdir(parents=True, exist_ok=True)
        run(['dotnet','build',TOOL/'LocalExileMod.csproj','--artifacts-path',folder/'obj',
             '-o',folder/'out','-p:LeHost='+str(host),'-p:LeGateway='+str(gateway),'--nologo','-v:q'])
        (folder/'ready').touch()
    text = run(['dotnet', helper, action, mod_id, package, target, rules])
    result = json.loads(text.splitlines()[-1])
    if result['id'] != mod_id or result['action'] != action:
        raise ValueError('Waypoint 返回了不同的 Mod 标识或操作')
    return result


def check_effect(doc, uid, item):
    """Allow only exported localart layers, never files/scripts from a supplied mod."""
    prefix = asset_name(uid)
    base = 'Metadata/Effects/Mods/localart/'
    art = 'Art/Models/Mods/localart/'
    layers, roots = [], []
    if doc['mod'] != 'localart' or not 1 <= len(doc['assets']) <= 64:
        raise ValueError('需要 localart 命名空间的动画特效包（1–64 层）')
    duration = round(1000*item['frames']/item['fps'])
    if not 0 < duration <= 600000:
        raise ValueError('预览时长必须在 10 分钟以内')
    for i, a in enumerate(doc['assets'], 1):
        name = f'{prefix}_{i:02d}'
        if (a['name'] != name or a['kind'] != 'effect' or a['fps'] != item['fps'] or
                a['metaBase'] != base[:-1] or a['artBase'] != art+name or a.get('error') or
                a['verification']['ok'] is not True or a['verification'].get('errors')):
            raise ValueError('原生包层名、帧率或验证记录与作品不符，请重新转换')
        clips = a['animations']
        if (len(clips) != 1 or clips[0]['index'] != 0 or clips[0]['name'] != 'play' or
                clips[0]['playback'] != 'once' or clips[0].get('events') or
                abs(clips[0]['duration_ms']-duration)>1):
            raise ValueError('原生动作与预览片长不匹配，请核对工程时间轴、帧率和视频')
        layers.append(base+name+'.ao')
        roots.append(art+name+'/')
    names = {r['path'] for r in doc['files']}
    if not set(layers) <= names:
        raise ValueError('缺少特效入口 .ao')
    for ref in names - set(layers):
        if not ref.startswith(tuple(roots)) or not ref.endswith(('.amd','.ast','.sm','.smd','.smd.header','.dds','.dds.header','.mat')):
            raise ValueError('仅支持本作品的模型、动作、材质和贴图')
    for folder in roots:
        stem = folder + folder.split('/')[-2]
        if not all(stem+ext in names for ext in ['.ast','.amd','.sm','.smd','.smd.header']):
            raise ValueError('原生包缺少模型或动作')
    return layers, duration


def compact(payload, doc):
    # Mat files are UTF-16LE JSON. Only redirect byte-identical pairs including the sidecar.
    hashes = {r['path']:r['sha256'] for r in doc['files']}
    shared, remap = {}, {}
    for ref in sorted(hashes):
        if ref.endswith('.dds'):
            pair = hashes[ref], hashes[ref+'.header']
            remap[ref] = shared.setdefault(pair, ref)

    def rewrite(node):
        if isinstance(node, dict):
            return {k:rewrite(v) for k,v in node.items()}
        if isinstance(node, list):
            return [rewrite(v) for v in node]
        if isinstance(node,str) and node.lower().endswith('.dds'):
            if node not in remap:
                raise ValueError('材质缺少原生包内的贴图')
            return remap[node]
        return node
    for ref in hashes:
        if ref.endswith('.mat'):
            f = payload/ref
            source = f.read_bytes()
            encoding = 'utf-16' if source.startswith(b'\xff\xfe') else 'utf-16-le'
            before = json.loads(source.decode(encoding))
            after = rewrite(before)
            if after != before:
                f.write_bytes(json.dumps(after, separators=(',',':'),ensure_ascii=False).encode(encoding))
    for src,dst in remap.items():
        if src != dst:
            (payload/src).unlink()
            (payload/(src+'.header')).unlink()
    return len(remap)-len(shared)


def assemble(native, item, package):
    from converter.vfxbridge.importer import _unpack
    from converter.vfxbridge.bundles import validate_files
    uid = item['id']
    mod_id, command = identity(uid)
    with ZipFile(native) as z:
        if len(z.infolist()) > 10000 or sum(i.file_size for i in z.infolist()) > MAX_BYTES+6*1024**2:
            raise ValueError('原生包太大，请在 Blender 精简工程后重试')
    scratch = package.parent/'native'
    scratch.mkdir()
    _unpack(native, scratch)
    doc = validate_files(scratch)
    layers, duration = check_effect(doc, uid, item)
    package.mkdir()
    payload = package/'client'
    (scratch/'payload').rename(payload)
    saved = compact(payload, doc)
    manifest = dict(id=mod_id, name='LocalExile-Art · '+uid, description='Local preview /'+command,
                    author=item['author'], version='1.0.0', kind='script', enabled=True, depends=['Game'],
                    nativeClient=dict(required=True, sdkVersionRange='>=1.9.0 <2.0.0',
                                      supportedBuilds=['3.29.3c','3.29.3d'], payloadDir='client',
                                      overlays=layers, replaces=[], rawAccess=False))
    write(package/'mod.json', manifest)
    script = (TOOL/'Preview.cs.in').read_text('utf-8')
    for key,val in [('COMMAND',command),('WORK',uid),('SECONDS',str(duration/1000)),
                    ('LAYERS',', '.join(json.dumps(x) for x in layers))]:
        script = script.replace('@'+key+'@',val)
    (package/'Server').mkdir()
    (package/'Server/Preview.cs').write_text(script,'utf-8')
    return dict(id=uid, mod=mod_id, command='/'+command, layers=layers, durationMs=duration,
                savedPairs=saved, fileCount=doc['fileCount']-2*saved+2, sourceSha256=sha(native))


def deployed(target, mod_id):
    ledger = safe(target, 'Client/Mods/.nativemods-ledger.json')
    records = read(ledger)['mods'] if ledger.exists() else []
    match = [m for m in records if m['id'].casefold()==mod_id.casefold()]
    if len(match)>1:
        raise ValueError('Waypoint 中存在重复安装记录')
    return match[0] if match else None


def check_install(target, mod_id):
    record = deployed(target, mod_id)
    if not record or record['id'] != mod_id or not record['files']:
        raise ValueError('没有找到完整的 Waypoint 安装记录')
    roots = {'client':safe(target,'Client/Mods/'+mod_id), 'server':safe(target,'Mods/Binaries/'+mod_id)}
    wanted = set()
    for row in record['files']:
        path = safe(roots[row['area']],row['relativePath'])
        if not path.is_file() or path.stat().st_size!=row['sizeBytes'] or sha(path)!=row['sha256']:
            raise ValueError('安装文件已变化，请保留现场后在 Waypoint 管理：'+path.name)
        wanted.add(path)
    actual = {f for base in roots.values() for f in base.rglob('*') if f.is_file()}
    if actual != wanted:
        raise ValueError('安装目录还有其他文件，保留现场，请在 Waypoint 检查')
    if not (roots['server']/'Server/Preview.cs').is_file() or not (roots['client']/'manifest.json').is_file():
        raise ValueError('缺少服务端试放脚本或客户端资源索引')
    return record


def native_for(cache, item, files):
    src = files.get('blend')
    if not src or not src.is_file():
        raise ValueError('仅有视频不能在游戏中播放，请附上自己的 .blend 工程')
    if files.get('package'):
        return files['package']
    folder = safe(cache, 'converted/'+item['id'])
    receipt = folder/'source.json'
    if receipt.is_file():
        link = read(receipt)
        path = safe(folder, link['build']+'/native.zip')
        if sha(src)==link['source'] and path.is_file() and sha(path)==link['native']:
            return path
    return None


def convert(cache, item, files, game):
    src = files['blend']
    before = sha(src)
    folder = safe(cache, 'converted/'+item['id'])
    folder.mkdir(parents=True, exist_ok=True)
    name = 'b'+os.urandom(6).hex()
    out = folder/name
    folder_cli = ROOT/'converter'
    env = dict(os.environ, PYTHONPATH=str(folder_cli))
    env.setdefault('EXILE_B2P', str(game/'Vyraks-Arena/tools/blender_to_poe'))
    env.setdefault('EXILE_PIPELINE',str(game/'Client/nativemods-host/LocalExile.Client.AssetPipeline.exe'))
    run([sys.executable, '-X', 'utf8', '-m', 'vfxbridge', 'export', '--input',src, '--out',out,
         '--kind','animated','--name',asset_name(item['id']),'--mod','localart'],env=env,timeout=10800)
    if sha(src)!=before:
        raise ValueError('转换期间工程发生了变化，请重试')
    native = out/'native.zip'
    check_effect(read(out/'b2p-manifest.json'), item['id'], item)
    write(folder/'source.json',dict(build=name,source=before,native=sha(native)))
    return native


def lock_paths(target, mod_id):
    for rel in ('Client/Mods/', 'Mods/Binaries/'):
        if safe(target, rel+mod_id).exists():
            raise ValueError('此标识的目录已存在，未覆盖。请先在原工具中移除旧版')
    if deployed(target, mod_id):
        raise ValueError('Waypoint 已安装同名 Mod，请先移除旧版')


def install_stamp(cache, target, uid):
    key = hashlib.sha256(os.path.normcase(str(target)).encode()).hexdigest()[:20]
    return safe(cache,'installed/'+key+'/'+uid+'.json')


def archive(package, cache, report):
    dest = safe(cache, 'exports/'+report['id']+'.zip')
    dest.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        path = Path(tmp)/'art.zip'
        with ZipFile(path,'x',ZIP_DEFLATED) as z:
            for f in sorted(package.rglob('*')):
                if f.is_file():
                    z.write(f,f.relative_to(package).as_posix())
        with ZipFile(path) as z:
            if z.testzip() is not None:
                raise ValueError('Mod 压缩包校验失败')
        path.replace(dest)
    return dest


class Integration:
    """One configured game per process. HTTP inputs never select a path or executable."""
    def __init__(self, root=ROOT, game=DEFAULT_GAME, *, target=None):
        self.root = Path(root).resolve()
        self.cache = safe(self.root, '.local/localexile')
        self.game = Path(game).resolve()
        self.target = Path(target).resolve() if target else self.game
        self.lock = threading.Lock()

    def status(self, item, files):
        uid = item['id']
        mod_id, cmd = identity(uid)
        state = dict(id=uid, mod=mod_id, command='/'+cmd, installed=False,
                     hasBlend=bool(files.get('blend')), hasNative=False, available=False)
        try:
            game_files(self.game)
            state['available'] = True
            stamp = install_stamp(self.cache,self.target,uid)
            if stamp.exists() and deployed(self.target,mod_id):
                state['installed'] = True
            if state['hasBlend']:
                state['hasNative'] = bool(native_for(self.cache,item,files))
        except (OSError, ValueError, KeyError, TypeError) as e:
            state['reason'] = str(e)
        return state

    def execute(self, action, item, files, *, trusted=False, expected=None):
        if not self.lock.acquire(blocking=False):
            raise ValueError('正在处理其他作品，请稍后再试')
        try:
            return self._execute(action, item, files, trusted=trusted, expected=expected)
        finally:
            self.lock.release()

    def _execute(self, action, item, files, *, trusted, expected):
        uid = item['id']
        mod_id, cmd = identity(uid)
        if action not in ('check','export','install','remove','trial'):
            raise ValueError('未知操作')
        cache = safe(self.root, '.local/localexile')
        cache.mkdir(parents=True, exist_ok=True)
        game_files(self.game)
        target = self.target
        stamp = install_stamp(cache, target, uid)
        if action == 'remove':
            if not stamp.is_file():
                raise ValueError('此工具没有安装记录，已保留原目录')
            record = check_install(target, mod_id)
            if read(stamp) != record:
                raise ValueError('安装记录已变化，请从 Waypoint 管理')
            waypoint(cache,self.game,target,'remove',mod_id,'-')
            lock_paths(target,mod_id)
            stamp.unlink()
            return dict(id=uid,action=action,mod=mod_id)
        native = native_for(cache,item,files)
        if not native:
            if not trusted:
                raise ValueError('需要用 Blender 转换可信工程。请在本机运行带 --convert 的导出命令')
            native = convert(cache,item,files,self.game)
        with tempfile.TemporaryDirectory(dir=cache, prefix='stage-') as tmp:
            package = Path(tmp)/mod_id
            report = assemble(native,item,package)
            report['action'] = action
            if expected is not None and report['sourceSha256']!=expected:
                raise ValueError('原生包已变更，请重新检查')
            if action in ('trial','export'):
                target = Path(tmp)/'local-exile'
                target.mkdir()
            lock_paths(target,mod_id)
            result = waypoint(cache,self.game,target,'install' if action in ('trial','install') else 'audit',mod_id,package)
            report.update(compiledBytes=result['compiledBytes'],warnings=result['warnings'])
            if action in ('trial','install'):
                record = check_install(target,mod_id)
                if action == 'trial':
                    waypoint(cache,self.game,target,'remove',mod_id,'-')
                    lock_paths(target,mod_id)
                    report['removed'] = True
                else:
                    write(stamp, record)
            if action in ('check','export','trial'):
                report['zip'] = archive(package,cache,report).name
            return report


def resolve_work(library,uid):
    identity(uid)
    library.refresh()
    with library.lock:
        item = next((w for w in library.works if w['id']==uid),None)
        if not item:
            raise ValueError('作品不存在，请先导入到画廊')
        files = {k:library.files['/media/'+uid+'/'+k][0] for k in ('blend','package')
                 if '/media/'+uid+'/'+k in library.files}
    return item, files


def main():
    import gallery
    ap = argparse.ArgumentParser(description='Local Exile · 生成、验证或安装原创试放 Mod')
    ap.add_argument('action',choices=['check','export','trial','install','remove'])
    ap.add_argument('id',help='ART-VFX-001 或 MOD- 开头的玩家作品编号')
    ap.add_argument('--game',type=Path,default=DEFAULT_GAME,help='Local Exile 根目录')
    ap.add_argument('--convert',action='store_true',help='允许 Blender 读取和转换自己信任的本地工程')
    args = ap.parse_args()
    integration = Integration(game=args.game)
    uid = args.id.upper()
    try:
        item, files = ({'id':uid}, {}) if args.action=='remove' else resolve_work(gallery.Library(),uid)
        result = integration.execute(args.action,item,files,trusted=args.convert)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        if 'zip' in result:
            print('双端包：', integration.cache/'exports'/result['zip'])
    except (ValueError,KeyError,OSError,RuntimeError,TypeError,BadZipFile,subprocess.SubprocessError,ImportError) as e:
        print('操作未完成：',e,file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
