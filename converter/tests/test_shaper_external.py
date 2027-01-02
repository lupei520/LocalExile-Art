"""Exercise the installed offline renderer with synthetic files and isolated caches only."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from vfxbridge.common import SHAPER


@unittest.skipUnless((SHAPER / 'boss_tool.py').is_file(), 'optional Shaper renderer unavailable')
class ShaperExternal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PIL import Image
        with patch.object(sys, 'path', [str(SHAPER), *sys.path]):
            import boss_tool, fx2gltf, fxrender
        cls.boss, cls.fx, cls.render, cls.Image = boss_tool, fx2gltf, fxrender, Image

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.art = self.root / 'art2'
        for obj, attrs in ((self.boss, dict(HERE=self.root, ART2=self.art)),
                           (self.fx, dict(HERE=self.root, TEX=self.root / 'tex', PNG=self.root / 'tex_png'))):
            scope = patch.multiple(obj, **attrs)
            scope.start()
            self.addCleanup(scope.stop)
        path = patch.object(sys, 'path', sys.path.copy())
        path.start()
        self.addCleanup(path.stop)

    def picture(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.Image.new('RGB', (8, 8), (value, 0, 0)).save(path)
        return path

    def test_parallel_duplicate_stems_and_relative_batch_images(self):
        for rel in ('left/Shared.SM', 'right/shared.sm', 'right/Unique.sm'):
            sm = self.art / 'Art/demo' / rel
            sm.parent.mkdir(parents=True, exist_ok=True)
            sm.touch()
        effects = self.boss.effect_list('demo')
        self.assertEqual(len({e['effect'] for e in effects}), 3)
        self.assertIn('unique', [e['effect'] for e in effects])
        self.assertEqual(effects, self.boss.effect_list('demo'))
        seen = set()

        def render(sm, dest, *opts):
            seen.add(dest)
            value = 160 if '/left/' in sm else 50
            self.picture(dest / 'frames/frame_0002.png', value)
            if '--frames' in opts:
                self.picture(dest / 'frames/frame_0001.png', 0)

        args = type('Args', (), dict(boss='demo', limit=0, jobs=2, size=8))
        sheet = subprocess.CompletedProcess([], 0, '', '')
        with patch.object(self.boss, '_render', render), patch.object(subprocess, 'run', return_value=sheet), \
                redirect_stdout(io.StringIO()):
            self.boss.cmd_render(args)
        rows = json.loads((self.root / 'glb/fx/demo/batch.json').read_text())
        self.assertEqual(len(seen), 6)
        self.assertTrue(all(not p.exists() for p in seen))
        self.assertEqual(len({r['image'] for r in rows}), 3)
        for row in rows:
            self.assertTrue(row['ok'])
            self.assertEqual(row['hero'], 2)
            with self.Image.open(self.root / row['image']) as img:
                self.assertEqual(img.getpixel((0, 0))[0], 160 if 'left' in row['sm'] else 50)

    def test_failure_even_if_old_frames_exist_or_fresh_frames_are_partial(self):
        out = self.root / 'glb/fx/demo'
        old = self.picture(out / '_scan/frames/frame_0001.png', 100)
        final = self.picture(out / 'x/frames/frame_0001.png', 120)
        row = dict(effect='x', sm='art2/x.sm', frames=[1, 'static'])
        failed = subprocess.CompletedProcess([], 3, '', 'simulated failure')
        success = subprocess.CompletedProcess([], 0, '', '')
        with patch.object(subprocess, 'run', return_value=failed):
            hero, why = self.boss.scan_hero(row['sm'], out)
            self.assertIsNone(hero)
            self.assertIn('simulated failure', why)
        with patch.object(self.boss, 'scan_hero', return_value=(1, 'peak')):
            for result in (success, failed):
                with patch.object(subprocess, 'run', return_value=result):
                    reply = self.boss._hero_record(row, out, 8)
                    self.assertFalse(reply['ok'])
                    self.assertIsNone(reply['image'])
        self.assertTrue(old.exists() and final.exists())

    def test_art2_dds_shared_cache_and_separate_roots(self):
        for name, value in [('art2', 95), ('bundle', 27)]:
            self.picture(self.root / name / 'art/textures/colour.dds', value)
        path = self.fx.texture_png(r'Art\Textures\Colour.dds')
        other = self.fx.texture_png('art/textures/colour.dds', self.root / 'bundle')
        self.assertNotEqual(path, other)
        for image, expected in [(path, 95), (other, 27)]:
            with self.Image.open(image) as img:
                self.assertEqual(img.getpixel((0, 0))[0], expected)
        with patch.multiple(self.fx, PIL=None, PNG=self.root / 'private'):
            self.assertEqual(self.fx.texture_png('art/textures/colour.dds'), path)
        self.assertIsNone(self.fx.texture_png('../bundle/art/textures/colour.dds'))
        self.assertIsNone(self.fx.texture_png('art/missing.dds'))

    def test_reject_truncated_frame_range(self):
        sm = self.root / 'x.sm'
        options = self.render.build_parser().parse_args(['--frames', '1-2', '--quiet'])

        def partial(*args, **kwargs):
            self.picture(self.root / 'frames/frame_0001.png', 255)
            return {'dir': str(self.root / 'frames'), 'frames': [1, 2]}, [{'frames': 2}]

        with patch.object(self.render, 'run_scene', partial), patch.object(self.render, 'prewarm_textures',
                                                                          return_value=(0, 0)):
            result = self.render.render_one(sm, self.root, options)
        self.assertFalse(result['ok'])
        self.assertIn('Expected 2 frames', result['error'])

    def test_native_fixture_static_glb_preserves_all_triangles_and_materials(self):
        fixture = os.environ.get('EXILE_IMPORT_FIXTURE')
        if not fixture or not (Path(fixture) / 'payload').is_dir():
            self.skipTest('requires EXILE_IMPORT_FIXTURE pointing to a B2P directory')
        meshes = sorted((Path(fixture) / 'payload').rglob('*.sm'))
        if not meshes:
            self.skipTest('fixture has no skinned meshes')
        for sm in meshes:
            with self.subTest(mesh=sm.name):
                target = self.root / (sm.stem + '.glb')
                self.fx.build(sm, target)
                raw = target.read_bytes()
                doc = json.loads(raw[20:20 + struct.unpack_from('<I', raw, 12)[0]])
                parsed = self.fx.binfmt.skinned_mesh(sm.with_suffix('.smd').read_bytes())
                lod = parsed['mesh']['lods'][0]
                prims = doc['meshes'][0]['primitives']
                counts = [doc['accessors'][p['indices']]['count'] for p in prims]
                self.assertEqual(sum(counts), 3 * lod['triangles'])
                self.assertEqual(counts, [count for _, count in lod['shape_ranges'] if count])
                self.assertEqual(len(doc['materials']), len(prims))
                self.assertTrue(all('baseColorTexture' in m['pbrMetallicRoughness'] for m in doc['materials']))


if __name__ == '__main__':
    unittest.main()
