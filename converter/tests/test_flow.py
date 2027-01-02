"""Native UV stage semantics and strict drift parameter handling."""
from copy import deepcopy
import unittest

from vfxbridge import flow


class NativeUVFlowTests(unittest.TestCase):
    def test_declared_velocity_is_stored_in_native_graph_parameters(self):
        document={'graphinstances':[]}
        flow.apply(document,(-.24,.025))
        self.assertEqual(flow.settings(document),dict(velocity=[-.24,.025],tiling=[1.,1.]))
        self.assertEqual(document['graphinstances'][0]['parent'],flow.UV_GRAPH)

    def test_unrelated_graphs_cannot_implicitly_enable_motion(self):
        document={'graphinstances':[dict(parent='Custom/ScaleMoveUV.fxgraph',custom_parameters=[])]}
        self.assertEqual(flow.settings(document),{})
        flow.apply(document,(-.38,0))
        self.assertEqual(len(document['graphinstances']),2)

    def test_duplicate_stage_is_refused(self):
        document={'graphinstances':[]}
        flow.apply(document,(.5,.1))
        with self.assertRaisesRegex(ValueError,'already'):
            flow.apply(document,(.5,.1))
        document['graphinstances'].append(deepcopy(document['graphinstances'][0]))
        with self.assertRaisesRegex(ValueError,'one native'):
            flow.settings(document)

    def test_path_comparison_is_case_insensitive_with_windows_separators(self):
        document={'graphinstances':[]}
        flow.apply(document,(-.24,0))
        document['graphinstances'][0]['parent']=flow.UV_GRAPH.upper().replace('/',chr(92))
        self.assertEqual(flow.settings(document)['velocity'],[-.24,0])

    def test_infinite_boolean_and_malformed_velocities_are_refused(self):
        for velocity in ([float('inf'),0],[float('nan'),0],[True,0],['1',0],[0],[0,1,2]):
            with self.subTest(velocity=velocity),self.assertRaises(ValueError):
                flow.apply({'graphinstances':[]},velocity)
