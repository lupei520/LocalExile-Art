"""Opt-in local test against published work. Reads existing files, never rebuilds them."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sys
import threading
from urllib.parse import urlencode
from urllib.request import Request, build_opener, ProxyHandler
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gallery
from converter.vfxbridge import library, native


def check_comparison(page, base, uid):
    # Capture the page's snapshot. New packages can appear while the ZIP checks run.
    with page.expect_response(base+'/api/gallery') as response:
        page.goto(base+'/gallery?work='+uid)
    works = response.value.json()['items']
    paired = [w for w in works if w.get('native')]
    work = next(w for w in paired if w['id']==uid)
    page.wait_for_selector('#viewer[open]')
    page.click('#native')
    page.wait_for_function('''() => {const v=document.querySelector('#film');return v.currentSrc.includes('/native?') && v.readyState>=2}''')
    page.click('#original')
    page.wait_for_function('''() => document.querySelector('#film').currentSrc.includes('/video?')''')
    page.click('#compare')
    page.select_option('#rate','0.25')
    page.wait_for_function('''fps => {
        const [a,b]=document.querySelectorAll('#player video');
        return [a,b].every(v=>v.readyState>=2 && !v.paused && v.currentTime>0 && v.playbackRate===.25)
            && Math.abs(a.currentTime-b.currentTime)*fps<1;
    }''', arg=work['fps'])
    assert page.get_attribute('#film','src')==work['media']['video']
    assert page.get_attribute('#readback','src')==work['media']['native']
    # Start away from the autoplay position so the slider dispatches an input event.
    frame = work['frames']//2
    page.locator('#seek').fill(str(frame))
    page.click('#forward')
    at_frame = '''([fps,frame])=>[...document.querySelectorAll('#player video')].every(v=>
        !v.seeking && v.paused && Math.floor(v.currentTime*fps)+1===frame)'''
    page.wait_for_function(at_frame,arg=[work['fps'],frame+1])
    assert page.input_value('#seek')==str(frame+1)
    page.keyboard.press('ArrowLeft')
    page.wait_for_function(at_frame,arg=[work['fps'],frame])
    page.set_viewport_size({'width':360,'height':740})
    assert page.locator('#viewer').evaluate('d=>d.scrollWidth<=d.clientWidth')
    first, second = [page.locator(s).bounding_box() for s in ('#film','#readback')]
    assert second['y']>=first['y']+first['height'] and second['width']==first['width']
    href = page.get_attribute('#lookup','href')
    page.click('#close')
    page.wait_for_function('''()=>[...document.querySelectorAll('#player video')].every(v=>
        v.paused && !v.hasAttribute('src'))''')
    assert page.inner_text('#nativeCount')==str(len(paired))
    page.click('#nativeOnly')
    assert page.inner_text('#count')==str(len(paired)) and 'native=1' in page.url
    assert page.locator('.card').evaluate_all('nodes=>nodes.map(n=>n.dataset.id)')==[w['id'] for w in paired[:24]]
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    page.locator('.card .open').first.click()
    page.click('#compare')
    if len(paired)>1:
        page.click('#next')
        assert page.get_attribute('#readback','src')==paired[1]['media']['native']
        assert page.get_attribute('#film','src')==paired[1]['media']['video']
    page.keyboard.press('Escape')
    page.wait_for_selector('#viewer',state='hidden')
    page.set_viewport_size({'width':1280,'height':720})
    return href


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--browser', help='Optional Chromium executable for an end-to-end UI check')
    parser.add_argument('--work',default='ART-VFX-005')
    args = parser.parse_args()
    client = build_opener(ProxyHandler({}))
    with gallery.GalleryServer(0) as server:
        base = 'http://127.0.0.1:'+str(server.server_port)
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            def get(path):
                with client.open(base+path, timeout=15) as res:
                    return json.load(res)
            items = get('/api/gallery')['items']
            done = [w for w in items if w.get('native')]
            assert any(w['id']==args.work for w in done)
            checked = 0
            for w in done:
                folder = native.current(w['id'])
                with zipfile.ZipFile(folder/'native.zip') as z:
                    assert z.testzip() is None
                    doc = json.loads(z.read('b2p-manifest.json'))
                    assert doc['fileCount'] == len(z.namelist())-1 == w['native']['fileCount']
                for kind,(name,mime) in library.MEDIA.items():
                    with client.open(Request(base+w['media'][kind], headers={'Range':'bytes=0-31'}),timeout=12) as r:
                        assert r.status==206 and r.headers['Content-Type']==mime
                        with (folder/name).open('rb') as f:
                            assert r.read() == f.read(32)
            for path in library.references()['items']:
                detail = get('/api/effect?'+urlencode({'path':path}))
                assert detail['indexed'] and detail['preview']
                with client.open(base+detail['preview'], timeout=10) as r:
                    assert r.status==200 and r.headers['Content-Type'].startswith('image/')
                checked += 1
            if args.browser:
                from playwright.sync_api import sync_playwright
                with sync_playwright() as pw:
                    with closing(pw.chromium.launch(executable_path=args.browser, headless=True)) as browser:
                        page = browser.new_page()
                        errors = []
                        page.on('pageerror', lambda exc: errors.append(str(exc)))
                        href = check_comparison(page,base,args.work)
                        if href and 'path=' in href:
                            page.goto(base+href)
                            page.wait_for_selector('.work-candidate')
                            page.click('.work-candidate')
                            page.wait_for_selector('#viewer[open]')
                        assert not errors, errors
            print('OK', len(done), 'native works,', checked,'references, UI:',bool(args.browser))
        finally:
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    main()
