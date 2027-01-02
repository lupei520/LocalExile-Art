"""Verify every local link and exercise both ZIP downloads in Edge."""
import argparse
from pathlib import Path
from urllib.parse import unquote
from zipfile import ZipFile
from playwright.sync_api import sync_playwright


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('index',type=Path)
    p.add_argument('--browser',default='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe')
    p.add_argument('--screenshot',type=Path)
    args=p.parse_args()
    page_path=args.index.resolve(strict=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=args.browser, headless=True)
        page=browser.new_page(viewport=dict(width=1320,height=850),accept_downloads=True)
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(page_path.as_uri())
        links=page.locator('[href],[src]').evaluate_all("nodes=>nodes.map(e=>e.getAttribute('href')||e.getAttribute('src'))")
        for link in filter(None,links):
            if not (page_path.parent/unquote(link)).exists():
                raise FileNotFoundError(link)
        total=page.locator('article').count()
        assert total > 0 and page.locator('article:visible').count()==total
        page.wait_for_function("document.querySelector('article img').naturalWidth > 0")
        if args.screenshot:
            page.screenshot(path=str(args.screenshot))
        for mode in ('vfx','spell','multi','all'):
            page.click(f'[data-mode={mode}]')
            matches=page.locator('article:visible').evaluate_all('nodes=>nodes.map(e=>e.dataset)')
            assert all(mode=='all' or m['group']==mode or (mode=='multi' and int(m['layers'])>1) for m in matches)
        page.fill('input','does not exist')
        assert page.is_visible('#empty')
        first=page.locator('article').first
        uid=first.get_attribute('data-uid')
        page.fill('input',uid.lower())
        assert page.locator('article:visible').count()==1
        page.click('article:visible .shot')
        assert page.is_visible('dialog') and uid in page.inner_text('dialog b')
        page.keyboard.press('Escape')
        for i,expected in enumerate(('project.json','b2p-manifest.json')):
            with page.expect_download() as pick:
                first.locator('.downloads a').nth(i).click()
            with ZipFile(pick.value.path()) as z:
                assert expected in z.namelist() and z.testzip() is None
        page.set_viewport_size(dict(width=390,height=780))
        page.fill('input',first.locator('h2').inner_text())
        assert first.is_visible() and page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        first.locator('summary').click()
        assert first.locator('details p').is_visible()
        assert not errors,errors
        print('Index OK',total,'works,',len(links),'local paths, two ZIP downloads')
        browser.close()


if __name__=='__main__':
    main()
