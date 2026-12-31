"""Recorder archive action with a mocked clip, desktop and mobile browsers."""
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from srvtest import TestServer


def run(engine, mobile):
    with TestServer() as server:
        code, preview = server.call('POST', '/api/nvr/channels/preview', {'host': '192.0.2.41', 'mode': 'hikvision', 'count': 1})
        assert code == 200
        assert server.call('POST', '/api/nvr/channels/import', {'preview': preview['preview'], 'channels': [1]})[0] == 200
        browser = engine.launch(headless=True)
        context = browser.new_context(viewport={'width': 390 if mobile else 1440, 'height': 844 if mobile else 900},
                                      is_mobile=mobile, has_touch=mobile, color_scheme='dark', service_workers='block')
        jar = next(h.cookiejar for h in server.op.handlers if hasattr(h, 'cookiejar'))
        cookie = next(iter(jar))
        context.add_cookies([{'name': cookie.name, 'value': cookie.value, 'url': server.base}])
        page = context.new_page()
        errors, posts = [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        def nvr(route):
            if route.request.method == 'POST':
                posts.append(route.request.post_data_json)
                route.fulfill(json={'ok': True, 'job': 'a' * 24})
            else:
                route.continue_()
        def job(route):
            if route.request.method == 'DELETE':
                route.fulfill(json={'ok': True})
            else:
                route.fulfill(json={'state': 'ready'})
        page.route('**/api/archive/*/nvr', nvr)
        page.route('**/api/archive/*/nvr/*', job)
        page.route('**/api/archive/*/nvr/*/video*', lambda route: route.fulfill(status=200, body=b'', content_type='video/mp4'))
        page.goto(server.base + '/#archive')
        page.get_by_role('button', name='Архив регистратора').click()
        dialog = page.get_by_role('dialog', name='Архив регистратора')
        assert dialog.get_by_text('Совместимость', exact=False).count() == 1
        dialog.get_by_label('Начало').fill('2026-01-02T03:04:05')
        dialog.get_by_label('Длительность, секунд').fill('30')
        assert not posts
        dialog.get_by_role('button', name='Получить видео').click()
        dialog.get_by_role('link', name='Скачать видео').wait_for()
        assert len(posts) == 1 and 'from' in posts[0] and 'to' in posts[0]
        assert dialog.locator('video').count() == 1
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
        assert not errors, errors
        dialog.get_by_role('button', name='Закрыть').click()
        context.close()
        browser.close()
        print('ok', engine.name, 'mobile' if mobile else 'desktop')


if __name__ == '__main__':
    with sync_playwright() as playwright:
        run(playwright.chromium, False)
        run(playwright.webkit, True)
