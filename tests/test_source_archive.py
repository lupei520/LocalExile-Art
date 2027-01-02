"""Repository packaging, using a standalone set of miniature source files."""
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools import source_archive as archive


class SourceArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tools = ExitStack()
        self.addCleanup(self.tools.close)
        self.root = Path(self.tools.enter_context(TemporaryDirectory())).resolve()
        self.tools.enter_context(patch.object(archive, 'ROOT', self.root))
        self.git = self.tools.enter_context(patch.object(archive, 'git'))
        self.files = sorted(archive.REQUIRED | {'converter/启动.cmd'})
        for name in self.files:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'example\r\nline\n')
        self.extra = self.root/'additions.txt'
        self.extra.write_text('converter/tests/test_more.py\n', 'utf-8')
        self.addition = self.root/'converter/tests/test_more.py'
        self.addition.parent.mkdir(parents=True)
        self.addition.write_bytes(b'example\n')
        self.git.return_value = ('\0'.join(self.files)+'\0').encode()

    def test_preview_is_repeatable_and_explicit(self):
        (self.root/'secret.blend').write_bytes(b'not included')
        outputs = [archive.build(self.root/name, self.extra) for name in ('first', 'second')]
        self.assertEqual(outputs[0].read_bytes(), outputs[1].read_bytes())
        expected = sha256(outputs[0].read_bytes()).hexdigest()
        self.assertEqual((outputs[0].parent/'SHA256SUMS.txt').read_text('ascii').split()[0], expected)
        with ZipFile(outputs[0]) as zipped:
            self.assertEqual(set(zipped.namelist()), {archive.PREFIX + name for name in [*self.files, 'converter/tests/test_more.py']})
            self.assertEqual(zipped.read(archive.PREFIX+'bridge.py'), b'example\nline\n')
            self.assertEqual(zipped.read(archive.PREFIX+'converter/启动.cmd'), b'example\r\nline\r\n')
        with self.assertRaises(FileExistsError):
            archive.build(outputs[0].parent, self.extra)

    def test_no_external_or_local_payloads(self):
        for name in ('../other.py', '/dir/source.py', 'C:/data.py', 'tools/obj/log.txt', 'HANDOFF.md',
                     '.local/check.json', 'data.ggpk', 'converter/game.dll', 'game.blend', 'keys.env',
                     '.env.private.py', 'client.zip', 'public/art/spells/player.json', 'foo\\bar.py'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                archive.check_name(name)
        for name in ('bridge.py', 'Bridge.py', 'public/art/untracked.blend'):
            self.extra.write_text(name, 'utf-8')
            (self.root/'public/art').mkdir(parents=True, exist_ok=True)
            (self.root/'public/art/untracked.blend').touch()
            with self.subTest(name=name), self.assertRaises(ValueError):
                archive.build(self.root/'refused', self.extra)
            self.assertFalse((self.root/'refused').exists())

    def test_release_uses_only_git_archive_of_clean_commit(self):
        def simulate_git(op, *args):
            if op == 'rev-parse':
                return b'abc1234\n'
            if op == 'status':
                return b''
            self.assertEqual(op, 'archive')
            self.assertEqual(args[-1], 'HEAD')
            dest = next(x.split('=', 1)[1] for x in args if x.startswith('--output='))
            with ZipFile(dest, 'x') as z:
                for name in self.files:
                    z.writestr(archive.PREFIX+name, b'committed')
            return b''
        self.git.side_effect = simulate_git
        result = archive.build(self.root/'release')
        self.assertEqual(result.name, 'LocalExile-Art-abc1234.zip')
        with ZipFile(result) as z:
            self.assertEqual(z.read(archive.PREFIX+'bridge.py'), b'committed')
        self.git.side_effect = [b'abc1234', b' M bridge.py']
        with self.assertRaisesRegex(ValueError, 'HEAD'):
            archive.build(self.root/'dirty')
        self.assertFalse((self.root/'dirty').exists())
