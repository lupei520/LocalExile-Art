"""Read native texture pixels without replacing gradients by a flat average."""
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from vfxbridge import native
from vfxbridge.common import digest


@unittest.skipUnless(find_spec('PIL'), 'texture readback requires Pillow')
class SurfaceReadbackTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.payload = self.folder/'payload'
        self.payload.mkdir()
        self.texture = self.payload/'glow.dds'
        self.material = self.payload/'surface.mat'
        self.material.write_text('{}', 'utf-8')
        self.image = Image.new('RGB', (8, 8))
        self.image.putdata([(3+x*29, 7+y*31, 11+(x+y)*13) for y in range(8) for x in range(8)])
        self.image.save(self.texture, format='DDS')
        self.params = {'Emissive_TEX': {'path': 'glow.dds'}, 'EmissiveFactor': {'value': [4.3]*3}}
        codec = SimpleNamespace(_decode_text=lambda p: p.read_text('utf-8'), _param_map=lambda _: self.params)
        self.mock = patch.dict('sys.modules', {'b2p_verify': codec})
        self.mock.start()
        self.addCleanup(self.mock.stop)

    def test_full_resolution_pixels_factor_and_source_digest_survive(self):
        from PIL import Image
        result = native.texture(self.material, self.payload, self.folder)
        self.assertEqual(result['size'], [8, 8])
        self.assertEqual(result['factor'], [4.3]*3)
        self.assertEqual(result['ddsSha256'], digest(self.texture))
        with Image.open(self.folder/result['image']) as decoded:
            self.assertEqual(decoded.convert('RGB').tobytes(), self.image.tobytes())

    def test_same_pixels_with_distinct_hdr_factors_keep_both_gains(self):
        first = native.texture(self.material, self.payload, self.folder)
        self.params['EmissiveFactor']['value'] = [1, 2, 8]
        second = native.texture(self.material, self.payload, self.folder)
        self.assertEqual(first['image'], second['image'])
        self.assertNotEqual(first['factor'], second['factor'])

    def test_gradient_without_destination_fails_instead_of_averaging(self):
        with self.assertRaisesRegex(ValueError, '输出目录'):
            native.texture(self.material, self.payload)

    def test_flat_swatch_retains_linear_rgb_result(self):
        from PIL import Image
        Image.new('RGB', (8, 8), (0, 10, 255)).save(self.texture, format='DDS')
        self.assertEqual(native.texture(self.material, self.payload), [0., (10/255)/12.92*4.3, 4.3])

    def test_transparent_flow_preserves_full_alpha_and_native_blend_mode(self):
        from PIL import Image
        base = self.payload/'base.dds'
        image = Image.new('RGBA',(8,8))
        image.putdata([(22,74,113,(x+y)*17) for y in range(8) for x in range(8)])
        image.save(base,format='DDS')
        self.params['AlbedoTransparency_TEX']={'path':'base.dds'}
        self.material.write_text('{"graphinstances":[{"parent":"Metadata/Effects/Graphs/General/ForceAlpha.fxgraph"}]}','utf8')
        result = native.texture(self.material,self.payload,self.folder)
        self.assertEqual(result['alphaMode'],'BLEND')
        self.assertEqual(result['alphaDdsSha256'],digest(base))
        with Image.open(self.folder/result['alphaImage']) as decoded:
            self.assertEqual(decoded.tobytes(),image.getchannel('A').tobytes())
        self.assertEqual(result['factor'],[4.3]*3)

    def test_constant_rgb_with_varying_alpha_is_not_flattened(self):
        from PIL import Image
        Image.new('RGB',(8,8),(0,10,255)).save(self.texture,format='DDS')
        self.test_transparent_flow_preserves_full_alpha_and_native_blend_mode()

    def test_cutout_uses_recorded_threshold(self):
        from PIL import Image
        self.params['AlbedoTransparency_TEX']={'path':'glow.dds'}
        self.material.write_text('{"defaultgraph":{"overriden_blend_mode":"AlphaTest","alpha_cutoff":0.27}}','utf8')
        result=native.texture(self.material,self.payload,self.folder)
        self.assertEqual(result['alphaMode'],'MASK')
        self.assertEqual(result['alphaCutoff'],.27)
