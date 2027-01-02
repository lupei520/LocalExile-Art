"""Exercise settings in fresh interpreters without relying on a local gallery."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from vfxbridge import common, native, settings


class PathSettingsTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.gallery = self.base / '本地 图库'
        for relative in ('art/vfx/works.json', 'art/spells/ledger.py', 'browse.py'):
            file = self.gallery / relative
            file.parent.mkdir(exist_ok=True, parents=True)
            file.touch()
        self.config = self.base / '设置 目录' / 'config.json'
        self.config.parent.mkdir()

    def run_probe(self, values, **overrides):
        self.config.write_text(json.dumps(values), 'utf-8-sig')
        env = {k: v for k, v in os.environ.items() if k not in settings.KEYS}
        env.update(EXILE_CONFIG=str(self.config.relative_to(self.base)), **overrides)
        # Run a second interpreter through the production subprocess helper.
        # The package is added explicitly so no gallery, cwd or PYTHONPATH is needed.
        bootstrap = f'import sys; sys.path.insert(0, {str(settings.SCRIPTS.parent)!r}); '
        inspect = bootstrap + (
            'import json, os; from vfxbridge import settings as s; '
            'print(json.dumps(dict(cwd=os.getcwd(), gallery=s.GALLERY, root=str(s.ROOT), '
            'local=str(s.LOCAL), env=s.child_environment())))'
        )
        code = bootstrap + (
            'import json; from pathlib import Path; from vfxbridge import common; '
            f'common.run([sys.executable, "-I", "-B", "-c", {inspect!r}], Path("child.log")); '
            'print(json.dumps(dict(cwd=str(common.CWD), env=common.child_environment())))'
        )
        result = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', code],
                                cwd=self.base, env=env, capture_output=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        first = json.loads(result.stdout)
        child = common.load(self.base / 'child.log')
        self.assertEqual(first['env'], child['env'])
        self.assertEqual(Path(first['cwd']), Path(child['cwd']))
        self.assertEqual(Path(child['env']['EXILE_CONFIG']), self.config)
        return child

    def test_relative_paths_follow_config_and_environment_precedence(self):
        values = {k: 'tools/' + k for k in settings.KEYS}
        values['EXILE_ART_ROOT'] = '../' + self.gallery.name
        child = self.run_probe(values, EXILE_HOME='导出 目录', BLENDER_EXE='工具/blender.exe')
        self.assertTrue(child['gallery'])
        self.assertEqual(Path(child['cwd']), self.gallery)
        self.assertEqual(Path(child['local']), self.base / '导出 目录')
        self.assertEqual(Path(child['env']['BLENDER_EXE']), self.base / '工具/blender.exe')
        for key in ('EXILE_B2P', 'EXILE_SHAPER', 'FFMPEG_EXE', 'EXILE_PIPELINE', 'EXILE_OOZ'):
            self.assertEqual(Path(child['env'][key]), self.config.parent / 'tools' / key)

    def test_invalid_gallery_cannot_break_or_redirect_a_child(self):
        for invalid in ('missing', str(self.config.relative_to(self.base))):
            with self.subTest(invalid=invalid):
                child = self.run_probe({}, EXILE_ART_ROOT=invalid, EXILE_HOME='out')
                self.assertFalse(child['gallery'])
                self.assertEqual(Path(child['cwd']), settings.SCRIPTS)
                self.assertEqual(Path(child['root']), self.base / invalid)
                self.assertEqual(Path(child['local']), self.base / 'out')
                self.assertFalse((self.base / 'out').exists())

    def test_invalid_configuration_reports_its_path(self):
        for data in ('{', '[]', '{"UNKNOWN": "x"}', '{"EXILE_HOME": " "}'):
            self.config.write_text(data, 'utf-8')
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, 'config.json'):
                settings.read_config(self.config)


class GalleryWorkspaceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / 'gallery'
        self.local = self.root / '.local'
        self.output = self.root.parent / 'new output'
        self.work = dict(id='ART-VFX-001', sourceFile='art/vfx/original.py', frames=[0, 1],
                         blendFile='.local/vfx/test/a.blend', previewFile='.local/vfx/test/a.webm',
                         coverFile='.local/vfx/test/a.png')
        for key in ('sourceFile', 'blendFile', 'previewFile', 'coverFile'):
            file = self.root / self.work[key]
            file.parent.mkdir(exist_ok=True, parents=True)
            file.write_bytes(b'original')
        for module, changes in [
            (common, dict(ROOT=self.root, ART=self.root/'art/vfx', LOCAL=self.output,
                          GALLERY_LOCAL=self.local, STATE=self.output/'bridge', require_gallery=lambda: None)),
            (native, dict(GALLERY=True, GALLERY_LOCAL=self.local, STATE=self.output/'bridge')),
        ]:
            context = patch.multiple(module, **changes)
            context.start()
            self.addCleanup(context.stop)

    def test_gallery_sources_stay_readable_under_another_home(self):
        original = self.root / self.work['blendFile']
        self.assertEqual(common.workfile(self.work), original)
        self.assertEqual(common.workdir(self.work), original.parent)
        common.prepare(self.work)
        self.assertFalse(self.output.exists())
        override = self.output / 'vfx/test/a.blend'
        override.parent.mkdir(parents=True)
        override.write_bytes(b'edited')
        self.assertEqual(common.workfile(self.work), override)
        self.assertEqual(original.read_bytes(), b'original')

    def test_new_outputs_and_spell_sources_keep_ledger_subdirectories(self):
        spell = dict(code='g1', blendFile='.local/spells/g1/g1.blend')
        self.assertEqual(common.workfile(spell), self.output / 'spells/g1/g1.blend')
        original = self.root / spell['blendFile']
        original.parent.mkdir(parents=True)
        original.touch()
        self.assertEqual(common.workfile(spell), original)
        for value in ('../escape.blend', '.local/vfx/../bad.blend', '.local/spells/wrong.blend'):
            with self.subTest(path=value), self.assertRaises(ValueError):
                common.workfile(dict(self.work, blendFile=value))

    def test_existing_build_is_used_until_an_override_succeeds(self):
        uid = self.work['id']
        old = self.local / 'bridge/builds' / uid
        new = self.output / 'bridge/builds' / uid
        common.dump(old / 'current.json', dict(build='previous'))
        new.mkdir(parents=True)
        self.assertEqual(native.current(uid), old / 'previous')
        common.dump(new / 'current.json', dict(build='updated'))
        self.assertEqual(native.current(uid), new / 'updated')
        self.assertEqual(common.load(old / 'current.json'), dict(build='previous'))
        common.dump(new / 'current.json', dict(build='../escape'))
        with self.assertRaises(ValueError):
            native.current(uid)

    def test_build_only_creates_its_workspace(self):
        with patch.object(common, 'require_gallery'), patch.object(native, 'blender', side_effect=RuntimeError('stop')):
            with self.assertRaisesRegex(RuntimeError, 'stop'):
                native.build(dict(self.work, coverFrame=0))
        self.assertFalse((self.local / 'bridge').exists())
        self.assertEqual(len(list((self.output / 'bridge/builds').glob('*/*/job.json'))), 1)
