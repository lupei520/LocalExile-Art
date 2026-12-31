"""Smoke test isolated, unpacked release downloads. No client or local service required."""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from playwright.sync_api import sync_playwright, expect


def check(browser, archive, seen):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        with ZipFile(archive) as z:
            entries = z.namelist()
            assert len(set(entries)) == len(entries)
            assert all((root/name).resolve().is_relative_to(root) and '.local' not in name for name in entries)
            z.extractall(root)
        hashes = (root/'SHA256SUMS.txt').read_text('utf-8').splitlines()
        assert {row[66:] for row in hashes} == set(entries)-{'SHA256SUMS.txt'}
        for row in hashes:
            assert hashlib.sha256((root/row[66:]).read_bytes()).hexdigest() == row[:64]
        manifest, = root.rglob('works.json')
        works = json.loads(manifest.read_text('utf-8'))['works']
        for w in works:
            assert w['id'] not in seen and w['license']=='MIT' and w['author']
            seen.add(w['id'])
            for k in ('coverFile','previewFile','blendFile'):
                assert (root/w[k]).stat().st_size > 1024
        errors = []
        page = browser.new_page(accept_downloads=True, reduced_motion='reduce', offline=True)
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.set_default_timeout(7000)
        page.goto((root/'index.html').as_uri())
        expect(page.locator('#count')).to_have_text(str(len(works)))
        expect(page.locator('#nativeOnly')).to_be_hidden()
        for work in (works[0], works[-1]):
            page.fill('#search', work['id'])
            expect(page.locator('.card')).to_have_count(1)
            page.click('.open')
            page.wait_for_function('document.querySelector("#film").currentTime > 0.1')
            page.click('#steps button:nth-child(2)')
            t = int(page.input_value('#seek'))
            page.click('#forward')
            assert int(page.input_value('#seek')) == t+1
            with page.expect_download() as d:
                page.click('#saveBlend')
            assert d.value.path().read_bytes() == (root/work['blendFile']).read_bytes()
            with page.expect_popup() as media:
                page.click('#saveVid')
            assert media.value.url == (root/work['previewFile']).as_uri()
            media.value.close()
            page.click('#close')
            page.set_viewport_size({'width':390,'height':850})
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.close()
        assert not errors, errors
        print('OK', archive.name, len(works), flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--browser', required=True)
    parser.add_argument('downloads', type=Path)
    args = parser.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=args.browser, headless=True)
        seen = set()
        for archive in sorted(args.downloads.glob('Exile-VFX-*.zip')):
            check(browser, archive, seen)
        browser.close()
        assert seen
        print('Verified unique works:', len(seen))
