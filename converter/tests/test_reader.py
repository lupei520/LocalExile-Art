"""Synthetic embedded GLBs and local material graphs. No toolchain required."""
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest

from vfxbridge import reader


def triangle():
    """One triangle and a two-key translation track for a single joint."""
    positions = struct.pack('<9f', 0, 0, 0, 1, 0, 0, 0, 1, 0)
    corners = struct.pack('<3Hxx', 0, 1, 2)
    times = struct.pack('<2f', 0, 1.25)
    motion = struct.pack('<6f', 0, 0, 0, 0, 1, 0)
    payload = positions + corners + times + motion
    doc = {
        'asset': {'version': '2.0'}, 'buffers': [dict(byteLength=len(payload))],
        'bufferViews': [dict(buffer=0, byteOffset=start, byteLength=n)
                        for start, n in [(0, 36), (36, 6), (44, 8), (52, 24)]],
        'accessors': [dict(bufferView=0, componentType=5126, count=3, type='VEC3'),
                      dict(bufferView=1, componentType=5123, count=3, type='SCALAR'),
                      dict(bufferView=2, componentType=5126, count=2, type='SCALAR', min=[0], max=[1.25]),
                      dict(bufferView=3, componentType=5126, count=2, type='VEC3')],
        'nodes': [dict(name='joint')], 'skins': [dict(joints=[0])],
        'meshes': [dict(primitives=[dict(attributes={'POSITION': 0}, indices=1, material=0)])],
        'animations': [dict(name='move', samplers=[dict(input=2, output=3)],
                            channels=[dict(target=dict(node=0, path='translation'), sampler=0)])],
        'materials': [dict(name='light', emissiveFactor=[1, .5, .25],
                           extensions={'KHR_materials_emissive_strength': dict(emissiveStrength=4)})],
    }
    return doc, payload


def glb(doc, payload):
    body = doc if isinstance(doc, bytes) else json.dumps(doc).encode()
    body += b' ' * (-len(body) % 4)
    payload += bytes(-len(payload) % 4)
    return (struct.pack('<4sIII4s', b'glTF', 2, 28 + len(body) + len(payload), len(body), b'JSON') + body
            + struct.pack('<I4s', len(payload), b'BIN\0') + payload)


class ReaderTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / '合成样例.glb'
        self.doc, self.payload = triangle()

    def test_inventory_matches_document_and_path(self):
        self.file.write_bytes(glb(self.doc, self.payload))
        doc = reader.read_glb_json(self.file)
        info = reader.glb_inventory(doc)
        self.assertEqual(info, reader.glb_inventory(self.file))
        self.assertEqual(info['triangles'], 1)
        self.assertEqual(info['unique_primitive_vertices'], 3)
        self.assertEqual(info['skins'], [1])
        self.assertEqual(info['materials'][0]['emissive_desired'], [4, 2, 1])
        self.assertEqual(info['animations'], [dict(name='move', channels=1, samplers=1, samples_max=2,
                                                  seconds=1.25, duration_ms=1250, paths={'translation': 1})])

    def test_nonindexed_static_mesh_and_bin_padding(self):
        self.doc.pop('animations')
        self.doc.pop('skins')
        self.doc['meshes'][0]['primitives'][0].pop('indices')
        self.doc['buffers'][0]['byteLength'] += 1
        self.file.write_bytes(glb(self.doc, self.payload + b'\0'))
        info = reader.glb_inventory(self.file)
        self.assertEqual((info['triangles'], info['animations'], info['skins']), (1, [], []))

    def test_header_json_and_binary_read_errors(self):
        raw = glb(self.doc, self.payload)
        cases = [(raw[:8], '文件头'), (raw[:-1], 'GLB 2.0'), (b'bad!' + raw[4:], 'GLB 2.0'),
                 (raw.replace(b'BIN\0', b'bad!'), '二进制块'), (glb(b'{', b''), 'JSON'),
                 (glb(b'\xff', b''), 'JSON'), (glb([], b''), '对象'), (glb({}, b''), 'asset'),
                 (glb(self.doc, self.payload[:-4]), '缓冲区长度')]
        for raw, message in cases:
            self.file.write_bytes(raw)
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                reader.read_glb_json(self.file)

    def test_reject_external_data_and_out_of_range_views(self):
        for updates, message in [({'images': [{'uri': 'other.png'}]}, '内嵌'),
                                 ({'buffers': [{'uri': 'other.bin'}]}, '内嵌'),
                                 ({'bufferViews': [dict(buffer=1, byteLength=2)]}, '视图'),
                                 ({'bufferViews': [dict(byteOffset=4, byteLength=76)]}, '视图'),
                                 ({'bufferViews': [dict(byteOffset=-1, byteLength=2)]}, 'byteOffset')]:
            self.file.write_bytes(glb(self.doc | updates, self.payload))
            with self.subTest(updates=updates), self.assertRaisesRegex(ValueError, message):
                reader.read_glb_json(self.file)

    def expect_invalid(self, target, changes, message):
        original = target.copy()
        target.update(changes)
        try:
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, message):
                reader.glb_inventory(self.doc)
        finally:
            target.clear()
            target.update(original)

    def test_missing_or_invalid_mesh_and_joint_fields(self):
        self.expect_invalid(self.doc, {'meshes': None}, 'meshes')
        self.expect_invalid(self.doc, {'meshes': [{}]}, 'primitives')
        primitive = self.doc['meshes'][0]['primitives'][0]
        for key, value, message in [('attributes', {}, 'POSITION'), ('indices', True, '整数'),
                                    ('indices', 18, '索引'), ('mode', 1, '三角形'), ('material', -1, 'material')]:
            self.expect_invalid(primitive, {key: value}, message)
        self.expect_invalid(self.doc['accessors'][0], {'count': 4}, '缓冲视图')
        self.expect_invalid(self.doc['accessors'][0], {'sparse': {}}, '格式')
        self.expect_invalid(self.doc['bufferViews'][0], {'byteStride': 8}, 'byteStride')
        self.expect_invalid(self.doc, {'skins': [{}]}, 'joints')
        self.expect_invalid(self.doc, {'skins': [dict(joints=[0, 0])]}, '重复')
        self.expect_invalid(self.doc, {'skins': [dict(joints=[1])]}, 'joint')

    def test_invalid_animation_channels_and_times(self):
        clip = self.doc['animations'][0]
        self.expect_invalid(clip, {'name': ''}, '动作名')
        self.expect_invalid(clip, {'channels': []}, 'channels')
        self.expect_invalid(clip, {'channels': clip['channels'] * 2}, '通道重复')
        self.expect_invalid(clip['channels'][0], {'target': {}}, 'target.node')
        self.expect_invalid(clip['channels'][0]['target'], {'path': 'weights'}, '通道路径')
        self.expect_invalid(clip['samplers'][0], {'interpolation': 'OTHER'}, '插值')
        self.expect_invalid(clip['samplers'][0], {'interpolation': 'CUBICSPLINE'}, '采样数量')
        for value in (None, [], [-1], [True], [float('inf')], [float('nan')]):
            self.expect_invalid(self.doc['accessors'][2], {'max': value}, '结束时间')
        self.expect_invalid(self.doc['accessors'][2], {'min': [2]}, '早于')

    def test_bad_material_metadata(self):
        material = self.doc['materials'][0]
        self.expect_invalid(material, {'extras': {'poe_material': 0}}, 'poe_material')
        self.expect_invalid(material, {'pbrMetallicRoughness': {'baseColorFactor': [1]}}, 'baseColorFactor')
        self.expect_invalid(material, {'emissiveFactor': [1, 0, -1]}, 'emissiveFactor')
        ext = material['extensions']['KHR_materials_emissive_strength']
        self.expect_invalid(ext, {'emissiveStrength': False}, 'emissiveStrength')


class MaterialGraphTests(unittest.TestCase):
    def test_import_preserves_local_texture_dependencies_and_rejects_escape(self):
        from vfxbridge import importer
        def graph(value):
            return dict(parent='Metadata/Effects/Graphs/General/DarkenTex.fxgraph',
                        custom_parameters=[dict(name='scale', parameters=[dict(value=value)]),
                                           dict(name='LocalTexture', parameters=[dict(path='Art/local.dds')])])
        doc = dict(graphinstances=[graph(6), graph(1.8)])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root/'sample.mat'
            path.write_text(json.dumps(doc), encoding='utf-8')
            entry = {}
            self.assertEqual(importer._material(root, 'sample.mat', reader, entry), {})
            self.assertEqual(entry['sourceTextures'], ['Art/local.dds'])
            self.assertEqual(json.loads(entry['sourceMaterial']), doc)
            self.assertTrue(entry['shaderGraphPreview'])
            doc['graphinstances'][0]['custom_parameters'][1]['parameters'][0]['path'] = '../escape.dds'
            path.write_text(json.dumps(doc), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '路径'):
                importer._material(root, 'sample.mat', reader)

    def test_surface_subset_keeps_effect_parameters_scoped(self):
        def graph(name, value):
            return dict(custom_parameters=[dict(name=name, parameters=[dict(value=value)])])
        doc = dict(graphinstances=[graph('scale', 6), graph('scale', 1.8),
                                   graph('EmissiveFactor', 2)])
        self.assertEqual(reader._param_map(doc, names=reader.SURFACE_PARAMETERS),
                         {'EmissiveFactor': {'value': 2}})
        doc['graphinstances'].append(graph('EmissiveFactor', 3))
        with self.assertRaisesRegex(ValueError, '冲突 EmissiveFactor'):
            reader._param_map(doc, names=reader.SURFACE_PARAMETERS)

    def test_surface_subset_still_validates_unselected_texture_paths(self):
        doc = dict(graphinstances=[dict(custom_parameters=[
            dict(name='LocalTexture', parameters=[dict(path='')])])])
        with self.assertRaisesRegex(ValueError, 'LocalTexture.path'):
            reader._param_map(doc, names=reader.SURFACE_PARAMETERS)

    def test_first_parameter_is_the_value_and_duplicates_must_agree(self):
        texture = dict(path='Art/sample.dds')
        first = dict(name='AlbedoTransparency_TEX', parameters=[texture, dict(value='SamplerDynamicWrap')])
        second = dict(name='EmissiveFactor', parameters=[dict(value=2)])
        doc = dict(graphinstances=[dict(custom_parameters=[first, second]), dict(custom_parameters=[first])])
        self.assertEqual(reader._param_map(doc), {'AlbedoTransparency_TEX': texture, 'EmissiveFactor': {'value': 2}})
        doc['graphinstances'][1]['custom_parameters'] = [dict(second, parameters=[dict(value=[1, 2, 3])])]
        with self.assertRaisesRegex(ValueError, '冲突 EmissiveFactor'):
            reader._param_map(doc)

    def test_incomplete_and_invalid_parameters(self):
        for item, message in [({}, '参数名'), (dict(name='x', parameters=[]), 'parameters'),
                              (dict(name='EmissiveColor', parameters=[dict(value=[1])]), 'EmissiveColor'),
                              (dict(name='NormalGlossAO_TEX', parameters=[{}]), 'NormalGlossAO_TEX.path'),
                              (dict(name='RoughnessFactor', parameters=[dict(value='1')]), 'RoughnessFactor')]:
            with self.subTest(item=item), self.assertRaisesRegex(ValueError, message):
                reader._param_map(dict(graphinstances=[dict(custom_parameters=[item])]))
