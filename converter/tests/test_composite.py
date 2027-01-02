import argparse
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from vfxbridge import composite, exporter, importer
from vfxbridge.bundles import validate_files, verify_bundle
from vfxbridge.common import PIPELINE, digest, dump, load, run


class MapRestoreTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.recipe = self.base/'edit/recipe.json'
        self.report = self.base/'edit/report.json'
        self.bundle = self.base/'build'
        self.manifest = self.bundle/'b2p-manifest.json'
        self.root = self.bundle/'payload'
        self.mat = 'Art/Models/textures/Probe_glass.mat'
        self.normal = 'Art/Models/textures/Probe_flat-normal.dds'
        self.archive_path = 'work/Probe/000-NormalGlossAO_TEX.dds'
        spec = dict(name='Probe', kind='effect', source='Probe.blend')
        dump(self.recipe, dict(schemaVersion=2, assets=[spec]))
        blend = self.recipe.parent/spec['source']
        blend.write_bytes(b'original')
        folder = self.recipe.parent/'work/Probe'
        folder.mkdir(parents=True)
        self.inputs = {self.mat: 'original hash'}
        self.archive = {}
        for key, suffix in [('dds', ''), ('header', '.header')]:
            file = self.recipe.parent/(self.archive_path + suffix)
            file.write_bytes(key.encode())
            ref = self.normal + suffix
            self.inputs[ref] = digest(file)
            self.archive[key] = dict(source=ref, path=self.archive_path + suffix, bytes=file.stat().st_size,
                                     sha256=digest(file))
        entry = dict(name='glass', path=self.mat, NormalGlossAO_TEX=self.normal, normalGlossArchive=self.archive)
        self.scene = dict(name='glass', path=self.mat, dataTextures=[self.normal])
        self.asset = dict(name='Probe', kind='effect', blend=blend.name, materials=[entry], inputs=self.inputs,
                          scene={'materials': [self.scene]})
        self.record = dict(schema='vfxbridge.import/1', ok=True, recipeSha256=digest(self.recipe), assets=[self.asset])
        dump(self.report, self.record)
        cp = dict(name='NormalGlossAO_TEX', parameters=[dict(path=self.normal, format='Uncompressed', srgb=False)])
        mat = dict(textures=[dict(filename=self.normal, format='Uncompressed')],
                   graphinstances=[dict(custom_parameters=[cp])])
        (self.root/self.mat).parent.mkdir(parents=True)
        (self.root/self.mat).write_text(json.dumps(mat), 'utf-16-le')
        for suffix in ('', '.header'):
            (self.root/(self.normal + suffix)).write_bytes(b'flat')
        files = [dict(path=f.relative_to(self.root).as_posix(), sha256=digest(f), bytes=f.stat().st_size)
                 for f in self.root.rglob('*') if f.is_file()]
        self.original = {row['path']: row['sha256'] for row in files}
        asset = dict(name='Probe', kind='effect', source=str(blend), sourceSha256=digest(blend), artBase='Art/Models')
        dump(self.manifest, dict(schema='b2p.bundle/2', ok=True, files=files, fileCount=len(files),
                                 totalBytes=sum(f['bytes'] for f in files), assets=[asset]))
        self.glb = dict(materials=[dict(name='glass', extras=dict(poe_material=self.mat))])
        verify = SimpleNamespace(read_glb_json=lambda path: self.glb)
        mocked = patch.dict(sys.modules, {'b2p_verify': verify})
        mocked.start()
        self.addCleanup(mocked.stop)

    def assert_failure(self, message):
        with self.assertRaisesRegex((ValueError, RuntimeError), message):
            composite.restore_maps(self.recipe, self.bundle)
        failed = load(self.manifest)
        self.assertFalse(failed['ok'])
        self.assertRegex(failed['normalGlossError'], message)
        self.assertEqual(self.original, {f.relative_to(self.root).as_posix(): digest(f)
                                         for f in self.root.rglob('*') if f.is_file()})
        self.assertFalse((self.bundle/'native.zip').exists())

    def test_no_maps(self):
        self.asset['materials'][0].pop('normalGlossArchive')
        self.scene['dataTextures'] = []
        dump(self.report, self.record)
        self.assert_failure('没有可复用')

    def test_recipe_changed(self):
        dump(self.recipe, dict(assets=[]))
        self.assert_failure('配方摘要')

    def test_missing_header(self):
        self.archive.pop('header')
        dump(self.report, self.record)
        self.assert_failure('缺少完整')

    def test_damaged_archive(self):
        (self.recipe.parent/self.archive_path).write_bytes(b'bad')
        self.assert_failure('SHA-256')

    def test_not_unique(self):
        self.glb['materials'] *= 2
        self.assert_failure('不唯一')

    def test_shared_material_path_is_ambiguous(self):
        self.glb['materials'].append(dict(name='glass2', extras=dict(poe_material=self.mat)))
        self.assert_failure('无法唯一匹配')

    def test_missing_data_for_one_material_is_not_silently_skipped(self):
        self.asset['materials'][0].pop('normalGlossArchive')
        dump(self.report, self.record)
        self.assert_failure('缺少复合贴图留档')

    def test_wrong_native_material(self):
        self.glb['materials'][0]['extras']['poe_material'] = 'Art/Models/textures/Other_glass.mat'
        self.assert_failure('无法唯一匹配')

    def test_native_failure_never_publishes(self):
        originals = [self.recipe.parent/self.archive[key]['path'] for key in ('dds', 'header')]
        with patch.object(composite, '_checked_pair', return_value=originals), \
                patch.object(composite, 'run', side_effect=RuntimeError('native verification failed')) as native:
            self.assert_failure('native verification failed')
            self.assertIn('--manifest', native.call_args.args[0])


@unittest.skipUnless(os.environ.get('EXILE_IMPORT_FIXTURE'), 'requires the B2P selftest and Blender')
class MapRestoreRoundtrip(unittest.TestCase):
    def test_reuse_complete_pair_and_reject_mismatched_header(self):
        from PIL import Image
        parser = argparse.ArgumentParser()
        commands = parser.add_subparsers()
        importer.add_parser(commands)
        exporter.add_parser(commands)
        with TemporaryDirectory() as temp:
            base = Path(temp).resolve()
            source = Path(os.environ['EXILE_IMPORT_FIXTURE']).resolve()
            if source.suffix.lower() == '.zip':
                dest = base/'unpacked'
                dest.mkdir()
                importer._unpack(source, dest)
                source = dest
            payload, _, rows = importer.inputs(source)
            if 'B2PProbeEffect' not in {a['name'] for a in rows}:
                self.skipTest('requires a synthetic B2P effect')
            root = shutil.copytree(payload, base/'payload')
            dds = next(root.rglob('B2PProbeEffect_flat-normal.dds'))
            header = dds.with_suffix('.dds.header')
            flat_header = header.read_bytes()
            image = Image.new('RGBA', (32, 32), (110, 130, 240, 60))
            image.putpixel((5, 6), (90, 50, 220, 170))
            image.save(base/'test.png')
            dds.unlink()
            header.unlink()
            run([PIPELINE, 'convert-dds', '--in', base/'test.png', '--out', dds, '--format', 'rgba8'],
                base/'convert.log')
            edit, output = base/'edit', base/'bundle'
            for cmd, src, dst, options in [('import', next(root.rglob('B2PProbeEffect.ao')), edit, []),
                                           ('export', edit/'recipe.json', output, ['--restore-normal-maps'])]:
                args = parser.parse_args([cmd, '--input', str(src), '--out', str(dst), *options])
                args.handler(args)
            verify_bundle(output/'native.zip')
            row, = validate_files(output)['normalGlossRestored']
            restored = output/'payload'/row['texture']
            self.assertEqual(digest(restored), digest(dds))
            self.assertEqual(digest(restored.with_suffix('.dds.header')), digest(header))
            asset = load(edit/'report.json')['assets'][0]
            material, = asset['materials']
            # Even a self-consistent report cannot establish an incorrect pairing.
            bad = material['normalGlossArchive']['header']
            path = edit/bad['path']
            path.write_bytes(flat_header)
            bad.update(sha256=digest(path), bytes=len(flat_header))
            asset['inputs'][bad['source']] = digest(path)
            with self.assertRaisesRegex(ValueError, '无法确认配对'):
                composite._checked_pair(edit, asset, material, base/'bad-pair')
