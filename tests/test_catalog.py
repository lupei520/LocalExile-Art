from contextlib import closing, redirect_stdout
from http.client import HTTPConnection
from io import StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen
from zipfile import ZipFile

import browse
import catalog


FIREBALL = 'metadata/effects/spells/fireball/fireball_new2.ao'
BEAM = 'metadata/miscellaneous/beam_example.ao'
OWNER = 'metadata/monsters/test/model.ot'
GRAPH = 'metadata/effects/spells/fireball/core.fxgraph'
TRAIL = 'metadata/effects/spells/fireball/trail.trl'
EMITTER = 'metadata/effects/spells/fireball/flame.pet'
GROUND = 'metadata/effects/ground/mist.ao'


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.db_path = cls.root / 'catalog.sqlite'
        cls.preview_root = cls.root / 'previews'
        cls.image = cls.preview_root / (FIREBALL + '.webp')
        cls.image.parent.mkdir(parents=True)
        cls.image.write_bytes(b'preview asset fixture')
        source = cls.root / 'data'
        tables = source / 'tables'
        tables.mkdir(parents=True)
        cls.table(tables, 'MiscAnimated', [{'AOFile': BEAM, 'Id': 'TestBeam'}])
        cls.table(tables, 'MiscBeams', [None, {'MiscAnimated': 0}, {'MiscAnimated': True}])
        cls.table(tables, 'Projectiles', [{'AOFile': FIREBALL, 'Id': 'Fireball'}])
        cls.table(tables, 'SyntheticGraph', [{'Graph': GRAPH, 'Id': 'CoreGraph'}])
        cls.table(tables, 'EffectsTest', [None, {'Parts': [GRAPH, EMITTER, GRAPH]}] + [None] * 8 + [{'Parts': [TRAIL, GRAPH]}])
        cls.table(tables, 'MoreEffectsTest', [None, {'Parts': [GROUND]}])
        cls.table(tables, 'GroundEffectTypes', [{'Id': 'TestMist'}])
        cls.table(tables, 'GroundEffects', [{'GroundEffectTypesKey': 0, 'Model': GROUND}])
        cls.table(tables, 'MiscObjects', [{'EffectVirtualPath': None}])
        with ZipFile(source / 'game-files.zip', 'w') as zip_file:
            zip_file.writestr(OWNER, f'"{FIREBALL}" "{FIREBALL}" "{BEAM}"'.encode('utf-16-be'))
            zip_file.writestr(BEAM, f'"{TRAIL}"'.encode('utf-16-le'))
            zip_file.writestr(FIREBALL, f'"{EMITTER}" "{GRAPH}" "{GRAPH}.backup" "Art/vendor.pet"')
            zip_file.writestr('metadata/effects/aotest.ao', '"metadata/effects/false-marker.pet.backup"')
            zip_file.writestr('art/vendor.pet', '')
            for i in range(34):
                zip_file.writestr(f'metadata/monsters/reference_{i:02}.ot', f'"{FIREBALL}"')
        (cls.root / 'custom-paths.txt').write_text(
            '\ufeff' + FIREBALL.upper().replace('/', '\\') + '\n' + '\n'.join(
                f'metadata/effects/particles/sparks/puff_{i:02}.pet' for i in range(38)
            ), encoding='utf-8',
        )
        with redirect_stdout(StringIO()):
            cls.summary = catalog.build(source, cls.db_path, cls.root / 'custom-paths.txt')
        cls.server = browse.CatalogServer(0, cls.db_path, cls.preview_root)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(cls.thread.join, 5)
        cls.addClassCleanup(cls.server.shutdown)
        cls.url = f'http://127.0.0.1:{cls.server.server_port}'

    @staticmethod
    def table(path, name, rows):
        (path / f'{name}.json').write_text(json.dumps(rows), encoding='utf-8')

    def get(self, route, **params):
        query = '?' + urlencode(params) if params else ''
        with urlopen(self.url + route + query, timeout=5) as response:
            return json.load(response)

    def test_search_names_and_canonical_path(self):
        for q in ('火球', 'FIRE Ball', FIREBALL.upper().replace('/', '\\')):
            with self.subTest(q=q):
                result = self.get('/api/search', q=q)
                self.assertEqual(result['items'][0]['path'], FIREBALL)
        exact = self.get('/api/search', q=FIREBALL)
        self.assertEqual(exact['total'], 1)
        for q in ('nonsense', '%_', 'false-marker', 'metadata/effects/spells/fireballl/'):
            with self.subTest(q=q):
                self.assertEqual(self.get('/api/search', q=q)['total'], 0)
        prefix = self.get('/api/search', q='metadata/effects/spells/fireball/')
        self.assertEqual({row['path'] for row in prefix['items']}, {FIREBALL, GRAPH, TRAIL, EMITTER})

    def test_table_search_respects_names_and_row_boundaries(self):
        for query, expected in [
            ('MiscBeams[1]', {BEAM}), ('MiscBeams[2]', set()), ('Projectiles[0]', {FIREBALL}),
            ('effectstest[ 001 ]', {GRAPH, EMITTER}), ('EffectsTest[10]', {GRAPH, TRAIL}),
            ('EffectsTest[*]', {GRAPH, TRAIL, EMITTER}), ('EffectsTest[0]', set()),
            ('Test[*]', set()), ('MoreEffectsTest[1]', {GROUND}),
        ]:
            with self.subTest(q=query):
                result = self.get('/api/search', q=query)
                self.assertEqual(result['total'], len(expected))
                self.assertEqual({item['path'] for item in result['items']}, expected)

    def test_table_search_combines_with_existing_filters(self):
        result = self.get('/api/search', q='EffectsTest[*] 火球', ext='pet', source='reference', page=99)
        self.assertEqual((result['total'], result['page']), (1, 1))
        self.assertEqual(result['items'][0]['path'], EMITTER)
        self.assertEqual(self.get('/api/search', q='EffectsTest[1] ' + TRAIL)['total'], 0)
        self.assertEqual(self.get('/api/search', q='EffectsTest[1] ' + GRAPH)['total'], 1)
        self.assertEqual(self.get('/api/search', q='EffectsTest[1] flame', family='beam')['total'], 0)

    def test_source_filters_and_pages(self):
        result = self.get('/api/search', q='puff', source='client', ext='pet', page=9000)
        self.assertEqual((result['total'], result['page'], len(result['items'])), (38, 2, 8))
        first = self.get('/api/search', q='puff', source='client', ext='pet')
        self.assertEqual(len(first['items']), 30)
        self.assertTrue({row['path'] for row in first['items']}.isdisjoint(row['path'] for row in result['items']))
        self.assertEqual(self.get('/api/search', q='puff', source='archive')['total'], 0)
        rows = self.get('/api/search', source='table', family='beam')['items']
        self.assertEqual([row['path'] for row in rows], [BEAM])
        self.assertIn('game-files.zip', rows[0]['sources'])
        graph = self.get('/api/effect', path=GRAPH)
        self.assertIn('SyntheticGraph[0]', graph['refs'])
        self.assertIn(GRAPH, [row['path'] for row in self.get('/api/search', source='reference')['items']])

    def test_provenance_and_both_link_directions(self):
        fireball = self.get('/api/effect', path=FIREBALL, inPage=200)
        self.assertEqual(fireball['refs'], ['Projectiles[0]'])
        self.assertEqual(fireball['aliases'], ['Fireball'])
        self.assertEqual((fireball['incoming']['total'], fireball['incoming']['page']), (35, 3))
        self.assertIn({'path': OWNER, 'title': 'model', 'indexed': False}, fireball['incoming']['items'])
        self.assertEqual({item['path'] for item in fireball['outgoing']['items']}, {GRAPH, EMITTER})
        owner = self.get('/api/effect', path=OWNER)
        self.assertFalse(owner['indexed'])
        self.assertEqual({item['path'] for item in owner['outgoing']['items']}, {FIREBALL, BEAM})
        beam = self.get('/api/effect', path=BEAM)
        self.assertIn('MiscBeams[1]', beam['refs'])
        self.assertNotIn('MiscBeams[2]', beam['refs'])
        self.assertEqual([r['path'] for r in self.get('/api/search', q='miscbeams[1]')['items']], [BEAM])
        self.assertEqual([r['path'] for r in self.get('/api/search', q='MiscBeams[*]')['items']], [BEAM])
        self.assertEqual(self.get('/api/search', q='MiscBeams[2]')['total'], 0)
        self.assertEqual([item['path'] for item in beam['outgoing']['items']], [TRAIL])
        self.assertEqual(self.get('/api/effect', path=GROUND)['aliases'], ['TestMist'])

    def test_previews_are_optional_and_confined(self):
        route = self.get('/api/effect', path=FIREBALL)['preview']
        with urlopen(self.url + route, timeout=5) as response:
            self.assertEqual(response.headers['Content-Type'], 'image/webp')
            self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')
            self.assertEqual(response.read(), b'preview asset fixture')
        self.assertIsNone(self.get('/api/effect', path=BEAM)['preview'])
        with self.assertRaises(HTTPError) as missing:
            self.get('/api/preview', path=BEAM)
        self.assertEqual(missing.exception.code, 404)
        with self.assertRaises(HTTPError) as traversal:
            self.get('/api/preview', path='metadata/../../catalog.sqlite')
        self.assertEqual(traversal.exception.code, 400)

    def test_http_errors_and_no_path_disclosure(self):
        data = self.get('/api/stats')
        self.assertEqual(data['total'], self.summary['total'])
        self.assertNotIn('stamp', data)
        self.assertEqual(data['labels']['types']['fxgraph'], '特效图')
        for route, code in [('/api/effect?path=metadata/nope.ao', 404), ('/api/search?ext=zip', 400),
                            ('/api/search?page=0', 400), ('/api/search?q=one&q=two', 400),
                            ('/api/search?q=%FF', 400), ('/.local/source.txt', 404)]:
            with self.subTest(route=route), self.assertRaises(HTTPError) as error:
                self.get(route)
            self.assertEqual(error.exception.code, code)
            self.assertIn('error', json.load(error.exception))
            error.exception.close()
        conn = HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        with closing(conn):
            conn.request('GET', '/api/stats', headers={'Host': 'not-loopback.invalid'})
            self.assertEqual(conn.getresponse().status, 403)

    def test_stale_or_missing_db(self):
        path = self.root / 'old.sqlite'
        with self.assertRaises(browse.RequestError) as missing:
            browse.open_catalog(path)
        self.assertEqual(missing.exception.status, 503)
        with closing(sqlite3.connect(path)) as stale:
            stale.execute('PRAGMA user_version=4')
        with self.assertRaises(browse.RequestError) as old:
            browse.open_catalog(path)
        self.assertEqual(old.exception.status, 503)

    def test_failed_rebuild_preserves_previous_index(self):
        replacement = self.root / 'preserved.sqlite'
        replacement.write_bytes(self.db_path.read_bytes())
        with patch.object(catalog.os, 'replace', side_effect=PermissionError('simulated lock')):
            with self.assertRaises(PermissionError), redirect_stdout(StringIO()):
                catalog.build(self.root / 'data', replacement)
        self.assertFalse(list(self.root.glob(replacement.name + '.*.tmp')))
        with closing(browse.open_catalog(replacement)) as db:
            self.assertEqual(browse.api_stats(db)['total'], self.summary['total'])

    def test_rebuild_reports_added_and_removed_paths(self):
        target = self.root / 'delta.sqlite'
        paths = self.root / 'delta-paths.txt'
        original = (self.root / 'custom-paths.txt').read_text('utf-8')
        paths.write_text(original, encoding='utf-8')
        with redirect_stdout(StringIO()):
            first = catalog.build(self.root / 'data', target, paths)
        self.assertFalse(first['hasBaseline'])

        removed_path = 'metadata/effects/particles/sparks/puff_37.pet'
        added_path = 'metadata/effects/particles/sparks/new_spark.pet'
        updated = [line for line in original.splitlines() if line.lower().replace('\\', '/') != removed_path]
        updated.append(added_path)
        paths.write_text('\n'.join(updated), encoding='utf-8')
        with redirect_stdout(StringIO()):
            second = catalog.build(self.root / 'data', target, paths)
        self.assertEqual((second['changeAdded'], second['changeRemoved']), (1, 1))
        self.assertTrue(second['hasBaseline'])

        with closing(browse.open_catalog(target)) as db:
            delta = browse.changes(db)
            self.assertEqual((delta['added'], delta['removed'], delta['total']), (1, 1, 2))
            self.assertEqual({item['path'] for item in delta['items']}, {added_path, removed_path})
            self.assertEqual(browse.changes(db, kind='added')['items'][0]['kind'], 'added')
            with self.assertRaises(browse.RequestError):
                browse.changes(db, kind='unknown')

        server = browse.CatalogServer(0, target, self.preview_root)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urlopen(f'http://127.0.0.1:{server.server_port}/api/changes?kind=removed', timeout=5) as response:
                payload = json.load(response)
            self.assertEqual(payload['items'][0]['path'], removed_path)
            self.assertEqual(payload['removed'], 1)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)


if __name__ == '__main__':
    unittest.main()
