import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from zipfile import ZipFile

from vfxbridge import bundles, common, exporter, studio_recipe


class StudioTests(unittest.TestCase):
    def test_marker_edits_keep_precise_times_and_positions(self):
        class Clip(dict):
            name = 'cast'
            pose_markers = [SimpleNamespace(name='fire', frame=4), SimpleNamespace(name='fire', frame=14),
                            SimpleNamespace(name='finish', frame=22)]
        original = [dict(name='fire',ms=171,position=[0,0,0]),dict(name='fire',ms=500,position=[1,2,3])]
        clip = Clip(poe_events=json.dumps(original), poe_playback='loop')
        policy = studio_recipe.event_policy(clip,24)
        self.assertEqual(policy['playback'],'loop')
        self.assertEqual(policy['events'],[original[0],dict(name='fire',ms=583,position=[1,2,3]),
                                         dict(name='finish',ms=917)])
        self.assertEqual(studio_recipe.event_policy(clip,24,False)['events'],original)

    def test_settings_follow_only_the_matching_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            project = folder/'Cloud.blend'
            common.dump(folder/'recipe.json',dict(mod='sample',assets=[dict(name='Cloud',kind='effect',
                        source=project.name,materialMode='preserve',armature='Pulse',actions=['hit','burst'])]))
            settings = studio_recipe.defaults(project, 'Scene', ['Pulse'], 24)
            self.assertEqual(settings['actions'],'hit,burst')
            self.assertEqual(settings['material'],'preserve')
            self.assertEqual(settings['mod'],'sample')
            other = studio_recipe.defaults(folder/'Other.blend','Scene',[],30)
            self.assertEqual((other['name'],other['kind'],other['mod']),('Other','static','localart'))

    def test_ambiguous_destinations_are_rejected(self):
        for ref in ['../X','Art/../File','Art//File','Art/X.','Art/a:b','D:/model.sm','Art/CON.dds','Art\\foo']:
            with self.assertRaises(ValueError):
                bundles.resource_path(ref)
        for a,b in [('ab','aB'),('test1','test-1')]:
            with self.assertRaises(ValueError):
                exporter.safe_recipe(dict(assets=[dict(name=a),dict(name=b)]))

    def test_reusable_bundle_contains_no_local_build_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            p = folder/'payload/Art/x.sm'
            p.parent.mkdir(parents=True)
            p.write_bytes(b'abc')
            row = dict(name='x',kind='effect',fps=24,artBase='Art',metaBase='Metadata',animations=[],
                       source=str(folder/'x.blend'),workDir=str(folder),verification=dict(ok=True),warnings=[str(folder)])
            doc = dict(schema='b2p.bundle/2',ok=True,mod='demo',name=str(folder/'recipe.json'),generator={},
                       assets=[row],createdUtc='test',fileCount=1,totalBytes=3,
                       files=[dict(path='Art/x.sm',bytes=3,sha256=common.digest(p))])
            z = folder/'native.zip'
            bundles.write_package(folder,z,doc)
            with ZipFile(z) as archive:
                self.assertEqual(set(archive.namelist()),{'b2p-manifest.json','payload/Art/x.sm'})
                exported = json.loads(archive.read('b2p-manifest.json'))
                self.assertEqual(exported['name'],'demo')
                self.assertNotIn(folder.name,json.dumps(exported))
            with self.assertRaises(FileExistsError):
                bundles.write_package(folder,z,doc)
            doc['totalBytes']=0
            common.dump(folder/'b2p-manifest.json',doc)
            with self.assertRaises(ValueError):
                bundles.validate_files(folder)
