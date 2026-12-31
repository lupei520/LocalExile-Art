"""Check local file playback using an isolated browser profile."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--browser',required=True)
parser.add_argument('--gallery',type=Path,default=Path('.local/spells/index.html'))
parser.add_argument('--shots',type=Path)
args=parser.parse_args()
with sync_playwright() as p, TemporaryDirectory() as tmp:
    browser=p.chromium.launch(executable_path=args.browser,headless=True)
    page=browser.new_page(viewport={'width':1440,'height':930},accept_downloads=True)
    errors=[]
    page.on('pageerror',lambda err:errors.append(str(err)))
    page.goto(args.gallery.resolve().as_uri())
    assert page.locator('.card').count()==32
    assert page.locator('#g0000').is_visible()
    if args.shots:
        args.shots.mkdir(parents=True,exist_ok=True)
        page.screenshot(path=str(args.shots/'desktop.png'))
    page.fill('#q','火球')
    assert page.locator('#g0000').is_visible()
    page.fill('#q','Fireball')
    page.click('#g0000')
    page.reload()
    page.click('#only')
    assert page.locator('.card').count()==1
    page.click('.open')
    page.wait_for_function('document.getElementById("player").currentTime>0.1')
    page.select_option('#rate','0.5')
    assert page.locator('#player').evaluate('v=>v.playbackRate')==.5
    page.click('#stages button:nth-child(2)')
    page.click('#step')
    assert page.input_value('#seek')=='12'
    page.click('#back')
    assert page.input_value('#seek')=='11'
    for key in ('blend','bundle'):
        with page.expect_download(timeout=8000) as info:
            page.click('#'+key)
        dest=Path(tmp)/key
        info.value.save_as(str(dest))
        assert dest.read_bytes()==(args.gallery.parent/'g0000'/info.value.suggested_filename).read_bytes()
    from zipfile import ZipFile
    with ZipFile(Path(tmp)/'bundle') as archive:
        assert archive.testzip() is None
        for file in ('g0000.blend','cover.png','preview.webm','LICENSE'):
            assert file in archive.namelist()
    for key,ext in [('webm','preview.webm'),('png','cover.png')]:
        with page.expect_popup(timeout=8000) as info:
            page.click('#'+key)
        tab=info.value
        tab.wait_for_load_state('domcontentloaded')
        assert tab.url.endswith('/g0000/'+ext)
        tab.close()
    page.keyboard.press('Escape')
    page.click('#clear')
    page.click('#next')
    assert page.locator('#page').inner_text().startswith('2 /')
    page.click('#prev')
    page.click('#list')
    page.click('#playall')
    page.wait_for_function('document.querySelector(".film video")?.currentTime > 0')
    page.click('#playall')
    page.click('#list')
    page.set_viewport_size({'width':390,'height':840})
    page.fill('#q','Arc')
    assert page.locator('#g0300').is_visible()
    assert page.evaluate('document.body.scrollWidth<=innerWidth')
    if args.shots:
        page.screenshot(path=str(args.shots/'phone.png'))
    page.locator('.open').first.click()
    assert page.locator('#detail').evaluate('d=>d.scrollWidth<=d.clientWidth')
    page.click('#close')
    assert not errors,errors
    browser.close()
print('OK · offline atlas, search, favorite, frame, rates, 2 downloads, 2 media tabs, playback, mobile')
