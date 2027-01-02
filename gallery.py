"""Local Blender gallery. Only exact files named by a work manifest can be served."""
from __future__ import annotations

import argparse
import creator
import localexile
import localexile_api
import errno
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import re
import threading
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
try:
    import browse
except ModuleNotFoundError as err:
    if err.name not in ('browse', 'catalog'):
        raise
    browse = None

bridge_library = browse.bridge_library if browse else None
if not bridge_library:
    try:
        from converter.vfxbridge import library as bridge_library
    except ModuleNotFoundError:
        pass

STATIC = {'/gallery':('gallery.html','text/html'), '/gallery/':('gallery.html','text/html'),
          '/gallery.css':('gallery.css','text/css'), '/gallery.js':('gallery.js','text/javascript'),
          '/sigil.svg':('sigil.svg','image/svg+xml')}
FORMATS = {'video':('previewFile','.webm','video/webm'), 'cover':('coverFile','.png','image/png'),
           'blend':('blendFile','.blend','application/octet-stream')}
PRIORITY = ['VFX-001','SP-G0000','SP-G0301','VFX-004','SP-G0008','VFX-005','SP-G0850',
            'SP-G0581','SP-G0292','SP-G0300','SP-G0298','SP-G0161','VFX-003','SP-G0007','VFX-002','SP-G0571']
STARTS={'shatterlight':[1,9,25,41],'cinder':[1,13,21,53,65],'rainline':[1,11,21,33,49],'tidal':[1,21,43,69,87]}
INKS={'ember':'火焰','fire':'火焰','ice':'冰霜','tide':'冰霜','storm':'雷电','volt':'雷电','void':'混沌','steel':'刀光','bone':'骸骨','blood':'鲜血','prism':'能量','nature':'自然','venom':'毒素','gold':'神圣'}


def _instance_id():
    # Reuse the same browser origin (and its favourites) only for this checkout and server code.
    h = sha256(str(ROOT).encode())
    h.update(str(localexile.DEFAULT_GAME).encode())
    for mod in (__file__, creator.__file__, localexile.__file__, localexile_api.__file__, bridge_library.__file__ if bridge_library else None, browse.__file__ if browse else None):
        if mod:
            h.update(Path(mod).read_bytes())
    return h.hexdigest().encode('ascii')


INSTANCE = _instance_id()


def load_sources():
    yield from creator.sources(ROOT)
    # The score can grow while a set of renders is in flight. Only ready files appear.
    packs = sorted((ROOT/'public/art/spells').glob('*/works.json'))
    for rel in ('public/art/works.json', *packs, 'art/vfx/works.json','art/spells/works.json','.local/spells/works.json'):
        path=ROOT/rel
        if path.is_file():
            try:
                manifest=json.loads(path.read_text('utf-8-sig'))
                for work in manifest['works']:
                    yield work, manifest.get('preview',{}).get('fps',24)
            except (KeyError, ValueError, OSError, TypeError):
                continue
    if (ROOT/'art/spells/ledger.py').is_file():
        try:
            from art.spells.ledger import read_score
            for work in read_score():
                yield work,24
        except (OSError,ValueError,ImportError,KeyError):
            pass


def allowed_file(raw, suffix):
    if not isinstance(raw,str) or not raw:return None
    p=(ROOT/raw).resolve()
    if p.suffix.lower()!=suffix or not any(p.is_relative_to(ROOT/r) for r in ('.local/spells','.local/vfx','public/art','.local/player')):
        return None
    if p.is_file() and p.stat().st_size>0:return p
    return None


def normalize(work, fps):
    key=work['id']
    if not re.fullmatch('[A-Z0-9_-]{2,70}',key): return None
    files={k:allowed_file(work.get(field),suffix) for k,(field,suffix,_) in FORMATS.items()}
    if not files['video'] or not files['cover']:return None
    if files['video'].is_relative_to(ROOT/'.local/spells') and not files['video'].with_name('ready.json').is_file():return None
    category=work.get('category','其他');candidate=work.get('candidate',{}) or {}
    tags=[category,INKS.get(work.get('ink')),{'火球':'火焰','落雷':'雷电','连锁':'雷电','光环':'增益'}.get(category)]
    if candidate.get('boss'):tags.append('首领')
    if key.startswith('MOD-'):tags.append('玩家自制')
    if work.get('motion')=='fireball':tags.extend(['投射物','爆破'])
    if work.get('generator')=='cinder':tags.extend(['投射物','爆破'])
    frames=work.get('frames',[1,64]);last=int(frames[1])-int(frames[0])+1
    labels=work.get('stages',[]);points=work.get('stageStarts') or STARTS.get(work.get('generator'),[])
    markers=list(zip(points,labels)) or [v for v in work.get('markers',[]) if isinstance(v,(tuple,list)) and len(v)==2]
    ids=work.get('candidateSkillIds',[])
    lookup=candidate.get('lookup') or (work.get('titleEn','').split(' of ')[0] if ids else '')
    revision=max(f.stat().st_mtime_ns for f in files.values() if f)
    data=dict(id=key,zh=work['titleZh'],en=work.get('titleEn',''),category=category,
              tags=list(dict.fromkeys(x for x in tags if x)),frames=last,fps=int(fps),
              cover=int(work.get('coverFrame',max(1,last//2))),markers=markers,labels=labels,
              author=work.get('author') or '署名待确认',license=work.get('license') or '许可待确认',
              status=work.get('status','待验收'),lookup=lookup,boss=candidate.get('boss',''),
              aliases=[str(x) for x in [*ids,candidate.get('skillZh'),candidate.get('skillEn'),candidate.get('alias')] if x],
              reason=candidate.get('reason',''),version=work.get('version',''),
              media={k:f'/media/{key}/{k}?v={revision}' for k,f in files.items() if f})
    return data,files


class Library:
    def __init__(self):
        self.lock=threading.Lock();self.stamp=-1;self.works=[];self.files={}

    def refresh(self):
        with self.lock:
            if time.monotonic()-self.stamp < 4:return
            data={};paths={}
            candidates=bridge_library.candidate_paths() if bridge_library else {}
            for work,fps in load_sources():
                try:result=normalize(work,fps)
                except (TypeError,ValueError,OSError,IndexError,KeyError,AttributeError):continue
                if not result:continue
                item,files=result;uid=item['id']
                if uid in candidates:item['path']=candidates[uid]
                if bridge_library:bridge_library.attach(item,files,state=ROOT/'.local/bridge')
                data[uid]=item
                for fmt,f in files.items():
                    if f:paths[f'/media/{uid}/{fmt}']=(f,fmt)
            ranks={'ART-'+name:i for i,name in enumerate(PRIORITY)}
            self.works=sorted(data.values(),key=lambda item:ranks.get(item['id'],100))
            self.related={item['path']:{'id':item['id'],'title':item['zh']} for item in self.works if item.get('path')}
            self.files=paths;self.stamp=time.monotonic()


def byte_range(value,size):
    if not value:return 0,size-1
    m=re.fullmatch(r'bytes=(\d{0,18})-(\d{0,18})',value.strip())
    if not m or not any(m.groups()):raise ValueError
    a,b=m.groups();start=int(a) if a else max(0,size-int(b));end=min(size-1,int(b)) if a and b else size-1
    if start>end:raise ValueError
    return start,end


class GalleryHandler(browse.Handler if browse else BaseHTTPRequestHandler):
    def json(self, data, status=200):
        if isinstance(data,dict) and 'preview' in data:
            lib=self.server.library
            lib.refresh()
            data['relatedWork']=lib.related.get(data['path'])
        super().json(data,status)

    def log_message(self, fmt, *args):
        if len(args)>1 and str(args[1]) not in ('200','206','304'):super().log_message(fmt,*args)

    def do_GET(self):
        try:self.route()
        except (BrokenPipeError, ConnectionResetError,ConnectionAbortedError):pass
        except OSError:self.send_error(404)

    def do_HEAD(self):self.do_GET()

    def do_POST(self):
        if self.path.startswith(localexile_api.BASE):
            return self.server.mods.handle(self)
        return creator.receive(self,ROOT)

    def route(self):
        port=self.server.server_port
        if self.headers.get('Host','').lower() not in ('localhost','127.0.0.1',f'localhost:{port}',f'127.0.0.1:{port}'):
            return self.send_error(403)
        if len(self.path)>4096:return self.send_error(414)
        try:url=urlsplit(self.path)
        except ValueError:return self.send_error(400)
        if url.scheme or url.netloc:return self.send_error(400)
        path=url.path
        if path.startswith(localexile_api.BASE):
            return self.server.mods.handle(self)
        if path.startswith('/api/v1/player-works/'):
            uid=path.rsplit('/',1)[1]
            if path!='/api/v1/player-works/'+uid or not uid.startswith('MOD-'):
                return self.send_error(404)
            try:
                item,_=localexile.resolve_work(self.server.library,uid)
            except ValueError:
                return localexile_api.respond(self,{'error':'没有找到作品'},404)
            return localexile_api.respond(self,{'schemaVersion':1,'item':item,'url':'/?work='+uid})
        if path=='/api/gallery-instance':
            return self.content(INSTANCE, 'text/plain')
        if path=='/': path='/gallery'
        if path in STATIC:
            name,mime=STATIC[path]
            return self.content((ROOT/'web'/name).read_bytes(),mime+'; charset=utf-8')
        if path=='/api/gallery':
            lib=self.server.library;lib.refresh()
            return self.content(json.dumps({'items':lib.works,'catalog':bool(browse and self.server.db_path.exists())},ensure_ascii=False).encode(),'application/json; charset=utf-8')
        if path.startswith('/media/'):
            lib=self.server.library
            if path not in lib.files:lib.refresh()
            entry=lib.files.get(path)
            if not entry:return self.send_error(404)
            return self.media(*entry)
        if browse and self.command=='GET':
            if path=='/catalog':self.path='/'+('?' + url.query if url.query else '')
            return super().do_GET()
        self.send_error(404)

    def content(self, data,mime):
        self.send_response(200);self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy',"default-src 'self'; media-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.end_headers()
        if self.command!='HEAD':self.wfile.write(data)

    def media(self,path,kind):
        with path.open('rb') as stream:
            size=path.stat().st_size;ran=self.headers.get('Range')
            try:a,b=byte_range(ran,size)
            except ValueError:
                self.send_response(416);self.send_header('Content-Range',f'bytes */{size}');self.end_headers();return
            self.send_response(206 if ran else 200)
            if ran:self.send_header('Content-Range',f'bytes {a}-{b}/{size}')
            mime='application/zip' if kind=='modzip' else FORMATS[kind][2] if kind in FORMATS else bridge_library.MEDIA[kind][1]
            self.send_header('Content-Type',mime);self.send_header('Accept-Ranges','bytes')
            self.send_header('Content-Length',str(b-a+1));self.send_header('Cross-Origin-Resource-Policy','same-origin')
            self.send_header('Cache-Control','private, max-age=86400');self.send_header('X-Content-Type-Options','nosniff')
            if kind=='modzip':
                self.send_header('Content-Disposition',f'attachment; filename="{path.stem}-LocalExile.zip"')
            elif kind in ('blend','rig','package'):
                suffix={'blend':'.blend','rig':'-roundtrip.blend','package':'-native.zip'}[kind]
                self.send_header('Content-Disposition',f'attachment; filename="{self.path.split("/")[2]}{suffix}"')
            self.end_headers()
            if self.command=='HEAD':return
            stream.seek(a);left=b-a+1
            while left:
                chunk=stream.read(min(256*1024,left))
                if not chunk:break
                self.wfile.write(chunk);left-=len(chunk)


class GalleryServer(ThreadingHTTPServer):
    request_queue_size=64
    # Windows SO_REUSEADDR can silently bind a second live listener to the same address.
    allow_reuse_address = sys.platform != 'win32'
    def __init__(self,port):
        self.library=Library()
        self.mods=localexile_api.LocalApi(localexile.Integration(ROOT))
        if browse:
            self.db_path=browse.catalog.DB;self.preview_root=browse.PREVIEWS
        super().__init__(('127.0.0.1',port),GalleryHandler)


def open_server(port, reuse):
    if not reuse or port == 0:
        return GalleryServer(port), port
    for candidate in range(port, min(65536, port+10)):
        try:
            return GalleryServer(candidate), candidate
        except OSError as e:
            if e.errno != errno.EADDRINUSE and getattr(e, 'winerror', None) != 10048:
                raise
        con = HTTPConnection('127.0.0.1', candidate, timeout=1)
        try:
            con.request('GET', '/api/gallery-instance')
            response = con.getresponse()
            if response.status == 200 and response.read(len(INSTANCE)+1) == INSTANCE:
                return None, candidate
        except (OSError, HTTPException):
            pass
        finally:
            con.close()
    return GalleryServer(0), 0


if __name__=='__main__':
    ap=argparse.ArgumentParser(description='LocalExile-Art 原创动画画廊')
    ap.add_argument('--port',type=int,default=8787);ap.add_argument('--open',action='store_true')
    ap.add_argument('--check-ui',action='store_true',help=argparse.SUPPRESS)
    args=ap.parse_args()
    server, port = open_server(args.port, args.open or args.check_ui)
    url=f'http://127.0.0.1:{server.server_port if server else port}/'
    print(url,flush=True)
    if args.open and not args.check_ui:
        import webbrowser
        webbrowser.open(url)
    if server is None:
        raise SystemExit(0)
    with server:
        if args.check_ui:
            server.library.refresh()
            print('Gallery ready', len(server.library.works))
            raise SystemExit(0)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
