import unittest

from vfxbridge.effect_graph import NumericBackend, UnsupportedGraph
from vfxbridge.effect_shader import alpha_test_cutoff, homogeneous_world_point


class EffectShaderTests(unittest.TestCase):
    def test_alpha_test_uses_native_cutoff_and_documented_default(self):
        self.assertEqual(alpha_test_cutoff({}), .5)
        self.assertEqual(alpha_test_cutoff({'alpha_cutoff': .27}), .27)
        self.assertEqual(alpha_test_cutoff({}, [{'AlphaCutoff': [{'value': .27}]}]), .27)
        self.assertEqual(alpha_test_cutoff({'alpha_cutoff': .27}, [{'AlphaCutoff': [{'value': .27}]}]), .27)

    def test_alpha_test_accepts_cutoff_endpoints(self):
        self.assertEqual(alpha_test_cutoff({'alpha_cutoff': 0}), 0.)
        self.assertEqual(alpha_test_cutoff({'alpha_cutoff': 1}), 1.)

    def test_alpha_test_rejects_invalid_cutoffs(self):
        for cutoff in (True, '0.5', -0.01, 1.01, float('nan'), float('inf'), 10**1000):
            with self.subTest(cutoff=cutoff), self.assertRaises(UnsupportedGraph):
                alpha_test_cutoff({'alpha_cutoff': cutoff})
        with self.assertRaises(UnsupportedGraph):
            alpha_test_cutoff({}, [{'AlphaCutoff': [{'value': 1.2}]}])
        with self.assertRaisesRegex(UnsupportedGraph, 'Conflicting'):
            alpha_test_cutoff({'alpha_cutoff': .2}, [{'AlphaCutoff': [{'value': .3}]}])

    def test_model_transform_respects_homogeneous_translation_weight(self):
        math_op = NumericBackend().math
        transformed = (13., -1., 19.)  # L * (2, -1, 3) + (10, -5, 7)
        origin = (10., -5., 7.)
        self.assertEqual(homogeneous_world_point(transformed, origin, 0., math_op), (3., 4., 12.))
        self.assertEqual(homogeneous_world_point(transformed, origin, .5, math_op), (8., 1.5, 15.5))
        self.assertEqual(homogeneous_world_point(transformed, origin, 1., math_op), transformed)


if __name__ == '__main__':
    unittest.main()
