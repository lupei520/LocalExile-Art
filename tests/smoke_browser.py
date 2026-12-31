"""Optional smoke test against the built local catalog using Playwright + Chromium."""
from argparse import ArgumentParser
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlencode
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import browse
import catalog


def build_fixture(root):
    """Build an isolated index so browser checks never depend on local exports."""
    fireball = 'metadata/effects/spells/fireball/fireball_new2.ao'
    graph = 'metadata/effects/spells/fireball/core.fxgraph'
    source = root / 'data'
    tables = source / 'tables'
    tables.mkdir(parents=True)
    (tables / 'Projectiles.json').write_text(
        json.dumps([{'AOFile': fireball, 'Id': 'Fireball'}]), encoding='utf-8',
    )
    with ZipFile(source / 'game-files.zip', 'w') as archive:
        archive.writestr(fireball, f'"{graph}"')
        archive.writestr(graph, '')
    db_path = root / 'catalog.sqlite'
    catalog.build(source, db_path)
    return db_path


def check_mobile_favorites(phone, base, fireball):
    other = phone.context.new_page()
    other.goto(base)
    ui = phone.locator
    ui('#toggle-favorite').click()
    expect(other.locator('#favorite-count')).to_have_text('1')
    ui('#open-favorites').click()

    def upload(items):
        data = json.dumps({'version': 1, 'items': items}).encode()
        ui('#favorites-file').set_input_files({'name': 'saved.json', 'mimeType': 'application/json', 'buffer': data})

    missing = 'metadata/effects/not-in-this-catalog.ao'
    upload([{'path': fireball.upper().replace('/', '\\'), 'title': 'duplicate'}, {'path': missing, 'title': '旧条目'}])
    expect(ui('#favorites-note')).to_contain_text('新增 1 条')
    expect(ui('.favorite-item')).to_have_count(2)
    assert ui('#favorites').evaluate('el => el.scrollWidth <= el.clientWidth')
    upload([{'path': 'metadata/added.ao', 'title': 'new'}, {'path': 'metadata/../bad', 'title': 'bad'}])
    expect(ui('#favorites-note')).to_contain_text('未导入')
    expect(ui('#favorite-count')).to_have_text('2')
    ui('#favorite-filter').fill('旧条目')
    expect(ui('.favorite-item')).to_have_count(1)
    phone.evaluate("window.__spaMarker = 'still-here'")
    ui('.favorite-item a').click()
    assert phone.evaluate('window.__spaMarker') == 'still-here'
    expect(ui('#detail-status')).to_contain_text(missing)
    ui('#open-favorites').click()
    expect(ui('#favorite-list')).to_contain_text('当前索引未找到')
    ui('.favorite-item', has_text=missing).locator('button').click()
    expect(other.locator('#favorite-count')).to_have_text('1')
    ui('.favorite-item a').click()
    expect(ui('#effect-path')).to_be_visible()
    expect(ui('#effect-path')).to_have_text(fireball)
    ui('#toggle-favorite').click()
    expect(other.locator('#favorite-count')).to_have_text('0')
    phone.evaluate("() => { Storage.prototype.setItem = () => { throw new Error('simulated full storage'); }; }")
    ui('#toggle-favorite').click()
    expect(ui('#toast')).to_contain_text('未保存')
    expect(ui('#toggle-favorite')).to_have_attribute('aria-pressed', 'false')
    other.close()


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--browser', help='Path to a local Chromium-based executable')
    parser.add_argument('--screenshots', type=Path, help='Optional output folder for desktop and phone screenshots')
    args = parser.parse_args()
    fireball = 'metadata/effects/spells/fireball/fireball_new2.ao'

    with TemporaryDirectory() as directory:
        db_path = build_fixture(Path(directory))
        with browse.CatalogServer(0, db_path=db_path) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f'http://127.0.0.1:{server.server_port}'
            try:
                with sync_playwright() as api:
                    browser = api.chromium.launch(executable_path=args.browser)
                    try:
                        desktop = browser.new_page(viewport={'width': 1440, 'height': 900})
                        errors = []
                        desktop.on('pageerror', lambda err: errors.append(str(err)))
                        desktop.add_init_script('''Object.defineProperty(navigator, 'clipboard', {value: {
                            writeText: async (text) => { window.__testCopiedPath = text; }
                        }});''')
                        desktop.goto(base)
                        expect(desktop.locator('#connection-label')).to_have_text('本地索引就绪')
                        expect(desktop.locator('#stat-total')).not_to_have_text('—')
                        desktop.keyboard.press('/')
                        search = desktop.locator('#search-input')
                        expect(search).to_be_focused()
                        search.fill('火球')
                        search.press('Enter')
                        expect(desktop.locator('.result-row').first).to_contain_text(fireball)
                        desktop.locator('#ext-filter').select_option('ao')
                        desktop.locator('#source-filter').select_option('table')
                        expect(desktop.locator('.result-row').first).to_contain_text(fireball)
                        expect(desktop.locator('.result-ext').first).to_have_text('.ao')
                        if desktop.locator('#list-next').is_visible():
                            desktop.locator('#list-next').click()
                            expect(desktop.locator('#page-input')).to_have_value('2')
                            desktop.locator('#list-prev').click()
                            expect(desktop.locator('#page-input')).to_have_value('1')
                        desktop.locator('.result-row').first.click()
                        expect(desktop.locator('#effect-path')).to_have_text(fireball)
                        expect(desktop.locator('#effect-refs')).to_contain_text('Projectiles[0]')
                        expect(desktop.locator('#outgoing-list .relation-link').first).to_be_visible()
                        desktop.locator('#toggle-favorite').click()
                        expect(desktop.locator('#toggle-favorite')).to_have_attribute('aria-pressed', 'true')
                        desktop.locator('#copy-path').click()
                        expect(desktop.locator('#toast')).to_have_text('已复制资源路径')
                        assert desktop.evaluate('window.__testCopiedPath') == fireball
                        sub = desktop.locator('#outgoing-list .relation-link').first
                        target = sub.get_attribute('data-path')
                        sub.click()
                        expect(desktop.locator('#effect-path')).to_have_text(target)
                        desktop.go_back()
                        expect(desktop.locator('#effect-path')).to_have_text(fireball)
                        desktop.reload()
                        expect(desktop.locator('#effect-path')).to_have_text(fireball)
                        expect(desktop.locator('.result-row').first).to_contain_text(fireball)
                        expect(desktop.locator('#ext-filter')).to_have_value('ao')
                        expect(desktop.locator('#source-filter')).to_have_value('table')
                        expect(desktop.locator('#toggle-favorite')).to_have_attribute('aria-pressed', 'true')
                        desktop.locator('#open-favorites').click()
                        expect(desktop.locator('#favorite-list a')).to_have_count(1)
                        with desktop.expect_download() as event:
                            desktop.locator('#export-favorites').click()
                        exported = Path(event.value.path()).read_bytes()
                        assert json.loads(exported)['items'][0]['path'] == fireball
                        file = {'name': 'favorites.json', 'mimeType': 'application/json', 'buffer': exported}
                        desktop.locator('#favorites-file').set_input_files(file)
                        expect(desktop.locator('#favorites-note')).to_contain_text('新增 0 条')
                        desktop.locator('#favorite-filter').fill('非存在词')
                        expect(desktop.locator('#favorite-list a')).to_have_count(0)
                        desktop.locator('#close-favorites').click()
                        if args.screenshots:
                            args.screenshots.mkdir(parents=True, exist_ok=True)
                            desktop.screenshot(path=args.screenshots / 'catalog-desktop.png')
                        desktop.get_by_role('link', name='Projectiles[0]', exact=True).click()
                        expect(search).to_have_value('Projectiles[0]')
                        expect(desktop.locator('#results-count')).to_have_text('1 条路径')
                        search.fill('非存在词_zzz')
                        search.press('Enter')
                        expect(desktop.locator('#results-content')).to_contain_text('没有找到匹配的路径')

                        mobile = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True)
                        phone = mobile.new_page()
                        phone.on('pageerror', lambda err: errors.append(str(err)))
                        phone.goto(base + '/?' + urlencode({'q': '火球', 'path': fireball}))
                        expect(phone.locator('#effect-path')).to_be_visible()
                        expect(phone.locator('#effect-path')).to_have_text(fireball)
                        assert phone.locator('.skip-link').evaluate("a => getComputedStyle(a).clipPath !== 'none'")
                        assert phone.evaluate('document.documentElement.scrollWidth === window.innerWidth')
                        if args.screenshots:
                            args.screenshots.mkdir(parents=True, exist_ok=True)
                            phone.screenshot(path=args.screenshots / 'catalog-phone.png', full_page=True)
                        check_mobile_favorites(phone, base, fireball)
                        phone.locator('#close-detail').click()
                        expect(phone.locator('.result-row').first).to_be_visible()
                        assert not errors, errors
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join(5)
    print('Desktop and phone catalog smoke test passed.')


if __name__ == '__main__':
    main()
