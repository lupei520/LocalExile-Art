"""Offline regression tests. Never read the local client or start Blender."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import browse
from converter.vfxbridge import common, library, native, references, exporter


class Bridge(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_relocated_batch_keeps_subdirectory(self):
        a = references.old_skin('Z:/previous/path/art2/Art/portal/Entrance.SM')
        b = references.old_skin('art2/art/other/entrance.sm')
        self.assertEqual(a, 'art/portal/entrance.sm')
        self.assertNotEqual(a, b)
        self.assertFalse(references.old_skin('C:/cache/entrance.sm'))

    def test_untrusted_output_paths(self):
        with self.assertRaises(ValueError):
            common.inside(self.root, '../escape')
        for row in ({'artBase':'Art/../bad'}, {'metaBase':'C:/bad'}, {'saveBlend':'../bad'}):
            with self.assertRaises(ValueError):
                exporter.safe_recipe({'assets':[row]})

    def test_published_reference_and_private_override(self):
        rel = 'metadata/effects/x.ao'
        folder = self.root/'references'
        name = 'aabbccddeeff/'+rel+'.png'
        image = folder/name
        image.parent.mkdir(parents=True)
        image.write_bytes(b'local')
        index = folder/'index.json'
        common.dump(index, dict(items={rel:{'image':name}},links={}))
        self.assertEqual(library.reference_image(rel,self.root)[0],image)
        common.dump(index, dict(items={rel:{'image':'../secret.png'}}, links={}))
        library._index.cache_clear()
        self.assertIsNone(library.reference_image(rel,self.root))
        custom = self.root/'personal'
        private = custom/(rel+'.jpg')
        private.parent.mkdir(parents=True)
        private.write_bytes(b'mine')
        with patch.object(browse, 'PREVIEWS', custom), patch.object(library,'reference_image',return_value=(image,'image/png')):
            self.assertEqual(browse.preview_file(custom,rel)[0], private)
            self.assertIsNone(browse.preview_file(self.root/'different',rel))
            private.unlink()
            self.assertEqual(browse.preview_file(custom,rel)[0], image)

    def test_exact_bundle_and_hash(self):
        file = self.root/'payload/Art/a.sm'
        file.parent.mkdir(parents=True)
        file.write_bytes(b'ab')
        doc = dict(schema='b2p.bundle/2',ok=True,assets=[{'name':'A'}],fileCount=1,
                   files=[dict(path='Art/a.sm',bytes=2,sha256=common.digest(file))])
        common.dump(self.root/'b2p-manifest.json',doc)
        self.assertEqual(native.validate_files(self.root),doc)
        extra = file.with_suffix('.tmp')
        extra.touch()
        with self.assertRaises(ValueError):
            native.validate_files(self.root)
        extra.unlink()
        file.write_bytes(b'cd')
        with self.assertRaises(ValueError):
            native.validate_files(self.root)

    def test_incomplete_stale_or_modified_media_is_not_offered(self):
        uid = 'ART-VFX-099'
        build = 'aabbccddeeff'
        root = self.root/'builds'/uid
        folder = root/build
        folder.mkdir(parents=True)
        source = self.root/'a.blend'
        source.write_bytes(b'original')
        doc = dict(id=uid,build=build,source=common.digest(source),files={},frames=30,fps=24,
                   layers=1,triangles=25,bones=3,procedural=0,fileCount=25)
        for name,_ in library.MEDIA.values():
            path = folder/name
            path.write_bytes(name.encode())
            doc['files'][name] = common.digest(path)
        def attach():
            item = dict(id=uid, frames=30,fps=24,media={})
            library.attach(item,{'blend':source},self.root)
            return item['media']
        common.dump(root/'current.json', {'build':build})
        self.assertFalse(attach())
        common.dump(folder/'ready.json', doc)
        self.assertEqual(set(attach()),set(library.MEDIA))
        source.write_bytes(b'revised')
        self.assertFalse(attach())
        source.write_bytes(b'original')
        (folder/'native.webm').write_bytes(b'broken')
        self.assertFalse(attach())

    def test_gallery_reuses_only_matching_instance(self):
        import gallery
        import threading
        with gallery.GalleryServer(0) as original:
            t=threading.Thread(target=original.serve_forever,daemon=True)
            t.start()
            try:
                server,port=gallery.open_server(original.server_port, True)
                if server:
                    server.server_close()
                self.assertIsNone(server)
                self.assertEqual(port, original.server_port)
            finally:
                original.shutdown()
                t.join()


if __name__ == '__main__':
    unittest.main()
