import math
import unittest

from vfxbridge.effect_graph import NumericBackend, Program, UnsupportedGraph


def graph(frames, *, frequency=1., scroll=(0., 0.), intensity=.2):
    parameter = {} if frames is None else dict(value=frames)
    return dict(lighting_disabled=True, nodes=[dict(type='MuddleTexFlipbook', parameters=[
        dict(path='flow', srgb=False), {}, dict(value=frequency), dict(value=scroll),
        dict(value=intensity), parameter])], links=[
        dict(src=dict(type='InputVertexColor', stage='VertexInit', variable='output', swizzle='xy'),
             dst=dict(type='MuddleTexFlipbook', variable='in_uv')),
        dict(src=dict(type='MuddleTexFlipbook', variable='out_uv'),
             dst=dict(type='AlbedoColor', stage='Texturing', variable='input', swizzle='xy'))])


def execute(document, uv, time=0., samples=None):
    def sample(parameters, lookup, lod):
        if samples is not None:
            samples.append(dict(parameters=parameters, uv=lookup, lod=lod))
        return (*lookup, .4, 1.)
    backend = NumericBackend({'vertex_color': (*uv, .4, 1.), 'Time': (time,)}, sample)
    return Program(dict(graphinstances=[dict(parent='g')]), {'g': document}, backend).run().state['albedo'][:2]


class EffectFlipbookTests(unittest.TestCase):
    def test_horizontal_frame_phase_uses_floor_for_negative_coordinates(self):
        for uv in ((.2, .3), (.45, .3), (-.2, .3), (1., .3)):
            with self.subTest(uv=uv):
                samples = []
                result = execute(graph(4), uv, samples=samples)
                u = uv[0] * 4. - math.floor(uv[0] * 4.)
                self.assertEqual(samples[0]['uv'], (u, uv[1]))
                self.assertEqual(result, (uv[0] + (u - .5) * .2 / 4.,
                                          uv[1] + (uv[1] - .5) * .2 / 4.))

    def test_frequency_then_scroll_and_offset_divide_by_frames(self):
        samples = []
        uv, time = (.2, .3), 2.
        result = execute(graph(4, frequency=2., scroll=(.1, -.2), intensity=.3), uv, time, samples)
        lookup = ((.2 * 4.) * 2. + 2. * .1, .3 * 2. + 2. * -.2)
        self.assertEqual(samples[0]['uv'], lookup)
        self.assertEqual(samples[0]['parameters'], dict(path='flow', srgb=False))
        self.assertEqual(result, tuple(v + (s - .5) * .3 / 4. for v, s in zip(uv, lookup)))

    def test_zero_intensity_is_exact_identity(self):
        self.assertEqual(execute(graph(7, intensity=0.), (.42, .37)), (.42, .37))

    def test_unestablished_integer_default_is_explicitly_rejected(self):
        with self.assertRaisesRegex(UnsupportedGraph, 'explicit positive integer frame count'):
            execute(graph(None), (.2, .3))

    def test_invalid_frame_count_never_becomes_silent_zero_uv_offset(self):
        for frames in (0, -1, .5, True, float('inf'), float('nan')):
            with self.subTest(frames=frames), self.assertRaisesRegex(UnsupportedGraph, 'frame count'):
                execute(graph(frames), (.2, .3))


if __name__ == '__main__':
    unittest.main()
