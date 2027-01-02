"""Package integrity tests require only the standard library and temporary files."""
import argparse
import contextlib
import hashlib
import io
import json
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from vfxbridge import bundles, importer
from vfxbridge.inspect_bundle import NATIVE, PREVIEW, PROJECT, RECIPE, REPORT, add_parser, inspect_archive, inspect_bundle
from vfxbridge.project import _write_checked, unpack_project


def encoded(doc):
    return json.dumps(doc, ensure_ascii=False).encode('utf-8')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def native(data=b'mesh', *, kind='static', files=None):
    if files is None:
        files = {'Art/Spark.fmt': data, 'Metadata/Spark.ao': b'fixed_mesh = "Art/Spark.fmt"'}
    rows = [dict(path=path, bytes=len(content), sha256=sha(content)) for path, content in files.items()]
    asset = dict(name='Spark', kind=kind, metaBase='Metadata', artBase='Art', verification={'ok': True},
                 fps=24, animations=[])
    doc = dict(schema='b2p.bundle/2', ok=True, mod='test', assets=[asset], files=rows,
               fileCount=len(rows), totalBytes=sum(row['bytes'] for row in rows), generator={}, createdUtc='test')
    return {NATIVE: encoded(doc), **{'payload/' + path: data for path, data in files.items()}}


def project(source='Spark.blend', *, report_changes=None):
    layer = dict(name='Spark', kind='effect', source=source, fps=24, armature='Rig', actions=['play'],
                 animations={'play': dict(playback='once')})
    files = {RECIPE: encoded(dict(schemaVersion=2, assets=[layer])), PREVIEW: b'preview',
             'Spark.blend': b'layer', '使用说明.txt': '只读验收'.encode('utf-8')}
    report = dict(schema='vfxbridge.assembly/1', ok=True, recipe='../recipe.json', recipeSha256=sha(files[RECIPE]),
                  preview='preview.blend', previewSha256=sha(files[PREVIEW]), requirePacked=True,
                  action='play', playback='once', fps=24,
                  layers=[dict(name='Spark', source='../Spark.blend', armature='Rig', sha256=sha(files['Spark.blend']))])
    files[REPORT] = encoded({**report, **(report_changes or {})})
    return project_manifest(files)


def project_manifest(files):
    doc = dict(schema='vfxbridge.project/1', files={name: sha(data) for name, data in files.items()},
               preview=PREVIEW, recipe=RECIPE)
    return {PROJECT: encoded(doc), **files}


class InspectBundleTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def archive(self, entries):
        dest = self.root / '本地 package.zip'
        with ZipFile(dest, 'w', ZIP_DEFLATED) as zipped:
            for name, data in entries.items():
                zipped.writestr(name, data)
        return dest

    def folder(self, entries):
        dest = self.root / '工程'
        for name, data in entries.items():
            path = dest / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return dest

    def test_streamed_native_zip_and_local_build(self):
        entries = native(b'a' * (1024 * 1024 + 14))
        archive = self.archive(entries)
        folder = self.folder(entries)
        # A standalone ZIP is portable. Native build directories may also contain work files.
        (folder / 'build.log').write_text('unlisted', encoding='utf-8')
        (folder / 'work').mkdir()
        expected = dict(ok=True, kind='native', files=2, assets=1,
                        bytes=sum(len(v) for k, v in entries.items() if k != NATIVE))
        with (
            patch.object(ZipFile, 'extractall', side_effect=AssertionError),
            patch.object(ZipFile, 'extract', side_effect=AssertionError),
        ):
            self.assertEqual(inspect_bundle(archive), expected)
        self.assertEqual(inspect_bundle(folder), expected)
        self.assertEqual(inspect_bundle(folder / NATIVE), expected)
        (folder / 'payload/unlisted').touch()
        with self.assertRaisesRegex(ValueError, '文件集'):
            inspect_bundle(folder)

    def test_project_is_checked_before_editing(self):
        entries = project()
        archive = self.archive(entries)
        folder = self.folder(entries)
        expected = dict(ok=True, kind='project', files=5, assets=1,
                        bytes=sum(len(v) for k, v in entries.items() if k != PROJECT))
        self.assertEqual(inspect_bundle(archive), expected)
        self.assertEqual(inspect_bundle(folder / PROJECT), expected)
        (folder / 'Spark.blend').write_bytes(b'other')
        with self.assertRaisesRegex(ValueError, r'SHA-256.*Spark'):
            inspect_bundle(folder)
        with self.assertRaisesRegex(ValueError, '分层工程'):
            inspect_bundle(self.archive(project('Missing.blend')))
        with self.assertRaisesRegex(ValueError, '路径无效'):
            inspect_bundle(self.archive(project('../Spark.blend')))

    def test_unpack_publishes_complete_project_and_never_overwrites(self):
        entries = project()
        archive = self.archive(entries)
        target = self.root / '多层 工程' / '副本'
        with patch.object(ZipFile, 'extractall', side_effect=AssertionError):
            info = unpack_project(archive, target)
        self.assertEqual(info['recipe'], RECIPE)
        self.assertEqual(info['preview'], PREVIEW)
        self.assertEqual({p.relative_to(target).as_posix(): p.read_bytes()
                          for p in target.rglob('*') if p.is_file()}, entries)
        (target/'Spark.blend').write_bytes(b'edited')
        empty = self.root / 'empty'
        empty.mkdir()
        for path in (target, empty, archive):
            with self.assertRaises(FileExistsError):
                unpack_project(archive, path)
        self.assertEqual((target/'Spark.blend').read_bytes(), b'edited')

    def test_unpack_does_not_publish_invalid_or_interrupted_projects(self):
        target = self.root / 'edit'
        for entries in [native(), {**project(), 'Spark.blend': b'broken'},
                        {**project(), '../stray': b'bad'}, project(report_changes={'ok': False})]:
            with self.assertRaises(ValueError):
                unpack_project(self.archive(entries), target)
            self.assertFalse(target.exists())
        archive = self.archive(project())
        with patch('vfxbridge.project.shutil.copyfileobj', side_effect=OSError('write failed')):
            with self.assertRaisesRegex(OSError, 'write failed'):
                unpack_project(archive, target)
        with patch('vfxbridge.project.shutil.copyfileobj', return_value=None):
            with self.assertRaises(ValueError):
                unpack_project(archive, target)
        self.assertEqual(list(self.root.iterdir()), [archive])

    def test_invalid_manifests(self):
        for bad in (b'[]', b'not JSON', b'{}', b'{"ok":true,"ok":false}'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                inspect_bundle(self.archive({**native(), NATIVE: bad}))
        with self.assertRaisesRegex(ValueError, '有且仅有'):
            inspect_bundle(self.archive({**native(), **project()}))
        for key, value in [('fileCount', True), ('totalBytes', 0), ('ok', False), ('files', [None]),
                           ('assets', [dict(name='Spark'), dict(name='spark')])]:
            entries = native()
            manifest = json.loads(entries[NATIVE])
            manifest[key] = value
            entries[NATIVE] = encoded(manifest)
            with self.subTest(key=key), self.assertRaises(ValueError):
                inspect_bundle(self.archive(entries))

    def test_wrong_hash_missing_or_extra_file(self):
        for entries, name in [(native(), 'payload/Art/Spark.fmt'), (project(), PREVIEW)]:
            for extra in ({name: b'X' * len(entries[name])}, {'extra.bin': b''}):
                with self.subTest(name=name, extra=extra), self.assertRaises(ValueError):
                    inspect_bundle(self.archive({**entries, **extra}))
            del entries[name]
            with self.assertRaises(ValueError):
                inspect_bundle(self.archive(entries))

    def test_nonportable_or_ambiguous_entries(self):
        link = ZipInfo('link')
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for extra in ('../test', 'payload/Art/CON.txt', 'payload/ART/spark.FMT', 'payload/Art', link):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                inspect_bundle(self.archive({**native(), extra: b'other'}))

    def test_explicit_directories_and_bad_manifest_names(self):
        entries = {'payload/': b'', 'payload/Art/': b'', **native()}
        self.assertEqual(inspect_bundle(self.archive(entries))['files'], 2)
        with self.assertRaisesRegex(ValueError, '无关目录'):
            inspect_bundle(self.archive({'spare/': b'', **entries}))
        with self.assertRaisesRegex(ValueError, '重复'):
            inspect_bundle(self.archive({'B2P-MANIFEST.JSON': b'{}', **entries}))
        for key, value in [('path', '../asset'), ('sha256', None), ('bytes', 0)]:
            doc = json.loads(entries[NATIVE])
            doc['files'][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                inspect_bundle(self.archive({**entries, NATIVE: encoded(doc)}))

    def test_project_requires_declared_entry_points(self):
        entries = project()
        for key, value in [('preview', '../external.blend'), ('recipe', None), ('files', {})]:
            doc = json.loads(entries[PROJECT])
            doc[key] = value
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, '入口无效'):
                inspect_bundle(self.archive({**entries, PROJECT: encoded(doc)}))

    def test_inspection_does_not_close_the_callers_zip(self):
        for entries in (project(), native()):
            path = self.archive(entries)
            with ZipFile(path) as zipped:
                self.assertEqual(inspect_archive(zipped), inspect_bundle(path))
                for name, data in entries.items():
                    self.assertEqual(zipped.read(name), data)

    def test_actual_writers_and_importer_agree(self):
        entries = native()
        folder = self.folder(entries)
        archive = self.root / 'native.zip'
        bundles.write_package(folder, archive, bundles.validate_files(folder))
        self.assertEqual(inspect_bundle(folder), inspect_bundle(archive))
        unpacked = self.root / 'unpacked'
        unpacked.mkdir()
        importer._unpack(archive, unpacked)
        self.assertEqual(importer.inputs(unpacked)[2][0]['name'], 'Spark')
        self.assertEqual(inspect_bundle(unpacked), inspect_bundle(archive))

        files = project()
        del files[PROJECT]
        stage = self.root / 'stage'
        for name, data in files.items():
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        archive = self.root / 'project.zip'
        _write_checked(stage, [stage / name for name in files], archive)
        self.assertEqual(inspect_bundle(stage), inspect_bundle(archive))

    def test_native_entries_must_match_the_manifest(self):
        for field, value in [('metaBase', 'Other'), ('artBase', None), ('kind', 'effect'),
                             ('verification', {'ok': False}), ('fps', 0), ('animations', [{}])]:
            entries = native()
            doc = json.loads(entries[NATIVE])
            doc['assets'][0][field] = value
            entries[NATIVE] = encoded(doc)
            with self.subTest(field=field), self.assertRaises(ValueError):
                inspect_bundle(self.archive(entries))
        for files in ({'Art/Spark.fmt': b'data'}, {'Metadata/Spark.ao': b'fixed_mesh = "Art/Spark.fmt"'}):
            with self.subTest(files=files), self.assertRaisesRegex(ValueError, '缺少原生文件'):
                inspect_bundle(self.archive(native(files=files)))
        with self.assertRaisesRegex(ValueError, '为空'):
            inspect_bundle(self.archive(native(b'')))

    def test_rig_descriptors_must_resolve_even_with_correct_file_hashes(self):
        files = {'Art/Spark.smd': b'mesh', 'Art/Spark.ast': b'skeleton',
                 'Art/Spark.sm': 'SkinnedMeshData "Art/Spark.smd"'.encode('utf-16-le'),
                 'Metadata/Spark.ao': 'skin = "Art/Spark.sm"'.encode('utf-16')}
        for kind in ('auto-rig', 'rigged', 'effect', 'glb-rigged'):
            entries = native(kind=kind, files=files)
            self.assertEqual(inspect_bundle(self.archive(entries))['assets'], 1)
        for change in [{'Art/Spark.sm': b'SkinnedMeshData "Art/Other.smd"'},
                       {'Metadata/Spark.ao': b'skin = "Art/Spark.smd" skeleton = "Art/Absent.ast"'},
                       {'Metadata/Spark.ao': b'skin = "Art/Spark.smd" metadata = "Art/Absent.amd"'},
                       {'Metadata/Spark.ao': b'skin = "Art/Spark.sm" mesh = "Art/Spark.smd"'}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                inspect_bundle(self.archive(native(kind='rigged', files={**files, **change})))
        del files['Art/Spark.ast']
        with self.assertRaisesRegex(ValueError, '缺少骨架'):
            inspect_bundle(self.archive(native(kind='rigged', files=files)))

    def test_incomplete_project_and_stale_preview(self):
        for missing in (REPORT, '使用说明.txt', 'Spark.blend'):
            files = project()
            del files[PROJECT], files[missing]
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                inspect_bundle(self.archive(project_manifest(files)))
        for change in [dict(ok=False), dict(requirePacked=False), dict(previewSha256='0' * 64),
                       dict(recipeSha256='0' * 64), dict(fps=48), dict(layers=[]), dict(action='alternate')]:
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, '预览报告'):
                inspect_bundle(self.archive(project(report_changes=change)))
        files = project()
        del files[PROJECT]
        files['Spark.blend'] = b'different layer'
        with self.assertRaisesRegex(ValueError, '分层工程'):
            inspect_bundle(self.archive(project_manifest(files)))

    def test_json_cli_success_and_failure(self):
        parser = argparse.ArgumentParser()
        add_parser(parser.add_subparsers())
        src = self.archive(project())
        args = parser.parse_args(['inspect', '--input', str(src), '--json'])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            args.handler(args)
        self.assertEqual(json.loads(out.getvalue()), inspect_bundle(src))
        src.write_bytes(b'truncated')
        with contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit) as stop:
            args.handler(args)
        self.assertEqual(stop.exception.code, 1)
        error = json.loads(out.getvalue())
        self.assertFalse(error['ok'])
        self.assertIn('ZIP', error['error'])


if __name__ == '__main__':
    unittest.main()
