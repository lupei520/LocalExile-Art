import argparse
from contextlib import redirect_stdout
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from vfxbridge import assembly, exporter
from vfxbridge.common import digest, dump, load


class AssemblyTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve() / '分层工程'
        self.folder.mkdir()
        self.out = self.folder / '预览'
        self.recipe = self.folder / 'recipe.json'
        self.assets = []
        for name in ('Fire_01', 'Fire_02'):
            source = self.folder / (name + '.blend')
            source.write_bytes(name.encode())
            self.assets.append(dict(name=name, kind='effect', source=source.name, fps=24, armature='skeleton',
                                    actions=['play'], animations=dict(play=dict(playback='once', events=[]))))
        self.write_recipe()

    def write_recipe(self):
        dump(self.recipe, dict(schemaVersion=2, mod='test', assets=self.assets))

    def run_assembly(self, worker):
        parser = argparse.ArgumentParser()
        assembly.add_parser(parser.add_subparsers())
        args = parser.parse_args(['assemble', '--input', str(self.recipe), '--out', str(self.out)])
        with patch.object(assembly, 'blender', side_effect=worker), redirect_stdout(io.StringIO()):
            args.handler(args)

    def fake_worker(self, script, args, log):
        self.assertEqual(script.name, 'assembly_scene.py')
        self.assertEqual(args, [self.out])
        job = load(self.out / 'job.json')
        (self.out / 'checking.blend').write_bytes(b'preview')
        dump(self.out / 'scene.json', dict(layers=[dict(name=row['name']) for row in job['layers']],
                                           frames=[0, 24], triangles=20))

    def test_portable_plan_from_directory_and_recipe(self):
        plan = assembly._plan(self.folder, self.out)
        self.assertEqual(plan, assembly._plan(self.recipe, self.out))
        self.assertEqual((plan['action'], plan['fps'], plan['playback']), ('play', 24, 'once'))
        self.assertEqual(plan['recipe'], '../recipe.json')
        self.assertEqual([a['source'] for a in plan['layers']], ['../Fire_01.blend', '../Fire_02.blend'])
        self.assertFalse(self.out.exists())

    def test_publish_and_refuse_overwrite(self):
        self.run_assembly(self.fake_worker)
        report = load(self.out / 'report.json')
        self.assertTrue(report['ok'])
        self.assertTrue(assembly.is_preview(self.out / 'preview.blend'))
        self.assertEqual(report['previewSha256'], digest(self.out / 'preview.blend'))
        self.assertFalse((self.out / 'checking.blend').exists())
        with self.assertRaises(FileExistsError):
            self.run_assembly(self.fake_worker)

    def test_preview_guard_distinguishes_user_files(self):
        path = self.folder / 'preview.blend'
        path.write_bytes(b'original')
        self.assertFalse(assembly.is_preview(path))
        dump(self.folder / 'report.json', dict(schema='vfxbridge.import/1'))
        self.assertFalse(assembly.is_preview(path))
        dump(self.folder / 'job.json', dict(schema='vfxbridge.assembly/1'))
        self.assertTrue(assembly.is_preview(path))
        self.assertFalse(assembly.is_preview(self.folder / 'Fire_01.blend'))

    def test_prevent_preview_export_directly_and_via_recipe(self):
        self.run_assembly(self.fake_worker)
        self.assets[0]['source'] = '预览/preview.blend'
        self.write_recipe()
        dest = self.folder / 'native'
        for source in (self.out / 'preview.blend', self.recipe):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, '同步预览'):
                exporter.export(SimpleNamespace(input=source, out=dest))
            self.assertFalse(dest.exists())

    def test_reject_mixed_layers_or_different_clocks(self):
        for change in [dict(kind='static'), dict(kind='rigged'), dict(fps=30), dict(fps=True),
                       dict(armature=''), dict(actions=['play', 'idle']), dict(actions='play'),
                       dict(actions=['idle'], animations=dict(idle=dict(playback='once'))),
                       dict(animations=dict(play=dict(playback='loop'))), dict(animations={})]:
            with self.subTest(change=change):
                dump(self.recipe, dict(schemaVersion=2, assets=[self.assets[0], dict(self.assets[1], **change)]))
                with self.assertRaises(ValueError):
                    self.run_assembly(self.fake_worker)
                self.assertFalse(self.out.exists())

    def test_reject_unrelated_sources_and_duplicates(self):
        (self.folder.parent / 'outside.blend').write_bytes(b'outside')
        for change in [dict(source='../outside.blend'), dict(source='missing.blend'),
                       dict(source='recipe.json'), dict(source='Fire_01.blend'), dict(name='fire_01')]:
            with self.subTest(change=change):
                dump(self.recipe, dict(schemaVersion=2, assets=[self.assets[0], dict(self.assets[1], **change)]))
                with self.assertRaises(ValueError):
                    assembly._plan(self.recipe, self.out)

    def test_abort_if_layer_changed_during_link(self):
        def changed(*args):
            self.fake_worker(*args)
            (self.folder / 'Fire_01.blend').write_bytes(b'edited')

        with self.assertRaisesRegex(ValueError, '工程已变化'):
            self.run_assembly(changed)
        self.assertFalse(load(self.out / 'report.json')['ok'])
        self.assertFalse((self.out / 'preview.blend').exists())
        self.assertFalse((self.out / 'checking.blend').exists())

    def test_abort_on_missing_layer_after_reopen(self):
        def incomplete(*args):
            self.fake_worker(*args)
            dump(self.out / 'scene.json', dict(layers=[dict(name='Fire_01')]))

        with self.assertRaises(ValueError):
            self.run_assembly(incomplete)
        self.assertFalse(load(self.out / 'report.json')['ok'])
        self.assertFalse((self.out / 'preview.blend').exists())


if __name__ == '__main__':
    unittest.main()
