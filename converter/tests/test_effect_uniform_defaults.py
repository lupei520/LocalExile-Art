import math
import unittest

from vfxbridge.effect_graph import NumericBackend, Program


def document(kind, parameters):
    node = dict(type=kind, parameters=parameters)
    color = dict(type='InputVertexColor', stage='VertexInit', variable='output')
    get = dict(type=kind, variable='rgb' if kind == 'LookUpTexture' else 'out_pos' if kind == 'Muddle3' else 'out_uv' if kind == 'Muddle' else 'output')
    feed = 'source_albedo' if kind == 'LookUpTexture' else 'in_pos' if kind == 'Muddle3' else 'in_uv' if kind == 'Muddle' else 'color_map'
    links = [dict(src=color, dst=dict(type=kind, variable=feed)),
             dict(src=get, dst=dict(type='AlbedoColor', stage='Texturing', variable='input',
                                   swizzle='xyz' if kind != 'Muddle' else 'xy'))]
    return dict(lighting_disabled=True, nodes=[node], links=links)


class EffectUniformDefaultTests(unittest.TestCase):
    def evaluate(self, kind, parameters):
        graph = document(kind, parameters)
        sampler = lambda parameters, uv, lod: (*uv, .4, .25)
        return Program(dict(graphinstances=[dict(parent='g')]), {'g': graph},
                       NumericBackend({'vertex_color': (.2, .3, .4, .6), 'Time': (1.,)}, sampler)).run().state['albedo']

    def test_serialized_empty_muddle_intensity_is_zero(self):
        self.assertEqual(self.evaluate('Muddle', [dict(value=[2., 2.]), dict(value=4.), {}])[:2], (.2, .3))

    def test_serialized_empty_muddle_speed_is_zero(self):
        actual = self.evaluate('Muddle', [{}, dict(value=4.), dict(value=.2)])
        expected = (.2 + math.sin(.8) * .05, .3 + math.cos(1.2) * .05)
        for lane, want in zip(actual, expected):
            self.assertAlmostEqual(lane, want)

    def test_serialized_empty_muddle3_frequency_and_speed_are_zero(self):
        self.assertEqual(self.evaluate('Muddle3', [{}, {}, dict(value=.2), {}])[:3], (.2, .3, .4))

    def test_serialized_empty_lookup_multiplier_is_zero(self):
        self.assertEqual(self.evaluate('LookUpTexture', [dict(path='ramp'), {}, {}, dict(value=1.)])[:3], (0., 0., 0.))

    def test_serialized_empty_lookup_scale_is_zero(self):
        actual = self.evaluate('LookUpTexture', [dict(path='ramp'), {}, dict(value=1.), {}])
        self.assertEqual(actual[:3], (.025, 0., .4))

    def test_serialized_empty_remap_hue_uniforms_equal_explicit_zero(self):
        empty = self.evaluate('RemapHue', [{}, {}, {}])
        explicit = self.evaluate('RemapHue', [dict(value=0.)] * 3)
        self.assertEqual(empty, explicit)
        for lane in empty[:3]:
            self.assertAlmostEqual(lane, -.7185)

    def test_truly_absent_uniform_keeps_existing_preview_default(self):
        actual = self.evaluate('Muddle', [])
        expected = (.2 + math.sin(.2 * 30. + 2.) * (.1 / 30.),
                    .3 + math.cos(.3 * 30. + 2.) * (.1 / 30.))
        for lane, want in zip(actual, expected):
            self.assertAlmostEqual(lane, want)


if __name__ == '__main__':
    unittest.main()
