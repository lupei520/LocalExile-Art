from pathlib import Path
from importlib.util import find_spec
import struct
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from vfxbridge import color_maps, importer


class AlphaSettingsTests(unittest.TestCase):
    def test_continuous_alpha_requires_a_known_graph(self):
        for parent, expected in [('Metadata/Effects/Graphs/General/ForceAlpha.fxgraph', {'alphaMode': 'BLEND'}),
                                 ('Custom/ForceAlpha.fxgraph', {}), ('Metadata/Materials/DielectricSpecGloss.fxgraph', {})]:
            mat = dict(graphinstances=[dict(parent=parent)])
            self.assertEqual(color_maps.alpha_settings(mat, {}), expected)

    def test_threshold_sources_and_endpoints(self):
        graph = dict(overriden_blend_mode='AlphaTest')
        mat = dict(defaultgraph=graph)
        for cutoff in (0, .27, .9, 1):
            with self.subTest(cutoff):
                params = {'AlphaCutoff': dict(value=cutoff)}
                expected = dict(alphaMode='MASK', alphaCutoff=cutoff)
                self.assertEqual(color_maps.alpha_settings(mat, params), expected)
                self.assertEqual(color_maps.alpha_settings(dict(defaultgraph=dict(graph, alpha_cutoff=cutoff)), {}),
                                 expected)
        parent = 'Metadata/Effects/Graphs/General/ForceAlphaTestWithShadow.fxgraph'
        defaults = color_maps.alpha_settings(dict(graphinstances=[dict(parent=parent)]), {})
        self.assertEqual(defaults, dict(alphaMode='MASK', alphaCutoff=.5))

    def test_reject_invalid_or_contradictory_threshold(self):
        mat = dict(defaultgraph=dict(overriden_blend_mode='AlphaTest', alpha_cutoff=.3))
        for value in (.6, -.1, 2, True, '1', [1], float('nan'), float('inf')):
            with self.subTest(value), self.assertRaises(ValueError):
                color_maps.alpha_settings(mat, {'AlphaCutoff': dict(value=value)})
        mat['graphinstances'] = [dict(parent='Metadata/Effects/Graphs/General/ForceAlpha.fxgraph')]
        with self.assertRaisesRegex(ValueError, '同时'):
            color_maps.alpha_settings(mat, {})


@unittest.skipUnless(find_spec('PIL'), 'pixel comparisons need Pillow')
class SwatchTests(unittest.TestCase):
    """Tiny synthetic BC1 containers. The real codec is exercised by smoke_material_roundtrip.py."""

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.dds = self.root/'color.dds'
        self.header = self.root/'color.dds.header'
        self.png = self.root/'result.png'
        self.cache, self.warnings = {}, []
        self.pixels = bytes((255, 172, 64, 255))*15 + bytes((0, 10, 20, 255))
        raw = bytearray(156)
        struct.pack_into('<4sIIII', raw, 0, b'DDS ', 124, 0x21007, 4, 4)
        struct.pack_into('<II4s', raw, 76, 32, 4, b'DX10')
        struct.pack_into('<5I', raw, 128, 71, 3, 0, 1, 0)
        self.original = bytes(raw)
        self.dds.write_bytes(self.original)
        raw = bytearray(156)
        struct.pack_into('<7I', raw, 0, 3, 4, 4, 1, 205, 128+len(self.pixels), 156)
        struct.pack_into('<4sIIII', raw, 28, b'DDS ', 124, 0x2100F, 4, 4)
        struct.pack_into('<8I', raw, 104, 32, 65, 0, 32, 255, 65280, 16711680, 4278190080)
        self.companion = bytes(raw)+self.pixels
        self.header.write_bytes(self.companion)

    def mock_encode(self, cmd, log, **kwargs):
        from PIL import Image
        self.assertEqual(cmd[1], 'convert-dds')
        self.assertEqual(cmd[-1], 'bc1')
        with Image.open(cmd[cmd.index('--in')+1]) as image:
            self.assertEqual(image.tobytes(), self.pixels)
        path = cmd[cmd.index('--out')+1]
        path.write_bytes(self.original)
        path.with_suffix('.dds.header').write_bytes(self.companion)

    def recover(self):
        return color_maps.recover_bc1(self.root, self.dds, self.png, self.cache, self.warnings)

    def test_identical_pairs_share_verification_not_the_output_file(self):
        from PIL import Image
        with patch.object(color_maps, 'run', side_effect=self.mock_encode) as run:
            self.assertEqual(self.recover(), self.header.name)
            other = self.root/'other.dds'
            other.write_bytes(self.original)
            other.with_suffix('.dds.header').write_bytes(self.companion)
            dest = self.root/'other.png'
            self.assertEqual(color_maps.recover_bc1(self.root, other, dest, self.cache, self.warnings),
                             'other.dds.header')
            self.assertEqual(run.call_count, 1)
            with Image.open(dest) as image:
                self.assertEqual(image.tobytes(), self.pixels)
        self.assertFalse(self.warnings)

    def test_mismatch_in_either_file_discards_candidate_even_after_cache_hit(self):
        with patch.object(color_maps, 'run', side_effect=self.mock_encode) as run:
            self.assertEqual(self.recover(), self.header.name)
            self.png.unlink()
            for path, original, offset in ((self.dds, self.original, 154), (self.header, self.companion, 92)):
                data = bytearray(original)
                data[offset] ^= 1
                path.write_bytes(data)
                self.assertIsNone(self.recover())
                self.assertFalse(self.png.exists())
                path.write_bytes(original)
            self.assertEqual(run.call_count, 3)
        self.assertEqual(len(self.warnings), 2)

    def test_missing_and_downsampled_headers_are_ignored(self):
        with patch.object(color_maps, 'run') as run:
            self.header.unlink()
            self.assertIsNone(self.recover())
            for offset, value in ((0, 4), (4, 32), (8, 0), (20, 100), (24, 180), (40, 2), (120, 99)):
                data = bytearray(self.companion)
                struct.pack_into('<I', data, offset, value)
                self.header.write_bytes(data)
                self.assertIsNone(self.recover())
            self.header.write_bytes(self.companion)
            self.dds.write_bytes(self.original+bytes(400))
            self.assertIsNone(self.recover())
            run.assert_not_called()
        self.assertFalse(self.png.exists())

    def test_encoder_unavailable_keeps_embedded_diffuse(self):
        mat = dict(name='Layer', extras={'poe_material': 'Layer.mat'},
                   pbrMetallicRoughness=dict(baseColorTexture=dict(index=0)))
        (self.root/'Layer.mat').write_text('{}', 'utf-8')
        params = dict(AlbedoTransparency_TEX=dict(path=self.dds.name))
        for error in (RuntimeError('unsupported'), subprocess.TimeoutExpired('convert', 30), FileNotFoundError()):
            warnings = []
            with patch.object(importer, '_material', return_value=params), patch.object(color_maps, 'run', side_effect=error):
                result, = importer._textures(self.root, dict(materials=[mat]), self.root, None, warnings,
                                             strict=True, out=self.root)
            self.assertEqual(len(warnings), 1)
            self.assertNotIn('sourceColors', result)
            self.assertNotIn('AlbedoTransparency_TEX_png', result)


if __name__ == '__main__':
    unittest.main()
