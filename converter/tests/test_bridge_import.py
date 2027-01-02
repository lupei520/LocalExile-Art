import argparse
from importlib.util import find_spec
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from vfxbridge import importer
from vfxbridge.common import PIPELINE, digest, dump, load, run


class NativeImportTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base/'payload'
        self.mesh = self.root/'Art/Models/Spark.smd'
        self.sm = self.mesh.with_suffix('.sm')
        self.ao = self.root/'Metadata/Effects/Spark.ao'
        self.mesh.parent.mkdir(parents=True)
        self.ao.parent.mkdir(parents=True)
        self.mesh.write_bytes(b'fixture')
        self.mesh.with_suffix('.ast').write_bytes(b'ast')
        self.sm.write_text('version 6\nSkinnedMeshData "Art/Models/Spark.smd"', 'utf-16-le')
        self.ao.write_text('skin = "Art/Models/Spark.sm"\nskeleton = "Art/Models/Spark.ast"', 'utf-16')

    def manifest(self):
        paths = [p for p in self.root.rglob('*') if p.is_file()]
        rows = [dict(path=p.relative_to(self.root).as_posix(), sha256=digest(p), bytes=p.stat().st_size) for p in paths]
        spec = dict(name='Spark', kind='effect', artBase='Art/Models', metaBase='Metadata/Effects',
                    source='missing.blend', workDir='missing')
        manifest = self.base/'b2p-manifest.json'
        dump(manifest, dict(schema='b2p.bundle/2', ok=True, mod='test', assets=[spec], fileCount=len(rows),
                            totalBytes=sum(r['bytes'] for r in rows), files=rows))
        return manifest

    def test_cli_requires_a_fresh_output(self):
        parser = argparse.ArgumentParser()
        importer.add_parser(parser.add_subparsers())
        args = parser.parse_args(['import', '--input', str(self.ao), '--out', str(self.base)])
        with self.assertRaises(FileExistsError):
            args.handler(args)
        self.assertFalse((self.base/'report.json').exists())
        args.out = self.root/'unexpected'
        with self.assertRaises(ValueError):
            args.handler(args)
        self.assertFalse(args.out.exists())

    def test_explicit_terrain_plane_requires_finite_native_height(self):
        parser=argparse.ArgumentParser()
        importer.add_parser(parser.add_subparsers())
        args=parser.parse_args(['import','--input',str(self.ao),'--out',str(self.base/'flat'),
                                '--terrain-plane','-2.5'])
        self.assertEqual(args.terrain_plane,-2.5)
        for bad in (float('nan'),float('inf'),float('-inf'),True,'0'):
            with self.subTest(bad=bad),self.assertRaisesRegex(ValueError,'must be finite'):
                importer._convert(self.root,'flat',[],args.out,terrain_plane=bad)
            self.assertFalse(args.out.exists())

    def test_standalone_paths_and_root(self):
        for src in (self.ao, self.sm, self.mesh):
            with self.subTest(src=src):
                root, _, (item,) = importer.inputs(src)
                self.assertEqual(root, self.root)
                self.assertEqual(item['mesh'], self.mesh)
                self.assertEqual(item['sm'], self.sm)
                self.assertEqual(item['ast'], self.mesh.with_suffix('.ast'))
                self.assertEqual(item['kind'], 'effect')
        with self.assertRaises(ValueError):
            importer.inputs(self.ao, self.mesh.parent)
        self.ao.unlink()
        self.assertEqual(importer.inputs(self.mesh)[2][0]['kind'], 'rigged')

    def test_bare_mesh_without_rig_is_static(self):
        self.mesh.with_suffix('.ast').unlink()
        self.sm.unlink()
        item = importer.inputs(self.mesh)[2][0]
        self.assertEqual(item['kind'], 'static')
        self.assertIsNone(item['sm'])

    def test_ao_default_and_runtime_references_are_retained_without_reading_audio(self):
        text = ('skin = "Art/Models/Spark.sm"\nskeleton = "Art/Models/Spark.ast"\n'
                'default_animation = "hit"\n"Metadata/Particles/spark.pet"\n'
                '"Metadata/Particles/trail.trl"\n"Metadata/Effects/pass.mat"\n"Audio/private.ogg"')
        self.ao.write_text(text, 'utf-8')
        runtime = importer.inputs(self.ao)[2][0]['runtime']
        self.assertEqual(runtime['defaultAnimation'], 'hit')
        self.assertEqual(runtime['particles'], ['Metadata/Particles/spark.pet', 'Metadata/Particles/trail.trl'])
        self.assertEqual(runtime['renderPassMaterials'], ['Metadata/Effects/pass.mat'])
        self.assertEqual(runtime['sourceAO'], importer._text(self.ao))

    def test_loose_ao_missing_animations_and_bundle_strictness(self):
        self.mesh.with_suffix('.amd').write_text('version 5\n0\n', 'utf-8')
        self.ao.write_text('skin = "Art/Models/Spark.sm"\nskeleton = "Art/Models/Other.ast"\n'
                           'metadata = "Art/Models/Other.amd"', 'utf-16')
        item = importer.inputs(self.ao)[2][0]
        self.assertEqual(item['kind'], 'static')
        self.assertIsNone(item['ast'])
        self.assertIsNone(item['amd'])
        self.assertEqual(item['missing'], ['Art/Models/Other.ast', 'Art/Models/Other.amd'])
        # Even a manifest with recomputed hashes must not hide broken references.
        with self.assertRaises(FileNotFoundError):
            importer.inputs(self.manifest())

    def test_structurally_empty_effect_skin_preserves_source_rig_and_input_hashes(self):
        self.ao.write_text(importer._text(self.ao) +
                           '\ndefault_animation = "hit"\n"Metadata/Particles/spark.pet"', 'utf-8')
        header = self.mesh.with_name(self.mesh.name + '.header')
        header.write_bytes(b'empty mesh header')
        row = importer.inputs(self.ao)[2][0]
        animation = dict(bones=[dict(name='root')],
                         clips=[dict(name='hit', fps=60, frames=12, playback='o')])
        out = self.base/'preview'

        def inspect_only(command, log):
            self.assertIn('inspect-mesh', command)
            log.write_text('SMD v1: 0 verts, 0 tris, 0 shape(s)\n  Bounds: fixture\n', 'utf-8')

        with patch.object(importer, 'run', side_effect=inspect_only), \
                patch('vfxbridge.effect_animation.read', return_value=animation) as read_animation, \
                patch('vfxbridge.particle_sources.collect', return_value=dict(inputs={}, emitters=[])):
            result = importer._export(self.root, row, out, object(), ooz='worker', particles=True)
        self.assertTrue(result['pureParticles'])
        self.assertIsNone(result['glb'])
        self.assertEqual(result['native']['triangles'], 0)
        self.assertEqual(result['native']['skins'], [1])
        self.assertEqual(set(result['actions']), {'hit'})
        evidence = result['runtime']['emptySkinMesh']
        self.assertEqual((evidence['vertices'], evidence['triangles'], evidence['shapes']), (0, 0, 0))
        self.assertTrue((out/evidence['report']).is_file())
        for source in (self.mesh, self.sm, header):
            self.assertEqual(result['inputs'][source.relative_to(self.root).as_posix()], digest(source))
        read_animation.assert_called_once_with(row['ast'], 'worker')

    def test_empty_skin_route_never_masks_partial_meshes_or_export_failures(self):
        self.ao.write_text(importer._text(self.ao) +
                           '\ndefault_animation = "hit"\n"Metadata/Particles/spark.pet"', 'utf-8')
        empty = 'SMD v1: 0 verts, 0 tris, 0 shape(s)'
        cases = [('partial', 'SMD v1: 4 verts, 0 tris, 1 shape(s)', {}),
                 ('shape', 'SMD v1: 0 verts, 0 tris, 1 shape(s)', {}),
                 ('unknown', 'Unrecognized mesh summary', {}),
                 ('no_particles', empty, dict(particles=False)),
                 ('strict', empty, dict(strict=True)),
                 ('direct_mesh', empty, dict(src=self.mesh)),
                 ('no_rig', empty, dict(ast=None)),
                 ('no_pet', empty, dict(runtime=dict(particles=['trail.trl'])))]
        for name, summary, changes in cases:
            with self.subTest(name=name):
                row = importer.inputs(self.ao)[2][0]
                particles = changes.pop('particles', True)
                row.update(changes)

                def fail_export(command, log):
                    if command[1] == 'export-glb':
                        raise RuntimeError('original export failure')
                    log.write_text(summary + '\n', 'utf-8')

                with patch.object(importer, 'run', side_effect=fail_export), \
                        patch.object(importer, '_export_particle_only') as pure, \
                        self.assertRaisesRegex(RuntimeError, 'original export failure'):
                    importer._export(self.root, row, self.base/name, object(), particles=particles)
                pure.assert_not_called()

    @unittest.skipUnless(find_spec('PIL'), 'texture decoding needs Pillow')
    def test_loose_missing_maps_and_bundle_strictness(self):
        from PIL import Image
        doc = dict(materials=[dict(name='Stone', extras={'poe_material': 'Art/Models/Stone.mat'},
                                  pbrMetallicRoughness={'baseColorFactor': [.5, 0., 1., 1.]})])
        folder = self.base/'out/work/Spark'
        folder.mkdir(parents=True)
        keys = ['AlbedoTransparency_TEX', 'Emissive_TEX', 'NormalGlossAO_TEX']
        params = {k: {'path': f'Art/Textures/{k}.dds'} for k in keys}
        warnings = []
        (self.mesh.parent/'Stone.mat').write_text('{}', 'utf-8')
        with patch.object(importer, '_material', return_value=params):
            def read(strict):
                return importer._textures(self.root, doc, folder, None, warnings, strict=strict, out=self.base/'out')
            with self.assertRaises(FileNotFoundError):
                read(True)
            mat, = read(False)
            self.assertEqual(mat['missingTextures'], keys)
            self.assertTrue(mat['baseColorFallback'])
            self.assertEqual(len(warnings), 3)
            with Image.open(folder/mat['AlbedoTransparency_TEX_png']) as image:
                self.assertEqual(image.getpixel((0, 0)), (188, 0, 255))
            params[keys[0]] = {'path': '../outside.dds'}
            with self.assertRaises(ValueError):
                read(False)

    @unittest.skipUnless(find_spec('PIL'), 'texture decoding needs Pillow')
    def test_missing_native_effect_material_is_explicit_and_never_gets_a_color_fallback(self):
        doc=dict(materials=[dict(name='Missing surface',extras={'poe_material':'Art/Models/Missing.mat'},
                                pbrMetallicRoughness={'baseColorFactor':[1.,1.,1.,1.]})])
        folder=self.base/'effect-preview';folder.mkdir()
        warnings=[]
        mat,=importer._textures(self.root,doc,folder,None,warnings,strict=False,out=folder,effect_preview=True)
        self.assertIn('Missing native effect material source',mat['effectGraphError'])
        self.assertNotIn('baseColorFallback',mat)
        self.assertEqual(list(folder.iterdir()),[])
        self.assertEqual(len(warnings),1)
        with self.assertRaises(FileNotFoundError):
            importer._textures(self.root,doc,folder,None,[],strict=True,out=folder,effect_preview=True)

    @unittest.skipUnless(find_spec('PIL'), 'texture decoding needs Pillow')
    def test_missing_generic_material_keeps_roundtrip_compatibility(self):
        doc=dict(materials=[dict(name='Original colour',extras={'poe_material':'Art/Models/Missing.mat'},
                                pbrMetallicRoughness={'baseColorFactor':[.1,.2,.3,1.]})])
        folder=self.base/'generic-preview';folder.mkdir()
        mat,=importer._textures(self.root,doc,folder,None,[],strict=False,out=folder)
        self.assertNotIn('effectGraphError',mat)
        self.assertTrue(mat['baseColorFallback'])
        self.assertTrue((folder/mat['AlbedoTransparency_TEX_png']).is_file())

    @unittest.skipUnless(find_spec('PIL'), 'texture decoding needs Pillow')
    def test_missing_effect_pbr_maps_are_explicit_without_fallback_textures(self):
        from vfxbridge import reader
        keys=['AlbedoTransparency_TEX','Emissive_TEX','NormalGlossAO_TEX']
        doc=dict(materials=[dict(name='Missing maps',extras={'poe_material':'Art/Models/Existing.mat'},
                                pbrMetallicRoughness={'baseColorFactor':[1.,1.,1.,1.]})])
        for selected in ([key] for key in keys):
            with self.subTest(keys=selected):
                source=dict(graphinstances=[dict(parent='PBR.fxgraph',custom_parameters=[
                    dict(name=key,parameters=[dict(path=f'Art/Textures/{key}.dds')]) for key in selected])])
                (self.mesh.parent/'Existing.mat').write_text(json.dumps(source),'utf-8')
                folder=self.base/selected[0];folder.mkdir();warnings=[]
                mat,=importer._textures(self.root,doc,folder,reader,warnings,strict=False,
                                       out=folder,effect_preview=True)
                self.assertEqual(mat['missingTextures'],selected)
                self.assertIn('Missing native effect texture sources',mat['effectGraphError'])
                self.assertIn(f'Art/Textures/{selected[0]}.dds',mat['effectGraphError'])
                self.assertIn('sourceMaterial',mat)
                self.assertNotIn('baseColorFallback',mat)
                self.assertNotIn('AlbedoTransparency_TEX_png',mat)
                self.assertEqual(list(folder.iterdir()),[])
                self.assertEqual(len(warnings),1)
                with self.assertRaises(FileNotFoundError):
                    importer._textures(self.root,doc,folder,reader,[],strict=True,
                                       out=folder,effect_preview=True)

    @unittest.skipUnless(find_spec('PIL'), 'texture decoding needs Pillow')
    def test_composite_texture_archive_is_a_verbatim_copy(self):
        from PIL import Image
        src = self.mesh.parent/'Spark_flat-normal.dds'
        img = Image.new('RGBA', (8, 8), (128, 128, 255, 125))
        img.putpixel((2, 3), (210, 60, 180, 93))
        img.save(src)
        header = src.with_suffix('.dds.header')
        header.write_bytes(b'fixture')
        doc = dict(materials=[dict(name='Spark', extras={'poe_material': 'Art/Models/Spark.mat'})])
        (self.mesh.parent/'Spark.mat').write_text('{}', 'utf-8')
        params = {'NormalGlossAO_TEX': {'path': src.relative_to(self.root).as_posix()}}
        for with_header in (True, False):
            if not with_header:
                header.unlink()
            out = self.base/f'out-{with_header}'
            folder = out/'work/Spark'
            folder.mkdir(parents=True)
            warnings = []
            with patch.object(importer, '_material', return_value=params):
                mat, = importer._textures(self.root, doc, folder, None, warnings, strict=False, out=out)
            archive = mat['normalGlossArchive']
            self.assertEqual(set(archive), {'dds', 'header'} if with_header else {'dds'})
            for row in archive.values():
                self.assertEqual(digest(self.root/row['source']), row['sha256'])
                self.assertEqual(digest(out/row['path']), row['sha256'])
            with Image.open(folder/mat['NormalGlossAO_TEX_png']) as mapped:
                self.assertEqual(mapped.getpixel((2, 3)), (210, 60, 180, 93))
            self.assertEqual(any('缺少配套' in s for s in warnings), not with_header)

    def test_all_referenced_dds_headers_are_tracked_independently_of_decoding(self):
        flat = self.mesh.parent/'Spark_flat-normal.dds'
        albedo = self.mesh.parent/'Albedo.DDS'
        for source in (flat, albedo):
            source.write_bytes(b'texture')
        header = flat.with_name(flat.name + '.header')
        header.write_bytes(b'header')
        sources = [self.mesh, flat, flat, albedo]
        files, missing = importer._input_hashes(self.root, sources)
        self.assertEqual(files, {p.relative_to(self.root).as_posix(): digest(p) for p in [*sources, header]})
        self.assertEqual(missing, ['Art/Models/Albedo.DDS.header'])
        (self.root/missing[0]).write_bytes(b'albedo header')
        hashes, missing = importer._input_hashes(self.root, sources)
        self.assertFalse(missing)
        self.assertEqual(hashes['Art/Models/Albedo.DDS.header'], digest(self.mesh.parent/'Albedo.DDS.header'))

    def test_fixed_mesh(self):
        fmt = self.mesh.with_suffix('.fmt')
        fmt.write_bytes(b'fmt')
        self.ao.write_text('fixed_mesh = "Art/Models/Spark.fmt"', 'utf-8')
        for src in (self.ao, fmt):
            item = importer.inputs(src, self.root)[2][0]
            self.assertEqual(item['mesh'], fmt)
            self.assertEqual(item['kind'], 'static')
            self.assertIsNone(item['ast'])

    def test_bundle_needs_only_manifest_and_payload(self):
        manifest = self.manifest()
        self.assertEqual(importer.inputs(manifest), importer.inputs(self.base))
        self.assertEqual(importer.inputs(self.sm)[2][0]['kind'], 'effect')
        self.mesh.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            importer.inputs(manifest)

    def test_rejects_unlisted_payload_and_duplicate_assets(self):
        manifest = self.manifest()
        doc = load(manifest)
        doc['assets'].append(doc['assets'][0])
        dump(manifest, doc)
        with self.assertRaisesRegex(ValueError, '重名'):
            importer.inputs(manifest)
        doc['assets'].pop()
        dump(manifest, doc)
        (self.root/'extra.bin').touch()
        with self.assertRaises(ValueError):
            importer.inputs(manifest)

    def test_no_wrong_extensions_or_ambiguous_references(self):
        for name in ('source.glb', 'file.zip', 'data.db'):
            path = self.base/name
            path.touch()
            with self.assertRaises(ValueError):
                importer.inputs(path)
        self.ao.write_text('"Art/Models/Spark.sm"\n"Art/Models/Spark.smd"', 'utf-8')
        with self.assertRaisesRegex(ValueError, '一个独立网格'):
            importer.inputs(self.ao)

    def test_references_cannot_escape_root(self):
        for ref in ('../test.sm', '/dir/file.sm', 'C:\\dir\\bad.sm', 'Art/../../test.sm', '\\\\host\\file.sm'):
            with self.subTest(ref=ref):
                self.ao.write_text(f'skin = "{ref}"', 'utf-8')
                with self.assertRaises(ValueError):
                    importer.inputs(self.ao)
        self.sm.write_text('SkinnedMeshData "../other.smd"', 'utf-8')
        with self.assertRaises(ValueError):
            importer.inputs(self.mesh)

    def test_amd_events_and_loop_metadata(self):
        path = self.mesh.with_suffix('.amd')
        data = ('version 5\n2\n"hit"\nonce\n500\n2\n"contact"\n250\n0 0 0\n"spark"\n399\n1 2 3\n0\n0\n\n'
                '"idle"\nloop\n1500\n0\n0\n0\n\nBoneGroups 0')
        path.write_text(data, 'utf-16-le')
        clips = importer._clips(path)
        self.assertEqual(clips['idle']['playback'], 'loop')
        self.assertEqual(clips['hit']['events'], [dict(name='contact', ms=250),
                                                  dict(name='spark', ms=399, position=[1., 2., 3.])])
        for broken in (data[:38], data.replace('399', '900'), data.replace('1 2 3', '1 2 nan'),
                       'version 5\n-1', 'version 5\n1\n"walk"\nloop\n400\n-1\n0\n0'):
            path.write_text(broken, 'utf-16')
            with self.assertRaises(ValueError):
                importer._clips(path)

    def test_invalid_input_never_starts_blender(self):
        self.sm.write_text('SkinnedMeshData "Art/Models/Missing.smd"', 'utf-8')
        with patch.object(importer, 'run') as run, patch.object(importer, 'blender') as blender:
            with self.assertRaises(FileNotFoundError):
                importer.import_native(argparse.Namespace(input=self.ao, root=None, out=self.base/'out'))
            run.assert_not_called()
            blender.assert_not_called()

    def test_selected_decoder_reaches_inspection_and_export_and_failure_is_reported(self):
        worker = self.base/'本机 解码器.mjs'
        worker.write_text('// fixture', 'utf-8')
        parser = argparse.ArgumentParser()
        importer.add_parser(parser.add_subparsers())
        out = self.base/'decoded'
        args = parser.parse_args(['import', '--input', str(self.ao), '--out', str(out), '--ooz', str(worker)])
        commands = []
        def invoke(command, log):
            commands.append(command)
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text("Anim 'hit': fps=60 playback='o' tracks=1" if log.name == 'skeleton.log' else '', 'utf-8')
            if command[1] == 'export-glb':
                raise RuntimeError('fixture decoder failure')
        with patch.object(importer, 'run', side_effect=invoke), patch.object(importer, 'blender') as blender:
            with self.assertRaisesRegex(RuntimeError, 'fixture decoder failure'):
                args.handler(args)
            blender.assert_not_called()
        self.assertEqual([c[1] for c in commands], ['inspect-mesh', 'inspect-mesh', 'export-glb'])
        for command in commands:
            self.assertEqual(command[command.index('--ooz')+1], worker)
        report = load(out/'report.json')
        self.assertFalse(report['ok'])
        self.assertEqual(report['assets'], [])
        self.assertEqual(report['oodleWorker']['sha256'], digest(worker))
        self.assertEqual(report['error'], 'fixture decoder failure')

    def test_missing_selected_decoder_fails_before_creating_output(self):
        out = self.base/'missing-decoder'
        args = argparse.Namespace(input=self.ao, root=None, out=out, ooz=self.base/'absent.mjs')
        with patch.object(importer, 'run') as native, self.assertRaises(FileNotFoundError):
            importer.import_native(args)
        native.assert_not_called()
        self.assertFalse(out.exists())

    def test_cli_worker_overrides_an_invalid_optional_configured_worker(self):
        from vfxbridge import cli, diagnostics
        worker = self.base/'selected.mjs'
        worker.write_text('// fixture', 'utf-8')
        tools = {key: {'ok': key != 'EXILE_OOZ'} for key in diagnostics.REQUIREMENTS['import']}
        with patch.object(diagnostics, 'dependencies', return_value=tools), patch.object(
                importer, 'import_native', return_value=0) as convert:
            self.assertEqual(cli.main(['import', '--input', str(self.ao), '--out', str(self.base/'out'),
                                       '--ooz', str(worker)]), 0)
        self.assertEqual(convert.call_args.args[0].ooz, worker)

    def test_amd_v3_events_and_legacy_loop_semantics(self):
        path = self.mesh.with_suffix('.amd')
        data = 'version 3\n2\n"hit"\nonce\n1000\n1\n"contact"\n250\n1 2 3\n0\n"idle"\nloopnoint\n2000\n0\n0\n'
        path.write_text(data, 'utf-16-le')
        clips = importer._clips(path)
        self.assertEqual(clips['hit']['events'], [dict(name='contact', ms=250, position=[1., 2., 3.])])
        self.assertEqual(clips['idle']['playback'], 'loop')
        self.assertEqual(clips['idle']['source_playback'], 'loopnoint')
        for broken in (data.replace('version 3', 'version 4'), data.replace('250', '3000'),
                       data.replace('1 2 3', 'nan 2 3'), data.replace('loopnoint', 'unknown')):
            path.write_text(broken, 'utf-8')
            with self.assertRaises(ValueError):
                importer._clips(path)

    def archive(self, extra=None):
        manifest = self.manifest()
        archive = self.base/'native.zip'
        with ZipFile(archive, 'w') as z:
            for f in [manifest, *self.root.rglob('*')]:
                if f.is_file():
                    z.write(f, f.relative_to(self.base).as_posix())
            if extra:
                z.writestr(extra, b'junk')
        return archive

    def test_archive_roundtrip_requires_valid_hashes(self):
        archive = self.archive()
        with TemporaryDirectory() as temp:
            root = Path(temp)
            importer._unpack(archive, root)
            self.assertEqual(importer.inputs(root)[2][0]['name'], 'Spark')
            (root/'payload/Art/Models/Spark.smd').write_bytes(b'changed')
            with self.assertRaises(ValueError):
                importer.inputs(root)

    def test_archive_rejects_duplicates_paths_links_and_unlisted_files(self):
        link = ZipInfo('payload/link')
        link.external_attr = 0o120777 << 16
        for extra in ('payload/../escape', 'payload/ART/models/SPARK.smd', 'other.txt', 'payload/junk',
                      'payload/aux.txt', 'payload/bad:stream', '/payload/abs', link):
            with self.subTest(extra=extra), TemporaryDirectory() as temp:
                with self.assertRaises(ValueError):
                    importer._unpack(self.archive(extra), Path(temp))


@unittest.skipUnless(os.environ.get('EXILE_IMPORT_FIXTURE'), 'requires local authored B2P fixture and Blender')
class NativeRoundtripTests(unittest.TestCase):
    def check_multiple_clips(self, parser, source, folder):
        first, edit, back = folder/'auto', folder/'three-edit', folder/'three-back'
        for op, src, out, extra in [('export', source, first, ['--kind', 'auto-rig', '--name', 'MultiProbe']),
                                   ('import', first/'native.zip', edit, []),
                                   ('export', edit/'recipe.json', back, [])]:
            args = parser.parse_args([op, '--input', str(src), '--out', str(out), *extra])
            args.handler(args)
        original = load(first/'b2p-manifest.json')['assets'][0]['animations']
        rebuilt = load(back/'b2p-manifest.json')['assets'][0]['animations']
        self.assertEqual({a['name'] for a in original}, {'attack', 'idle', 'death'})
        self.assertEqual(original, rebuilt)
        scene = load(edit/'report.json')['assets'][0]['scene']
        self.assertEqual(scene['actions']['attack']['eventFrames'], [15])
        self.assertEqual(scene['actions']['idle']['playback'], 'loop')

    def test_tinted_effect_and_packed_data_map(self):
        from PIL import Image
        from vfxbridge import exporter
        fixture = Path(os.environ['EXILE_IMPORT_FIXTURE']).resolve()
        with TemporaryDirectory() as temp:
            base = Path(temp).resolve()
            if fixture.suffix.casefold() == '.zip':
                source = base/'unpack'
                source.mkdir()
                importer._unpack(fixture, source)
            else:
                source = fixture
            payload, _, rows = importer.inputs(source)
            if 'B2PProbeEffect' not in {r['name'] for r in rows}:
                self.skipTest('requires the synthetic B2P selftest effect')
            root = shutil.copytree(payload, base/'payload')
            mat = next(root.rglob('B2PProbeEffect*.mat'))
            data = json.loads(importer._text(mat))
            params = {p['name']: p['parameters'][0] for p in data['graphinstances'][0]['custom_parameters']}
            params['EmissiveFactor']['value'] = [4.0, 1.5, 0.7]
            mat.write_text(json.dumps(data, separators=(',', ':')), 'utf-16-le')
            png = base/'normal.png'
            image = Image.new('RGBA', (32, 32), (122, 136, 255, 90))
            image.putpixel((2, 3), (127, 255, 55, 120))
            image.save(png)
            normal = importer._file(root, params['NormalGlossAO_TEX']['path'])
            normal.unlink()
            normal.with_suffix('.dds.header').unlink(missing_ok=True)
            run([PIPELINE, 'convert-dds', '--in', png, '--out', normal, '--format', 'rgba8'], base/'convert.log')
            parser = argparse.ArgumentParser()
            sub = parser.add_subparsers()
            importer.add_parser(sub)
            exporter.add_parser(sub)
            edit, result = base/'edit', base/'back'
            for op, src, out in [('import', next(root.rglob('B2PProbeEffect.ao')), edit),
                                 ('export', edit/'recipe.json', result)]:
                args = parser.parse_args([op, '--input', str(src), '--out', str(out)])
                args.handler(args)
            asset = load(edit/'report.json')['assets'][0]
            scene_mat, = asset['scene']['materials']
            self.assertTrue(scene_mat['emissionTinted'])
            self.assertEqual(scene_mat['dataTextures'], [normal.relative_to(root).as_posix()])
            archive = asset['materials'][0]['normalGlossArchive']
            self.assertEqual(set(archive), {'dds', 'header'})
            for row in archive.values():
                self.assertEqual(digest(edit/row['path']), asset['inputs'][row['source']])
            rebuilt = json.loads(importer._text(next((result/'payload').rglob('B2PProbeEffect*.mat'))))
            factor, = [p['parameters'][0]['value'] for p in rebuilt['graphinstances'][0]['custom_parameters']
                       if p['name'] == 'EmissiveFactor']
            for actual, expected in zip(factor, [4., 1.5, .7], strict=True):
                self.assertAlmostEqual(actual, expected, places=4)

    def test_blender_editable_recipe_roundtrip(self):
        from vfxbridge import exporter
        fixture = Path(os.environ['EXILE_IMPORT_FIXTURE']).resolve()
        parser = argparse.ArgumentParser()
        sub = parser.add_subparsers()
        importer.add_parser(sub)
        exporter.add_parser(sub)
        with TemporaryDirectory() as temp:
            work = Path(temp)/'edit'
            result = Path(temp)/'bundle'
            for op, src, out in [('import', fixture, work), ('export', work/'recipe.json', result)]:
                args = parser.parse_args([op, '--input', str(src), '--out', str(out)])
                args.handler(args)
            report = load(work/'report.json')
            rebuilt = load(result/'b2p-manifest.json')
            self.assertTrue(report['ok'] and rebuilt['ok'])
            self.assertEqual([a['name'] for a in report['assets']], [a['name'] for a in rebuilt['assets']])
            for asset, actual in zip(report['assets'], rebuilt['assets']):
                self.assertEqual(asset['missingDdsHeaders'], [])
                for ref in asset['inputs']:
                    if ref.lower().endswith('.dds'):
                        self.assertIn(ref + '.header', asset['inputs'])
                if asset['name'] == 'B2PProbeProp':
                    self.check_multiple_clips(parser, work/asset['blend'], Path(temp))
                self.assertEqual(asset['blendSha256'], digest(work/asset['blend']))
                self.assertEqual(asset['blendSha256'], actual['sourceSha256'])
                self.assertEqual(asset['scene']['triangles'], actual['verification']['roundtrip_counts']['tris'])
                self.assertEqual(asset['actions'].keys(), {a['name'] for a in actual['animations']})
                for clip in actual['animations']:
                    policy = asset['actions'][clip['name']]
                    self.assertEqual(policy['events'], clip['events'])
                    self.assertEqual(policy['playback'], clip['playback'])
                    retained = asset['scene']['actions'][clip['name']]
                    self.assertEqual(retained['playback'], policy['playback'])
                    self.assertEqual(retained['eventFrames'], [round(e['ms'] * asset['fps'] / 1000)
                                                               for e in clip['events']])
                    self.assertAlmostEqual(retained['frames'][1] / asset['fps'] * 1000, clip['duration_ms'], delta=2)


if __name__ == '__main__':
    unittest.main()
