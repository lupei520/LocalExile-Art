"""Read-only browser and JSON API for the local visual-effects catalog."""
from __future__ import annotations

import argparse
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import parse_qs, urlencode, urlsplit

import catalog
try:
    from converter.vfxbridge import library as bridge_library
except ModuleNotFoundError as err:
    if err.name not in ('converter', 'converter.vfxbridge'):
        raise
    bridge_library = None

WEB = catalog.ROOT / 'web'
PREVIEWS = catalog.ROOT / 'previews'
PAGE_SIZE = 30
LINK_PAGE_SIZE = 16
STATIC = {
    '/': ('index.html', 'text/html; charset=utf-8'),
    '/favicon.svg': ('favicon.svg', 'image/svg+xml'),
    '/style.css': ('style.css', 'text/css; charset=utf-8'),
    '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
    '/favorites.js': ('favorites.js', 'text/javascript; charset=utf-8'),
}
IMAGE_TYPES = {'.webp': 'image/webp', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg'}
IMAGE_LIMIT = 12 * 1024 * 1024
SOURCE_LABELS = {'client': '客户端路径清单', 'archive': '本地导出压缩包', 'table': '数据表', 'reference': '文本引用'}
SOURCE_FILTERS = {
    'client': '''instr(sources, '"client"') > 0''',
    'archive': '''instr(sources, '"game-files.zip"') > 0''',
    'table': "refs <> '[]'",
    'reference': '''instr(sources, '"references"') > 0''',
}
TABLE_QUERY = re.compile(r'([\w.-]+)\[\s*([0-9]+|\*)\s*\](?=\s|$)')


class RequestError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def open_catalog(path):
    if not path.is_file():
        raise RequestError(503, '没有本地索引。请先运行 python catalog.py。')
    db = catalog.connect(path)
    try:
        if db.execute('PRAGMA user_version').fetchone()[0] != catalog.SCHEMA:
            raise RequestError(503, '本地索引版本不匹配。请用 python catalog.py 重建索引。')
        db.row_factory = sqlite3.Row
        return db
    except Exception:
        db.close()
        raise


def api_stats(db):
    data = json.loads(db.execute('SELECT data FROM config').fetchone()[0])
    # The internal build stamp includes an absolute path to the user's exports.
    data.pop('stamp', None)
    data['labels'] = {'families': catalog.FAMILIES, 'types': catalog.TYPES, 'sources': SOURCE_LABELS}
    return data


def page_number(raw):
    if not raw:
        return 1
    try:
        number = int(raw)
    except ValueError:
        raise RequestError(400, '页码必须是正整数。') from None
    if number < 1:
        raise RequestError(400, '页码必须是正整数。')
    return number


def effective_page(page, total, size):
    return min(page, max(1, (total + size - 1) // size))


def result_item(row):
    item = {key: row[key] for key in ('path', 'title', 'family', 'ext')}
    item['sources'] = json.loads(row['sources'])
    return item


def search(db, *, q='', family='', ext='', source='', page=1):
    q = q.strip()
    if len(q) > 512 or len(q.split()) > 24:
        raise RequestError(400, '检索词过长，请缩短检索词或直接使用资源路径。')
    if (family and family not in catalog.FAMILIES or ext and ext not in catalog.TYPES
            or source and source not in SOURCE_FILTERS):
        raise RequestError(400, '分类、格式或来源筛选无效。')
    where, values = [], []
    for field, value in (('family', family), ('ext', ext)):
        if value:
            where.append(f'{field} = ?')
            values.append(value)
    if source:
        where.append(SOURCE_FILTERS[source])
    order, order_values = 'weight,path', []
    table = TABLE_QUERY.match(q)
    if table:
        # Match a JSON string boundary, not a substring of a longer table name
        # or row number. Keep working with existing, read-only v5 indexes.
        name, index = table.groups()
        prefix = json.dumps(name, ensure_ascii=True)[:-1] + '['
        needle = prefix if index == '*' else f'{prefix}{int(index)}]"'
        where.append("refs <> '[]' AND instr(lower(refs), ?) > 0")
        values.append(needle.lower())
        q = q[table.end():].strip()
    if q:
        normalized_path = catalog.clean(q)
        if q.endswith(('/', '\\')):
            normalized_path += '/'
        term = catalog.folded(q)
        if normalized_path.startswith('metadata/'):
            # A lexical prefix range allows indexed lookups for pasted paths.
            end = normalized_path.rstrip('\U0010ffff')
            successor = ord(end[-1]) + 1
            end = end[:-1] + chr(0xE000 if successor == 0xD800 else successor)
            where.append('path >= ? AND path < ?')
            values.extend([normalized_path, end])
            order = '(path = ?) DESC,weight,path'
            order_values = [normalized_path]
        elif term:
            tokens = dict.fromkeys(filter(None, map(catalog.folded, q.split())))
            for token in tokens:
                where.append('instr(keywords, ?) > 0')
                values.append(token)
            order = '(instr(names, ?) > 0) DESC,(instr(names, ?) > 0) DESC,weight,path'
            order_values = [f' {term} ', term]
        else:
            where.append('0')
    predicate = f"WHERE {' AND '.join(where)}" if where else ''
    total = db.execute(f'SELECT count(*) FROM effects {predicate}', values).fetchone()[0]
    page = effective_page(page, total, PAGE_SIZE)
    rows = db.execute(f'''SELECT path,title,family,ext,sources FROM effects {predicate}
        ORDER BY {order} LIMIT ? OFFSET ?''', [*values, *order_values, PAGE_SIZE, (page - 1) * PAGE_SIZE])
    return {'items': [result_item(row) for row in rows], 'total': total, 'page': page, 'pageSize': PAGE_SIZE}


def relationship_page(db, path, page, *, incoming):
    selected, matched = ('owner', 'target') if incoming else ('target', 'owner')
    total = db.execute(f'SELECT count(*) FROM links WHERE {matched} = ?', (path,)).fetchone()[0]
    page = effective_page(page, total, LINK_PAGE_SIZE)
    rows = db.execute(f'''SELECT l.{selected} AS path,e.title FROM links AS l
        LEFT JOIN effects AS e ON e.path = l.{selected} WHERE l.{matched} = ?
        ORDER BY l.{selected} LIMIT ? OFFSET ?''', (path, LINK_PAGE_SIZE, (page - 1) * LINK_PAGE_SIZE))
    items = [{'path': r['path'], 'title': r['title'] or Path(r['path']).stem, 'indexed': r['title'] is not None} for r in rows]
    return {'items': items, 'total': total, 'page': page, 'pageSize': LINK_PAGE_SIZE}


def personal_preview(root, path):
    root = root.resolve()
    for suffix, mime in IMAGE_TYPES.items():
        candidate = (root / (path + suffix)).resolve()
        if candidate.is_relative_to(root) and candidate.is_file() and candidate.stat().st_size <= IMAGE_LIMIT:
            return candidate, mime
    return None


def preview_file(root, path):
    custom = personal_preview(root, path)
    if custom or root.resolve() != PREVIEWS.resolve():
        return custom
    return bridge_library.reference_image(path) if bridge_library else None


def effect(db, preview_root, path, *, in_page=1, out_page=1):
    row = db.execute('SELECT * FROM effects WHERE path = ?', (path,)).fetchone()
    incoming = relationship_page(db, path, in_page, incoming=True)
    outgoing = relationship_page(db, path, out_page, incoming=False)
    if row is None and not (incoming['total'] or outgoing['total']):
        raise RequestError(404, '这个资源路径不在当前索引或引用关系中。')
    if row is None:
        data = {'path': path, 'title': Path(path).stem, 'family': None,
                'ext': Path(path).suffix.lstrip('.'), 'sources': [], 'aliases': [], 'refs': []}
    else:
        data = result_item(row)
        data.update(aliases=json.loads(row['alias']), refs=json.loads(row['refs']))
    preview = '/api/preview?' + urlencode({'path': path}) if preview_file(preview_root, path) else None
    source = None
    if preview:
        source = 'personal' if personal_preview(preview_root, path) else 'simulation'
    return dict(data, indexed=row is not None, preview=preview, previewSource=source,
                incoming=incoming, outgoing=outgoing)


class CatalogServer(ThreadingHTTPServer):
    def __init__(self, port, db_path=catalog.DB, preview_root=PREVIEWS):
        self.db_path = Path(db_path).resolve()
        self.preview_root = Path(preview_root).resolve()
        super().__init__(('127.0.0.1', port), Handler)


class Handler(BaseHTTPRequestHandler):
    def respond(self, data, content_type, status=200):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def json(self, data, status=200):
        self.respond(json.dumps(data, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8', status)

    def do_GET(self):
        try:
            self.serve_get()
        except RequestError as exc:
            self.json({'error': str(exc)}, exc.status)
        except sqlite3.DatabaseError as exc:
            self.log_error('Cannot read catalog: %s', exc)
            self.json({'error': '无法读取本地索引，请重建后再试。'}, 503)
        except OSError as exc:
            if isinstance(exc, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
                return
            self.log_error('Cannot read local file: %s', exc)
            self.json({'error': '无法读取本地文件。'}, 500)

    def serve_get(self):
        port = self.server.server_port
        hosts = {'localhost', '127.0.0.1', f'localhost:{port}', f'127.0.0.1:{port}'}
        if self.headers.get('Host', '').lower() not in hosts:
            raise RequestError(403, '这个索引只能经本机地址访问。')
        if len(self.path) > 4096:
            raise RequestError(414, '请求地址过长。')
        try:
            url = urlsplit(self.path)
            params = parse_qs(url.query, max_num_fields=16, keep_blank_values=True, errors='strict')
        except ValueError:
            raise RequestError(400, '请求参数无效。') from None
        if url.scheme or url.netloc:
            raise RequestError(400, '请求地址无效。')
        if url.path in STATIC:
            name, mime = STATIC[url.path]
            self.respond((WEB / name).read_bytes(), mime)
            return
        if url.path not in {'/api/stats', '/api/search', '/api/effect', '/api/preview', '/api/changes'}:
            raise RequestError(404, '未找到页面或接口。')
        if any(len(values) != 1 for values in params.values()):
            raise RequestError(400, '请求参数不能重复。')

        def arg(key):
            return params.get(key, [''])[0]

        if url.path in {'/api/effect', '/api/preview'}:
            path = catalog.metadata_path(arg('path'))
            if not path:
                raise RequestError(400, '需要有效的 Metadata 资源路径。')
        if url.path == '/api/preview':
            image = preview_file(self.server.preview_root, path)
            if not image:
                raise RequestError(404, '没有为此资源配置本地预览图。')
            file, mime = image
            with file.open('rb') as handle:
                data = handle.read(IMAGE_LIMIT + 1)
            if len(data) > IMAGE_LIMIT:
                raise RequestError(404, '本地预览图超出大小限制。')
            self.respond(data, mime)
            return
        with closing(open_catalog(self.server.db_path)) as db:
            if url.path == '/api/stats':
                data = api_stats(db)
            elif url.path == '/api/search':
                data = search(db, q=arg('q'), family=arg('family'), ext=arg('ext'), source=arg('source'), page=page_number(arg('page')))
            elif url.path == '/api/changes':
                data = changes(db, kind=arg('kind'), page=page_number(arg('page')))
            else:
                data = effect(db, self.server.preview_root, path, in_page=page_number(arg('inPage')), out_page=page_number(arg('outPage')))
        self.json(data)


def changes(db, *, kind='', page=1):
    if kind and kind not in {'added', 'removed'}:
        raise RequestError(400, '变化类型无效。')
    where = 'WHERE kind = ?' if kind else ''
    values = [kind] if kind else []
    total = db.execute(f'SELECT count(*) FROM changes {where}', values).fetchone()[0]
    page = effective_page(page, total, PAGE_SIZE)
    rows = db.execute(f'''SELECT kind,path,title FROM changes {where}
        ORDER BY CASE kind WHEN 'added' THEN 0 ELSE 1 END,path LIMIT ? OFFSET ?''',
        [*values, PAGE_SIZE, (page - 1) * PAGE_SIZE])
    counts = dict(db.execute('SELECT kind,count(*) FROM changes GROUP BY kind'))
    return {'items': [{'kind':row[0], 'path':row[1], 'title':row[2]} for row in rows], 'total': total, 'page': page, 'pageSize': PAGE_SIZE,
            'added': counts.get('added', 0), 'removed': counts.get('removed', 0), 'hasBaseline': bool(api_stats(db).get('hasBaseline'))}


def main():
    parser = argparse.ArgumentParser(description='在本机浏览 LocalExile 特效路径索引')
    parser.add_argument('--port', type=int, default=8765, help='本机端口（默认 8765）')
    parser.add_argument('--db', type=Path, default=catalog.DB, help='自定义索引文件')
    parser.add_argument('--previews', type=Path, default=PREVIEWS, help='自定义本地预览图片目录')
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error('端口必须在 0 到 65535 之间。')
    try:
        with CatalogServer(args.port, args.db, args.previews) as server:
            print(f'本地特效库：http://127.0.0.1:{server.server_port}/（Ctrl+C 停止）', flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except OSError as exc:
        parser.exit(1, f'无法启动本地特效库：{exc}\n')


if __name__ == '__main__':
    main()
