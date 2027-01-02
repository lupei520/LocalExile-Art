"""Offline regression coverage for the sibling B2P compiler. No game files or deployment."""
import argparse
import contextlib
import io
import json
import os
import struct
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


from vfxbridge.common import B2P


@unittest.skipUnless((B2P/'b2p.py').is_file(), 'requires sibling B2P compiler')
class B2PExternalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(sys, 'path', [str(B2P), *sys.path]):
            import b2p
            cls.compiler = b2p

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()/'清洁 包'
        self.payload = self.root/'payload'
        self.file = self.payload/'Art/Test.fmt'
        self.file.parent.mkdir(parents=True)
        self.file.write_bytes(b'test')
        self.manifest = self.root/'b2p-manifest.json'
        self.asset = dict(name='Test', kind='static', artBase='Art', metaBase='Metadata', fps=24,
                          verification=dict(ok=True, errors=[]))
        self.doc = self.compiler.bundle_manifest(self.payload, 'demo', [self.asset], {})
        self.args = argparse.Namespace(manifest=str(self.manifest), payload='', pipeline='fixture',
                                       work_dir='', source_glb='', json_out=self.root/'report.json', fps=30)

    def verify(self):
        self.manifest.write_text(json.dumps(self.doc), encoding='utf-8-sig')
        with contextlib.redirect_stdout(io.StringIO()):
            return self.compiler.cmd_verify(self.args)

    def test_manifest_works_without_source_or_work_folder(self):
        with patch.object(self.compiler.verify, 'verify_asset', return_value={'ok': True}) as audit:
            self.assertTrue(self.verify()['ok'])
            self.assertEqual(audit.call_args.args[0], self.payload)
            self.assertIsNone(audit.call_args.kwargs['source_glb'])
            self.assertEqual(audit.call_args.kwargs['work_dir'], self.root/'verify-out')
            self.assertEqual(audit.call_args.kwargs['fps'], 24)
            self.args.work_dir = self.root/'other'
            self.verify()
            self.assertEqual(audit.call_args.kwargs['work_dir'], self.root/'other')

    def test_file_integrity_fails_before_native_export(self):
        with patch.object(self.compiler.verify, '_run_native') as export:
            self.file.write_bytes(b'edit')
            with self.assertRaisesRegex(RuntimeError, 'hash/size'):
                self.verify()
            self.file.unlink()
            with self.assertRaisesRegex(RuntimeError, 'missing'):
                self.verify()
            self.file.write_bytes(b'test')
            self.file.with_suffix('.extra').touch()
            with self.assertRaisesRegex(RuntimeError, 'unlisted'):
                self.verify()
            self.assertFalse(json.loads(self.args.json_out.read_text(encoding='utf-8'))['ok'])
            export.assert_not_called()

    def test_reject_empty_failed_duplicate_and_redirected_manifest(self):
        original = self.doc
        for overrides in [dict(assets=[]), dict(ok=False), dict(fileCount=2), dict(totalBytes=3),
                          dict(assets=[self.asset, dict(self.asset, name='TEST')]),
                          dict(assets=[dict(self.asset, verification={'ok': False})]),
                          dict(assets=[dict(self.asset, name='../bad')]),
                          dict(assets=[dict(self.asset, artBase='Art/../other')]),
                          dict(files=[dict(original['files'][0], path='Art/../outside')])]:
            with self.subTest(overrides), patch.object(self.compiler.verify, '_run_native') as export:
                self.doc = dict(original, **overrides)
                with self.assertRaises((ValueError, RuntimeError)):
                    self.verify()
                export.assert_not_called()

    def test_report_and_scratch_cannot_overwrite_input(self):
        with patch.object(self.compiler.verify, '_run_native') as export:
            for conflict in [self.manifest, self.file]:
                self.args.json_out = conflict
                with self.assertRaisesRegex(ValueError, 'overwrite'):
                    self.verify()
            self.args.json_out = ''
            self.args.work_dir = self.payload/'unexpected'
            with self.assertRaisesRegex(ValueError, 'inside'):
                self.verify()
            self.assertFalse(self.args.work_dir.exists())
            self.assertEqual(self.file.read_bytes(), b'test')
            export.assert_not_called()

    def test_blender_fresh_outputs_and_script_errors(self):
        targets = [self.root/'Test.glb', self.root/'Test.blender-report.json']
        for path in targets:
            path.write_bytes(b'original')
        for rc in [0, 1]:
            def fake(cmd, *args, **kwargs):
                self.assertFalse(any(p.exists() for p in targets))
                self.assertIn('--disable-autoexec', cmd)
                self.assertNotEqual(cmd[cmd.index('--python-exit-code') + 1], '0')
                if rc:
                    for path in targets:
                        path.write_bytes(b'invalid')
                return rc, 'simulated'

            with self.subTest(rc=rc), patch.object(self.compiler, '_run', side_effect=fake):
                with self.assertRaisesRegex(RuntimeError, f'rc={rc}'):
                    self.compiler._run_blender('blender', [], targets, self.root/'log', 60)
                self.assertTrue(all(p.read_bytes() == b'original' for p in targets))

    def test_native_export_cannot_reuse_roundtrip(self):
        verifier = self.compiler.verify
        old = self.root/'Test.roundtrip.glb'
        old.write_bytes(b'old')
        with patch.object(verifier, '_run_native', return_value=(0, '')), \
                patch.object(verifier, 'audit_bundle_files', return_value=dict(errors=[], warnings=[])), \
                patch.object(verifier, 'glb_inventory') as inventory:
            report = verifier.verify_asset(self.payload, name='Test', kind='static', art_base='Art',
                                           meta_base='Metadata', native_exe='fake', work_dir=self.root)
            self.assertFalse(report['ok'])
            self.assertFalse(report['roundtrip']['ok'])
            self.assertIsNone(report['roundtrip']['glb'])
            self.assertEqual(old.read_bytes(), b'old')
            inventory.assert_not_called()

    def test_only_matching_blended_back_faces_are_accepted(self):
        """Synthetic native GLB with two copies of a single triangle."""
        check = self.compiler.verify._transparent_backs
        source, output = self.root/'source.glb', self.root/'output.glb'

        def write(path, *, native=False, mode='BLEND', double=True, defect=None):
            pos = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
            rows = [([0, 1, 2, 3, 5, 4], 'H', 5123),
                    (pos * 2, '3f', 5126), ([(0, 0, 1)]*3 + [(0, 0, -1)]*3, '3f', 5126),
                    ([v[:2] for v in pos]*2, '2f', 5126),
                    ([(0, 0, 0, 0)]*6, '4B', 5121), ([(255, 0, 0, 0)]*6, '4B', 5121)]
            doc = dict(asset=dict(version='2.0'), meshes=[dict(primitives=[dict(material=0, indices=0,
                        attributes=dict(POSITION=1, NORMAL=2, TEXCOORD_0=3, JOINTS_0=4, WEIGHTS_0=5))])],
                       materials=[dict(name='Film', alphaMode=mode, doubleSided=double)], accessors=[], bufferViews=[])
            data = bytearray()
            for i, (values, fmt, kind) in enumerate(rows):
                if defect == i:
                    values[-1] = 5 if i == 0 else (2,) * len(values[-1])
                offset = len(data)
                for v in values[:6 if native else 3]:
                    data.extend(struct.pack('<'+fmt, *((v,) if i == 0 else v)))
                doc['bufferViews'].append(dict(buffer=0, byteOffset=offset, byteLength=len(data)-offset))
                doc['accessors'].append(dict(type=('SCALAR' if not i else 'VEC'+fmt[0]),
                    count=6 if native else 3, componentType=kind, bufferView=i))
                data.extend(bytes(-len(data)%4))
            doc['buffers'] = [dict(byteLength=len(data))]
            js = json.dumps(doc).encode()
            js += b' '*(-len(js)%4)
            path.write_bytes(struct.pack('<4sIII4s', b'glTF', 2, 28+len(js)+len(data), len(js), b'JSON') + js
                             + struct.pack('<II', len(data), 0x004E4942) + data)

        write(source)
        write(output, native=True)
        for rigged in (True, False):
            self.assertEqual(check(source, output, rigged), 1)
        for field in range(6):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'back face mismatch'):
                write(output, native=True, defect=field)
                check(source, output, True)
        write(output, native=True)
        for mode, double in [('MASK', True), ('BLEND', False), ('OPAQUE', True)]:
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, 'triangle change'):
                write(source, mode=mode, double=double)
                check(source, output, False)

    def test_rebuild_isolates_previous_payload(self):
        def fail(spec, root, *args):
            self.assertFalse(any(root.iterdir()))
            (root/'partial').touch()
            raise ValueError('failed')

        with patch.object(self.compiler, '_build_asset', side_effect=fail):
            with self.assertRaisesRegex(ValueError, 'failed'):
                self.compiler.build_asset(self.asset, self.payload, self.root/'work', 'mod', 'fake', 'blender')
        self.assertEqual(self.file.read_bytes(), b'test')
        self.assertFalse((self.payload/'partial').exists())

    @unittest.skipUnless(os.getenv('EXILE_IMPORT_FIXTURE'), 'requires Blender and native pipeline')
    def test_static_emission_factor_survives_fmt_conversion(self):
        b2p = self.compiler
        blender = os.environ.get('BLENDER_EXE') or str(b2p.DEFAULT_BLENDER)
        native = os.environ.get('EXILE_PIPELINE') or str(b2p.DEFAULT_PIPELINE)
        fixture = self.root/'static.blend'
        b2p._run_blender(blender, ['--python', b2p.BLENDER_DIR/'tests/make_test_blend.py', '--',
                                   '--effect', '--out-blend', fixture], [fixture], self.root/'create.log', 120)
        with contextlib.redirect_stdout(io.StringIO()):
            asset = b2p.build_asset(dict(name='Ember', kind='static', source=str(fixture)), self.root/'new',
                                    self.root/'work', 'test', native, blender)
        self.assertTrue(asset['verification']['ok'])
        mat, = (self.root/'new').rglob('*.mat')
        params = b2p.verify._param_map(json.loads(b2p.verify._decode_text(mat)))
        self.assertEqual(params['EmissiveFactor']['value'], [3.2, 3.2, 3.2])


if __name__ == '__main__':
    unittest.main()
