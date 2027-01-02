"""Local player API, Mod workflow and integrity checks without an installed client."""
import base64
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import creator
import gallery
import localexile as le


ART=Path(__file__).resolve().parents[1]/'public/art'


class PlayerIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.video,cls.cover,cls.blend=[(ART/('ART-VFX-001.'+s)).read_bytes() for s in ('webm','png','blend')]

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        swap=patch.object(gallery,'ROOT',self.root)
        swap.start()
        self.addCleanup(swap.stop)
        self.info=dict(title='折光',author='Test',key='flare',skill='Fireball',frames=48)
        self.player=self.root/'.local/player/MOD-FLARE'

    def server(self):
        self.s=gallery.GalleryServer(0)
        self.addCleanup(self.s.server_close)
        threading.Thread(target=self.s.serve_forever,daemon=True).start()
        self.addCleanup(self.s.shutdown)
        self.origin='http://127.0.0.1:'+str(self.s.server_port)

    def request(self,path,obj=None,origin=None):
        conn=HTTPConnection('127.0.0.1',self.s.server_port,timeout=10)
        try:
            conn.request('GET' if obj is None else 'POST',path,
                         None if obj is None else json.dumps(obj).encode(),
                         headers={'Origin': origin or self.origin,'Content-Type':'application/json'})
            r=conn.getresponse()
            return r.status,json.loads(r.read())
        finally:
            conn.close()

    def test_import_attach_discover_and_keep(self):
        self.server()
        url='/api/v1/player-works'
        payload=dict(info=self.info,video=base64.b64encode(self.video).decode(),cover=base64.b64encode(self.cover).decode())
        self.assertEqual(self.request(url,payload,origin='http://other.invalid')[0],403)
        self.assertFalse(self.player.exists())
        self.assertEqual(self.request(url,payload),(201,dict(id='MOD-FLARE',url='/?work=MOD-FLARE')))
        self.assertEqual(self.request(url,payload)[0],409)
        path=url+'/MOD-FLARE'
        status,doc=self.request(path)
        self.assertEqual(status,200)
        self.assertNotIn('blend',doc['item']['media'])
        self.assertEqual(doc['item']['lookup'],'Fireball')
        self.assertIn('玩家自制',doc['item']['tags'])
        self.assertNotIn(str(self.root),str(doc))
        data={'blend':base64.b64encode(self.blend).decode()}
        self.assertEqual(self.request(path+'/blend',data)[0],201)
        self.assertIn('blend',self.request(path)[1]['item']['media'])
        self.assertEqual(self.request(path+'/blend',data)[0],409)
        self.assertEqual((self.player/'source.blend').read_bytes(),self.blend)
        self.assertEqual((self.player/'preview.webm').read_bytes(),self.video)

    def test_reject_bad_input_before_install(self):
        for change in (dict(author=''),dict(frames=True),dict(fps=121),dict(cover=49),dict(frames=14401),dict(key='../foo')):
            with self.subTest(change=change),self.assertRaises(ValueError):
                creator.install(self.root,self.info|change,self.video,self.cover)
        for data in [(b'no',self.cover),(self.video,b'no'),(self.video,self.cover,b'bad')]:
            with self.assertRaises(ValueError):
                creator.install(self.root,self.info,*data)
        self.assertFalse(self.player.exists())
        with self.assertRaisesRegex(ValueError,'视频'):
            le.native_for(self.root,{'id':'MOD-FLARE'},{})

    def test_preview_ticket_is_one_use_and_bound_to_source(self):
        creator.install(self.root,self.info,self.video,self.cover,self.blend)
        self.server()
        url='/api/v1/local-exile/MOD-FLARE/'
        svc=self.s.mods.engine
        with patch.object(svc,'status',return_value=dict(installed=False,available=True)), \
                patch.object(svc,'execute',side_effect=[{'sourceSha256':'123'}, {'action':'install'}]) as execute:
            _,state=self.request(url+'status')
            token=state['token']
            self.assertEqual(self.request(url+'check',dict(token=token),origin='null')[0],403)
            self.assertEqual(self.request(url+'check',dict(token=token,game='elsewhere'))[0],409)
            execute.assert_not_called()
            code,checked=self.request(url+'check',dict(token=token))
            self.assertEqual(code,200)
            self.assertEqual(self.request(url+'check',dict(token=token))[0],409)
            self.assertEqual(self.request(url+'install',dict(token=checked['token']))[0],200)
            self.assertEqual(execute.call_args.kwargs['expected'],'123')
            self.assertEqual(self.request(url+'install',dict(token=checked['token']))[0],409)
            self.assertEqual(execute.call_count,2)

    def test_compaction_requires_same_sidecars(self):
        files={'a.dds':b'abc','b.dds':b'abc','c.dds':b'abc','a.dds.header':b'1',
               'b.dds.header':b'1','c.dds.header':b'2','x.mat':b''}
        files['x.mat']=json.dumps({'textures':[{'filename':'b.dds'}], 'params':[{'path':'b.dds'},{'path':'c.dds'}]}).encode('utf-16-le')
        for name,value in files.items():
            (self.root/name).write_bytes(value)
        doc={'files':[dict(path=k,sha256=le.sha(self.root/k)) for k in files]}
        self.assertEqual(le.compact(self.root,doc),1)
        data=json.loads((self.root/'x.mat').read_text('utf-16-le'))
        self.assertEqual(data['textures'][0]['filename'],'a.dds')
        self.assertEqual(data['params'],[{'path':'a.dds'},{'path':'c.dds'}])
        self.assertTrue((self.root/'c.dds.header').is_file())
        self.assertFalse((self.root/'b.dds').exists())

    def test_do_not_remove_manual_changes(self):
        uid='MOD-FLARE'
        mod,_=le.identity(uid)
        f=self.root/'Mods/Binaries'/mod/'Server/Preview.cs'
        f.parent.mkdir(parents=True)
        f.write_bytes(b'local edits')
        row=dict(relativePath='Server/Preview.cs',area='server',sizeBytes=11,sha256='0'*64)
        le.write(self.root/'Client/Mods/.nativemods-ledger.json',{'mods':[dict(id=mod,files=[row])]})
        with self.assertRaisesRegex(ValueError,'已变化'):
            le.check_install(self.root,mod)
        self.assertEqual(f.read_bytes(),b'local edits')
