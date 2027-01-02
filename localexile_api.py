"""Loopback-only Local Exile integration for the gallery."""
import json
import secrets
import subprocess
import threading
import time
from zipfile import BadZipFile

import localexile as le

BASE = '/api/v1/local-exile/'


def respond(handler, obj, status=200):
    body = json.dumps(obj,ensure_ascii=False).encode()
    handler.send_response(status)
    handler.send_header('Content-Type','application/json; charset=utf-8')
    handler.send_header('Content-Length',str(len(body)))
    handler.send_header('Cache-Control','no-store')
    handler.send_header('X-Content-Type-Options','nosniff')
    handler.send_header('Cross-Origin-Resource-Policy','same-origin')
    handler.end_headers()
    if handler.command!='HEAD':
        handler.wfile.write(body)


def same_origin(handler):
    port = handler.server.server_port
    host = handler.headers.get('Host','').lower()
    return (host in (f'127.0.0.1:{port}', f'localhost:{port}') and
            handler.headers.get('Origin')=='http://'+host and
            handler.headers.get_content_type()=='application/json' and
            not handler.headers.get('Transfer-Encoding'))


class LocalApi:
    def __init__(self, integration):
        self.engine = integration
        self.tokens = {}
        self.lock = threading.Lock()

    def ticket(self,uid,action,source=None):
        now = time.monotonic()
        token = secrets.token_urlsafe(24)
        with self.lock:
            self.tokens = {k:v for k,v in self.tokens.items() if v[0]>now}
            if len(self.tokens)>=128:
                self.tokens.pop(next(iter(self.tokens)))
            self.tokens[token]=(now+600,uid,action,source)
        return token

    def take(self,uid,action,token):
        with self.lock:
            data = self.tokens.pop(token,None)
        if not data or data[0]<time.monotonic() or data[1:3]!=(uid,action):
            raise ValueError('请重新检查这个作品后再操作')
        return data[3]

    def handle(self,handler):
        route = handler.path[len(BASE):].split('/')
        if len(route)!=2 or not le.ID.fullmatch(route[0]):
            return respond(handler,{'error':'作品路径无效'},404)
        uid,action = route
        try:
            if handler.command=='POST':
                if not same_origin(handler):
                    return respond(handler,{'error':'仅接受本机画廊操作'},403)
                length = int(handler.headers.get('Content-Length','0'))
                if not 0<length<=2048:
                    return respond(handler,{'error':'请求长度无效'},413)
                body = json.loads(handler.rfile.read(length))
                if not isinstance(body,dict) or set(body)-{'token','convert'}:
                    raise ValueError('只接受检查凭据与转换选项')
            elif action not in ('status','download'):
                return respond(handler,{'error':'使用 POST 操作'},405)
            item,files = le.resolve_work(handler.server.library,uid)
            if handler.command!='POST':
                if action=='download':
                    path = le.safe(self.engine.cache,'exports/'+uid+'.zip')
                    if not path.is_file():
                        return respond(handler,{'error':'请先生成双端包'},404)
                    return handler.media(path,'modzip')
                result = self.engine.status(item,files)
                result['target'] = str(self.engine.target)
                if result['available']:
                    result['token'] = self.ticket(uid,'remove' if result['installed'] else 'check')
                return respond(handler,result)
            if action not in ('check','install','remove'):
                return respond(handler,{'error':'不支持的操作'},404)
            expected = self.take(uid,action,body.get('token'))
            if action=='check':
                result = self.engine.execute(action,item,files,trusted=body.get('convert') is True)
                result['token'] = self.ticket(uid,'install',result['sourceSha256'])
            else:
                result = self.engine.execute(action,item,files,expected=expected)
            return respond(handler,result)
        except (BadZipFile,KeyError,TypeError,RecursionError,IndexError,UnicodeError):
            return respond(handler,{'error':'清单或文件损坏，请重新转换'},400)
        except (ImportError,subprocess.SubprocessError):
            return respond(handler,{'error':'请检查本机转换器、Blender 和 .NET 10 安装'},409)
        except (OSError,ValueError,RuntimeError) as e:
            return respond(handler,{'error':str(e)[:600]},409)
