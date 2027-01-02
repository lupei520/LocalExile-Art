"""Workflow contract tests, without a game directory, a Blender process or a display."""
from importlib.util import find_spec
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from vfxbridge import cli, common, diagnostics, exporter


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(prefix='测试 工程 ')
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.source = self.root / 'Dial.blend'
        self.source.write_bytes(b'fixture')
        self.dest = self.root / 'out'

    def test_demo_keeps_child_paths_and_native_flag(self):
        for flags, capability in (([], 'demo'), (['--native'], 'export')):
            with patch.object(diagnostics, 'require') as require, patch.object(subprocess, 'run') as run:
                run.return_value.returncode = 5
                self.assertEqual(cli.main(['demo', '--out', str(self.dest), *flags]), 5)
                require.assert_called_once_with(*diagnostics.REQUIREMENTS[capability])
                cmd = run.call_args.args[0]
                self.assertTrue(cmd[cmd.index('--out') - 1].is_file())
                self.assertEqual(cmd[cmd.index('--out') + 1:], [self.dest, *flags])
                for key, path in common.child_environment().items():
                    self.assertEqual(run.call_args.kwargs['env'][key], path)
        self.assertFalse(self.dest.exists())

    def test_animated_failure_keeps_log_without_partial_assets(self):
        def fake_bake(script, paths, log, source):
            self.assertEqual(source, self.source)
            self.assertEqual(common.load(paths[0] / 'job.json')['materialMode'], 'preserve')
            log.write_text('UV layout changed', 'utf-8')
            (paths[0] / 'tmp.blend').touch()
            raise RuntimeError(f'bad UV log {log}')

        with patch.object(exporter, 'blender', side_effect=fake_bake), patch.object(diagnostics, 'require'):
            with self.assertRaises(RuntimeError) as caught:
                cli.main(['--debug', 'export', '--input', str(self.source), '--out', str(self.dest),
                          '--kind', 'animated', '--material-mode', 'preserve'])
        self.assertIn(str(self.dest/'bake.log'), str(caught.exception))
        self.assertEqual(list(self.dest.iterdir()), [self.dest/'bake.log'])
        self.assertEqual(self.source.read_bytes(), b'fixture')

    @unittest.skipUnless(find_spec('tkinter'), 'Tk bindings not installed')
    def test_desktop_animated_forwards_material_and_rate_without_rig(self):
        from vfxbridge.desktop import conversion_args
        args, target = conversion_args('export', str(self.source), str(self.dest), kind='无骨骼动画',
                                       name='Dial', material='保留材质', armature='Rig', actions='old', fps='48')
        self.assertEqual(target, self.dest)
        self.assertEqual(args[5:], ['--kind', 'animated', '--name', 'Dial', '--material-mode', 'preserve', '--fps', '48'])
        with self.assertRaisesRegex(ValueError, '帧率'):
            conversion_args('export', str(self.source), str(self.dest), kind='无骨骼动画', name='Dial', fps='0')

    @unittest.skipUnless(find_spec('tkinter'), 'Tk bindings not installed')
    def test_desktop_demo_and_package_routes(self):
        from vfxbridge.desktop import conversion_args, fresh_folder
        target = fresh_folder(self.root, Path(), 'assemble')
        args, path = conversion_args('assemble', '', str(target))
        self.assertEqual(args, ['demo', '--out', str(path)])
        target.mkdir()
        self.assertEqual(fresh_folder(self.root, Path(), 'assemble').name, 'TideDial-02')
        with self.assertRaises(ValueError):
            conversion_args('assemble', '', str(target))
        archive = self.root/'project.zip'
        archive.touch()
        self.assertEqual(conversion_args('inspect', str(archive), ''), (['inspect', '--input', str(archive)], None))
        self.assertEqual(conversion_args('unpack-project', str(archive), str(self.dest))[1], self.dest)
