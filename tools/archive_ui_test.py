"""Archive rail, seeking, zoom and iPhone prewarming in a browser when available."""
import os
from pathlib import Path
import re
import sys
import time

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print('SKIP archive UI: Playwright is not installed')
    raise SystemExit(0)

from srvtest import TestServer


def check(label, condition):
    print(('ok   ' if condition else 'FAIL ') + label)
    if not condition:
        raise AssertionError(label)


with sync_playwright() as playwright:
    if not os.path.isfile(playwright.chromium.executable_path):
        print('SKIP archive UI: browser is not installed')
        raise SystemExit(0)
    with TestServer() as server:
        _, result = server.call('POST', '/api/cameras', {'name': 'demo', 'url': 'demo://test'})
        cid = result['camera']['id']
        day = time.strftime('%Y-%m-%d')
        folder = Path(server.rec_dir) / cid / day
        folder.mkdir(parents=True)
        for hour in ('06', '12', '18'):
            path = folder / (hour + '-00-00.mp4')
            path.write_bytes(b'0' * 2048)
            start = time.mktime(time.strptime(day + ' ' + hour + ':00:00', '%Y-%m-%d %H:%M:%S'))
            os.utime(path, (start + 1800, start + 1800))
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True,
                                      color_scheme='dark', user_agent='Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)')
        jar = next(h.cookiejar for h in server.op.handlers if hasattr(h, 'cookiejar'))
        cookie = next(iter(jar))
        context.add_cookies([{'name': cookie.name, 'value': cookie.value, 'url': server.base}])
        context.add_init_script("""Object.defineProperty(HTMLMediaElement.prototype, 'readyState', { get() { return 4; } });
            Object.defineProperty(HTMLMediaElement.prototype, 'paused', { get() { return false; } });
            HTMLMediaElement.prototype.play = function() { return Promise.resolve(); };""")
        page = context.new_page()
        requests = []

        def media(route):
            requests.append((route.request.url, route.request.headers.get('range', '')))
            route.fulfill(status=206, body=b'0', headers={'Content-Range': 'bytes 0-0/2048',
                          'Accept-Ranges': 'bytes', 'Content-Type': 'video/mp4'})

        page.route('**/rec/**', media)
        page.goto(server.base + '/#archive')
        page.get_by_role('button', name='Открыть шкалу времени').wait_for()
        page.wait_for_timeout(600)
        check('latest recording is prepared before playback', any('18-00-00' in u and r == 'bytes=0-0' for u, r in requests))
        check('old blue timeline is hidden', not page.locator('.tl-bar').is_visible())
        page.get_by_role('button', name='Открыть шкалу времени').click()
        rail = page.get_by_role('slider', name='Время записи')
        check('side scale opens', rail.is_visible())
        rail.focus()
        before = rail.get_attribute('aria-valuenow')
        page.keyboard.press('ArrowUp')
        check('keyboard changes position', before != rail.get_attribute('aria-valuenow'))
        rect = rail.bounding_box()
        page.mouse.move(rect['x'] + 20, rect['y'] + rect['height'] * .26)
        page.mouse.down()
        page.mouse.move(rect['x'] + 20, rect['y'] + rect['height'] * .2705)
        page.mouse.up()
        page.wait_for_timeout(2400)
        check('drag selects the expected recording', any('06-00-00' in u and r != 'bytes=0-0' for u, r in requests))
        check('next recording prepared after playback starts', any('12-00-00' in u and r == 'bytes=0-0' for u, r in requests))
        check('scale closes after selection', page.locator('.ar-overlay').count() == 0)
        edge = page.get_by_role('button', name='Открыть шкалу времени').bounding_box()
        x, y = edge['x'] + edge['width'] / 2, edge['y'] + edge['height'] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x - 25, y)
        check('swipe from edge opens scale', page.locator('.ar-overlay').is_visible())
        page.mouse.up()
        page.keyboard.press('Escape')
        check('escape closes scale', page.locator('.ar-overlay').count() == 0)
        page.get_by_role('button', name='Крупнее').first.click()
        check('zoom works', page.locator('.ar-rail-controls .tl-span').inner_text() == '12 ч')
        page.locator('button.ap-more').click()
        page.get_by_role('menuitem', name=re.compile('Выделить отрезок')).click()
        check('range handles remain available', page.locator('.tl-sel').is_visible() and page.locator('.tl-h').count() == 2)
        check('no horizontal overflow', not page.evaluate('document.documentElement.scrollWidth > innerWidth'))
        browser.close()
print('ВСЁ OK')
