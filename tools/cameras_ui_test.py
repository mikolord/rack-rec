"""Camera management and discovery UI in a disposable browser when available."""
import os

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print('SKIP cameras UI: Playwright is not installed')
    raise SystemExit(0)

from srvtest import TestServer


def check(label, condition):
    print(('ok   ' if condition else 'FAIL ') + label)
    if not condition:
        raise AssertionError(label)


with sync_playwright() as playwright:
    if not os.path.isfile(playwright.chromium.executable_path):
        print('SKIP cameras UI: browser is not installed')
        raise SystemExit(0)
    with TestServer() as server:
        server.call('POST', '/api/cameras', {'name': 'Test One', 'url': 'demo://test'})
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True,
                                      color_scheme='dark', user_agent='Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)')
        jar = next(h.cookiejar for h in server.op.handlers if hasattr(h, 'cookiejar'))
        cookie = next(iter(jar))
        context.add_cookies([{'name': cookie.name, 'value': cookie.value, 'url': server.base}])
        page = context.new_page()
        searches = []

        def state(route):
            response = route.fetch()
            payload = response.json()
            for cam in payload.get('cameras', []):
                cam['host'] = '192.0.2.4'
            route.fulfill(response=response, json=payload)

        def discover(route):
            items = [
                {'ip': '192.0.2.4', 'brand': 'Already Added', 'activated': True},
                {'ip': '192.0.2.4', 'brand': 'Already Activated', 'activated': False},
            ]
            if searches:
                items.append({'ip': '192.0.2.5', 'brand': 'New Camera', 'activated': True})
            route.fulfill(json={'running': False, 'finished': 1 if searches else 0, 'items': items, 'auto': []})

        def start(route):
            searches.append(True)
            route.fulfill(json={'ok': True})

        page.route('**/api/state', state)
        page.route('**/api/discover', discover)
        page.route('**/api/discover/start', start)
        page.goto(server.base + '/#cameras')
        more = page.get_by_role('button', name='Действия: Test One')
        more.wait_for()
        check('connected camera in its own panel', page.get_by_role('region', name='Подключённые камеры').count() == 1)
        check('add and discovery in a separate panel', page.get_by_role('region', name='Добавить камеры').count() == 1)
        check('camera actions initially collapsed', more.get_attribute('aria-expanded') == 'false' and page.locator('.cam-connected-row').get_by_role('button', name='Настройки').count() == 0)
        check('no new scan on opening tab', not searches)
        check('connected devices excluded from discovery', page.get_by_text('Already Added').count() == 0 and page.get_by_text('Already Activated').count() == 0)
        more.click()
        check('camera actions expand in the card', more.get_attribute('aria-expanded') == 'true' and page.locator('.cam-action-buttons').is_visible())
        check('watch, settings and power available', page.locator('.cam-action-buttons').get_by_role('button').count() == 3)
        page.locator('.cam-connected-row .cam-power').click()
        page.wait_for_function("document.querySelector('.cam-connected-row')?.classList.contains('disabled')")
        check('power action still works', page.locator('.cam-connected-row .cam-power').get_attribute('aria-pressed') == 'false')
        more.click()
        check('camera actions collapse again', more.get_attribute('aria-expanded') == 'false')
        page.get_by_role('button', name='Найти камеры').click()
        page.get_by_text('New Camera').wait_for()
        check('button starts search and shows new camera', len(searches) == 1 and page.get_by_text('New Camera').count() == 1)
        check('already connected camera remains hidden after scan', page.get_by_text('Already Added').count() == 0)
        check('manual add and IP entry remain available', page.get_by_role('button', name='Вручную').is_visible() and page.get_by_placeholder('IP-адрес камеры').count() == 1)
        check('no horizontal overflow', not page.evaluate('document.documentElement.scrollWidth > innerWidth'))
        if os.environ.get('RR_CAMERA_SCREENSHOT'):
            page.screenshot(path=os.environ['RR_CAMERA_SCREENSHOT'], full_page=True)
        browser.close()
print('ВСЁ OK')
