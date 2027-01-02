"""Exercise player import and optional real Waypoint install in a disposable checkout."""
import argparse
from contextlib import ExitStack
from pathlib import Path
import shutil
import sys
import tempfile
import threading
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import gallery
import localexile as le


def run(game=False, shots=None):
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        root=Path(tmp).resolve()
        shutil.copytree(ROOT/'web',root/'web')
        gallery.ROOT=root
        target=root/'test-game'
        target.mkdir()
        with gallery.GalleryServer(0) as s, ExitStack() as stack:
            engine=s.mods.engine=le.Integration(root,target=target)
            threading.Thread(target=s.serve_forever,daemon=True).start()
            stack.callback(s.shutdown)
            b=pw.chromium.launch(channel='msedge')
            p=b.new_page(viewport={'width':390,'height':844})
            p.set_default_timeout(8000)
            errors=[]
            p.on('pageerror',lambda e:errors.append(str(e)))
            base='http://127.0.0.1:'+str(s.server_port)
            p.goto(base)
            p.click('#createWork')
            video=ROOT/'public/art/ART-VFX-001.webm'
            p.set_input_files('#clipInput',str(video))
            p.fill('[name=author]','Lumen Example')
            p.click('#createForm summary')
            p.fill('[name=key]','FLARE')
            p.fill('[name=skill]','Fireball')
            expect(p.locator('#clipPreview')).to_have_js_property('readyState',4)
            expect(p.locator('#clipPreview')).to_have_js_property('seeking',False)
            if shots: p.screenshot(path=str(shots/'editor.png'))
            p.click('#installWork')
            p.wait_for_url('**/*work=MOD-FLARE')
            expect(p.locator('#viewer')).to_be_visible()
            expect(p.locator('#film')).not_to_have_js_property('currentTime',0)
            assert not p.locator('#saveBlend').is_visible()
            p.click('#lePanel summary')
            expect(p.locator('#leAction')).to_have_text('补充 Blender 工程')
            with p.expect_file_chooser() as choose:
                p.click('#leAction')
            choose.value.set_files(str(video.with_suffix('.blend')))
            expect(p.locator('#saveBlend')).to_be_visible()
            expect(p.locator('#lePanel')).to_have_js_property('open',True)
            p.reload()
            expect(p.locator('#viewer')).to_be_visible()
            assert p.evaluate('document.body.scrollWidth')==390
            p.click('#lePanel summary')
            if game:
                expect(p.locator('#leTrust')).to_be_visible()
                expect(p.locator('#leAction')).to_be_disabled()
                p.check('#trustBlend')
                p.click('#leAction')
                expect(p.locator('#leAction')).to_be_visible(timeout=180000)
                assert '预检通过' in p.inner_text('#leBadge'),p.inner_text('#leText')
                p.locator('#leAction').scroll_into_view_if_needed()
                assert p.evaluate('viewer.scrollWidth<=viewer.clientWidth+1')
                if shots: p.screenshot(path=str(shots/'mobile.png'))
                with p.expect_download() as event:
                    p.click('#leDownload')
                with ZipFile(event.value.path()) as z:
                    assert {'mod.json','Server/Preview.cs'}<=set(z.namelist())
                    assert any(name.endswith('.ao') for name in z.namelist())
                    assert all(name=='mod.json' or name=='Server/Preview.cs' or name.startswith('client/') for name in z.namelist())
                p.set_viewport_size({'width':1440,'height':1020})
                if shots: p.screenshot(path=str(shots/'desktop.png'))
                p.click('#leAction')
                expect(p.locator('#leBadge')).to_have_text('已安装',timeout=30000)
                mod_id,cmd=le.identity('MOD-FLARE')
                assert p.inner_text('#leCmd')=='/'+cmd
                assert le.check_install(target,mod_id)['id']==mod_id
                p.reload()
                p.click('#lePanel summary')
                expect(p.locator('#leAction')).to_have_text('移除试放 Mod')
                p.click('#leAction')
                p.click('#leCancel')
                expect(p.locator('#leAction')).to_have_text('移除试放 Mod')
                p.click('#leAction')
                p.click('#leAction')
                expect(p.locator('#leBadge')).to_have_text('已移除',timeout=30000)
                le.lock_paths(target,mod_id)
                assert not le.install_stamp(engine.cache,target,'MOD-FLARE').exists()
            p.click('#close')
            p.fill('#search','Lumen Example Fireball')
            expect(p.locator('#count')).to_have_text('1')
            assert not errors,errors
            b.close()
            print('Player import OK; isolated Local Exile round trip:',game)


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--game',action='store_true')
    ap.add_argument('--shots',type=Path)
    args=ap.parse_args()
    run(args.game,args.shots)
