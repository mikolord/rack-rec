"""Disposable browser checks for the live wall and its stream budget."""
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from srvtest import TestServer


def run(browser, server, mobile):
    context = browser.new_context(viewport={'width': 390 if mobile else 1440, 'height': 844 if mobile else 900},
                                  is_mobile=mobile, has_touch=mobile, color_scheme='dark', service_workers='block')
    jar = next(h.cookiejar for h in server.op.handlers if hasattr(h, 'cookiejar'))
    cookie = next(iter(jar))
    context.add_cookies([{'name': cookie.name, 'value': cookie.value, 'url': server.base}])
    page = context.new_page()
    errors = []
    active = set()
    peak = [0]
    page.on('pageerror', lambda error: errors.append(str(error)))

    def state(route):
        response = route.fetch()
        payload = response.json()
        original = payload['cameras'][0]
        payload['cameras'] = [dict(original, id=f'{i:08x}', name=f'Camera {i}', online=True) for i in range(1, 26)]
        route.fulfill(response=response, json=payload)

    def live(route):
        cid = route.request.url.split('/cameras/')[1].split('/')[0]
        if route.request.url.endswith('/stop'):
            active.discard(cid)
            route.fulfill(json={'ok': True})
        else:
            active.add(cid)
            peak[0] = max(peak[0], len(active))
            route.fulfill(json={'ok': True, 'url': '/fake.m3u8'})

    page.route('**/api/state', state)
    page.route('**/api/cameras/*/live**', live)
    page.route('**/fake.m3u8', lambda route: route.fulfill(status=404))
    page.goto(server.base + '/#live')
    page.locator('.nvr-cell').first.wait_for()
    page.locator('.ph-more').click()
    page.get_by_role('menuitem', name='Настроить окна').click()
    page.locator('.ne-presets button').last.click()
    page.locator('.nvr-donebtn').click()
    assert page.evaluate("localStorage.getItem('rr_grid_all')") == '25'
    page.wait_for_function("document.querySelectorAll('.nvr-cell').length === 25")
    page.wait_for_function("document.querySelectorAll('.nvr-preview-open').length === 17")
    assert peak[0] <= 8, (active, peak)
    assert page.locator('html').get_attribute('data-look') == 'aurora'
    page.locator('.nvr-preview-open').last.click()
    page.wait_for_function("document.querySelector('.nvr-wall.one') !== null")
    page.wait_for_timeout(500)
    assert peak[0] <= 8, (active, peak)
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    assert not errors, errors
    context.close()
    print('ok', browser.browser_type.name, 'mobile' if mobile else 'desktop', 'peak', peak[0])


if __name__ == '__main__':
    with TestServer() as server, sync_playwright() as playwright:
        assert server.call('POST', '/api/cameras', {'name': 'Test', 'url': 'demo://test'})[0] == 200
        for engine, mobile in [(playwright.chromium, False), (playwright.webkit, True)]:
            browser = engine.launch(headless=True)
            run(browser, server, mobile)
            browser.close()
