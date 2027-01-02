"""Small synthetic native-reader GLBs. No Blender or external data required."""
import argparse
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from importlib.util import find_spec

from vfxbridge import common, compare

if find_spec('numpy'):
    from vfxbridge import corners


def mesh(path, *, split=False, joint=0, weight=255, n=1., u=0., missing=False, reorder=False):
    idx = [0, 1, 2, 4 if split else 0, 2, 3]
    pos = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
    if split:
        pos.append(pos[0])
    count = len(pos)
    attrs = {}
    primitive = dict(indices=0, material=0, attributes=attrs)
    data = bytearray()
    doc = dict(asset=dict(version='2.0'), accessors=[], bufferViews=[], meshes=[dict(primitives=[primitive])],
               skins=[dict(joints=[1,0] if reorder else [0,1])], nodes=[dict(name='hip'),dict(name='leg')],
               materials=[dict(name='sample')])
    rows = [('', 'H', 5123, [(i,) for i in idx]), ('POSITION','3f',5126,pos),
            ('NORMAL','3f',5126,[(0,0,n)]*count), ('TEXCOORD_0','2f',5126,[(u,0)]*count),
            ('JOINTS_0','4B',5121,[(joint,1-joint,0,0)]*count),
            ('WEIGHTS_0','4B',5121,[(weight,255-weight,0,0)]*count)]
    for i,(key,fmt,kind,values) in enumerate(rows):
        if i:
            attrs[key] = i
        start = len(data)
        for v in values:
            data.extend(struct.pack('<'+fmt,*v))
            if key == 'POSITION':
                data.extend(bytes(4))
        doc['bufferViews'].append(dict(buffer=0,byteOffset=start,byteLength=len(data)-start))
        if key=='POSITION':
            doc['bufferViews'][-1]['byteStride']=16
        doc['accessors'].append(dict(type='VEC'+fmt[0] if i else 'SCALAR', bufferView=i,
                                componentType=kind, count=len(values), normalized=key=='WEIGHTS_0'))
    if missing:
        del attrs['NORMAL']
    doc['buffers']=[dict(byteLength=len(data))]
    body = json.dumps(doc).encode()
    body += b' '*(-len(body)%4)
    path.write_bytes(struct.pack('<4sIII4s', b'glTF',2,len(body)+28+len(data),len(body),b'JSON')+
                     body+struct.pack('<II',len(data),0x004E4942)+data)


@unittest.skipUnless(find_spec('numpy'), 'geometry comparisons need NumPy')
class CompareTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.a, self.b = self.root/'a.glb', self.root/'b.glb'
        mesh(self.a)

    def test_splits_and_joint_reordering_do_not_change_corners(self):
        mesh(self.b, split=True, joint=1, reorder=True)
        result = corners.geometry(self.a, self.b)
        self.assertTrue(result['ok'])
        self.assertEqual((result['vertices'],result['splits'],result['joins'],result['corners']),([4,5],1,0,6))
        self.assertEqual(corners.geometry(self.b, self.a)['joins'],1)

    def test_uv_and_normal_changes_identified(self):
        mesh(self.b, n=-1, u=.25)
        result = corners.geometry(self.a, self.b)
        self.assertFalse(result['ok'])
        self.assertEqual(result['errors']['normal'],2.)
        self.assertEqual(set(result['exceeded']),{'uv','normal'})

    def test_bones_and_weights_compared_by_name(self):
        mesh(self.b, joint=1)
        with self.assertRaisesRegex(ValueError, '绑定'):
            corners.geometry(self.a, self.b)
        mesh(self.a, weight=200)
        mesh(self.b, weight=199)
        result = corners.geometry(self.a, self.b)
        self.assertEqual(result['exceeded'],['weight'])
        self.assertAlmostEqual(result['errors']['weight'],1/255)

    def test_bad_geometry_is_never_skipped(self):
        for change in (dict(n=float('nan')), dict(missing=True)):
            mesh(self.b, **change)
            with self.assertRaises(ValueError):
                corners.geometry(self.a,self.b)
        self.a.write_bytes(self.a.read_bytes()[:-1])
        with self.assertRaises(ValueError):
            corners.Mesh(self.a)

    def imported(self, key, *, texture='same', header='same', legacy=False):
        path = self.root/key
        path.mkdir()
        mesh(path/'native.glb')
        (path/'source.blend').write_bytes(b'fixture')
        common.dump(path/'recipe.json',{})
        item = dict(name='Layer',fps=24, actions={},kind='effect',native=dict(animations=[]),
                    inputs={'Art/paint.dds':texture,'Art/test.ast':key}, glb='native.glb',blend='source.blend',
                    glbSha256=common.digest(path/'native.glb'),blendSha256=common.digest(path/'source.blend'))
        if header is not None:
            item['inputs']['Art/paint.dds.header'] = header
        if not legacy:
            item['missingDdsHeaders'] = [] if header is not None else ['Art/paint.dds.header']
        common.dump(path/'report.json',dict(schema='vfxbridge.import/1',ok=True,assets=[item],
                    recipeSha256=common.digest(path/'recipe.json')))
        return path

    def test_import_changes_refused_and_no_reuse(self):
        a,b = self.imported('a'),self.imported('b')
        (a/'source.blend').write_bytes(b'changed')
        args = argparse.Namespace(cmd='compare',before=a,after=b,out=self.root/'report',frames_only=True)
        with self.assertRaisesRegex(ValueError,'变化'):
            compare.execute(args)
        report = common.load(args.out/'report.json')
        self.assertFalse(report['ok'])
        self.assertTrue((args.out/'对照报告.md').is_file())
        with self.assertRaises(FileExistsError):
            compare.execute(args)

    def matching_motion(self, script, params, log):
        job = common.load(params[0]/'job.json')['assets'][0]
        self.assertEqual(job['substeps'], 2)
        common.dump(params[0]/job['output'], dict(ok=True, name='Layer', samples=3, errors={}))

    def test_detect_material_loss_even_when_motion_matches(self):
        a = self.imported('a')
        cases = [('texture', dict(texture='changed'), 'Art/paint.dds'),
                 ('header', dict(header='changed'), 'Art/paint.dds.header'),
                 ('removed', dict(header=None), 'Art/paint.dds.header'),
                 ('recorded', dict(legacy=True, header='changed'), 'Art/paint.dds.header')]
        for name, changes, ref in cases:
            with self.subTest(name=name):
                args = argparse.Namespace(cmd='compare', before=a, after=self.imported(name, **changes),
                                          out=self.root/(name+'-result'), frames_only=False)
                with patch.object(compare, 'blender', side_effect=self.matching_motion):
                    with self.assertRaisesRegex(ValueError, '对照有差异'):
                        compare.execute(args)
                result = common.load(args.out/'report.json')
                self.assertEqual(result['summary']['materialChanges'], 1)
                self.assertEqual(result['summary']['uncheckedHeaders'], 0)
                self.assertFalse(result['ok'])
                self.assertEqual(result['assets'][0]['materials']['changed'], [ref])

    def test_legacy_untracked_headers_are_disclosed_without_false_mismatches(self):
        old = self.imported('old', legacy=True, header=None)
        new = self.imported('new')
        other = self.imported('other', legacy=True, header=None)
        for index, (a, b) in enumerate([(old, new), (new, old), (old, other)]):
            args = argparse.Namespace(cmd='compare', before=a, after=b, out=self.root/str(index), frames_only=False)
            with patch.object(compare, 'blender', side_effect=self.matching_motion):
                compare.execute(args)
            result = common.load(args.out/'report.json')
            self.assertTrue(result['ok'])
            self.assertEqual(result['summary']['materialChanges'], 0)
            self.assertEqual(result['summary']['uncheckedHeaders'], 1)
            self.assertEqual(result['assets'][0]['materials']['uncheckedHeaders'], ['Art/paint.dds.header'])
            self.assertIn('旧导入报告缺少 1 份 DDS 头文件记录', (args.out/'对照报告.md').read_text('utf-8'))
