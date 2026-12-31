"""Asset-level contracts for the portable Shaper and Sirus collection. No client required."""
from collections import Counter
import json
from pathlib import Path
import struct
import unittest

from art.vfx import boss_pack


class BossCollectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.works = boss_pack.manifest()['works']
        cls.public = json.loads((boss_pack.PUBLIC / 'works.json').read_text('utf-8'))['works']

    def test_scope(self):
        self.assertEqual(Counter(w['candidate']['boss'] for w in self.works), {'Shaper': 8, 'Sirus': 11})
        self.assertEqual(1996, sum(w['frames'][1] for w in self.works))
        self.assertEqual(19, len({w['generator'] for w in self.works}))
        for w in self.works:
            self.assertTrue((boss_pack.ROOT / w['sourceFile']).is_file())
            self.assertEqual(w['author'], 'LocalExile-Art contributors')
            self.assertEqual(w['license'], 'MIT')
            self.assertTrue(w['candidate']['lookup'] and w['candidate']['reason'])
            self.assertFalse(w['loop'])
            self.assertEqual([], w['relatedEffectIds'])
            self.assertEqual('待验收', w['status'])

    def test_independent_files(self):
        for w in self.works:
            record, = [u for u in self.public if u['id'] == w['id']]
            self.assertEqual({k: v for k, v in w.items() if k not in boss_pack.SUFFIX},
                             {k: v for k, v in record.items() if k not in boss_pack.SUFFIX})
            for field, suffix in boss_pack.SUFFIX.items():
                self.assertEqual(record[field], 'public/art/'+w['id']+suffix)
                path = boss_pack.ROOT / record[field]
                self.assertGreater(path.stat().st_size, 1024)
                with path.open('rb') as stream:
                    header = stream.read(24)
                if suffix == '.png':
                    self.assertEqual(header[:8], b'\x89PNG\r\n\x1a\n')
                    self.assertEqual(struct.unpack('>II', header[16:24]), (1280, 720))
                elif suffix == '.webm':
                    self.assertEqual(header[:4], b'\x1aE\xdf\xa3')

    def test_offline_player_matches_manifest(self):
        ids = {w['id'] for w in self.works}
        items = [w for w in self.public if w['id'] in ids]
        data = json.dumps(items, ensure_ascii=False).replace('<', r'\u003c')
        template = (boss_pack.HERE / 'player.html').read_text('utf-8')
        generated = (boss_pack.PUBLIC / 'bosses.html').read_text('utf-8')
        self.assertEqual(generated, template.replace('/*WORKS*/[]', data))
        self.assertNotIn('.local/', generated)
        self.assertNotIn('fetch(', generated)
