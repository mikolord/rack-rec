"""Monitoring directory reports actual camera and stream state without starting extra streams."""
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from srvtest import TestServer


def run(engine, server):
    browser = engine.launch(headless=True)
    context = browser.new_context(viewport={'width': 1440, 'height': 900},
                                  color_scheme='dark', service_workers='block')
    jar = next(h.cookiejar for h in server.op.handlers if hasattr(h, 'cookiejar'))
    cookie = next(iter(jar))
    context.add_cookies([{'name': cookie.name, 'value': cookie.value, 'url': server.base}])
    page = context.new_page()
    starts, errors = [], []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def state(route):
        response = route.fetch()
        payload = response.json()
        original = payload['cameras'][0]
        payload['cameras'] = [dict(original, id=f'{n:08x}', name=f'Camera {n}', online=online,
                                   rec={'state': 'recording'} if n == 2 else {})
                              for n, online in [(1, None), (2, True), (3, False)]]
        route.fulfill(response=response, json=payload)

    def live(route):
        if not route.request.url.endswith('/stop'):
            starts.append(route.request.url)
        route.fulfill(json={'ok': True, 'url': '/fake.m3u8'})

    page.route('**/api/state', state)
    page.route('**/api/cameras/*/live**', live)
    page.route('**/fake.m3u8', lambda route: route.fulfill(status=404))
    page.goto(server.base + '/#live')
    rows = page.locator('.vd-row')
    rows.first.wait_for()
    assert rows.count() == 3
    assert 'Идёт запись' in rows.nth(1).inner_text()
    assert 'Нет связи' in rows.nth(2).inner_text()
    assert 'Проверка камер' in page.locator('.vd-brand').inner_text()
    page.wait_for_timeout(300)
    assert len(starts) <= 2, starts
    video = page.locator('.nvr-cell video').first
    video.evaluate("el => { Object.defineProperty(el, 'error', { configurable: true, value: {code: 2} }); el.dispatchEvent(new Event('error')); }")
    page.get_by_text('Переподключение', exact=False).first.wait_for()
    page.locator('.vd-channel-title').click()
    assert not rows.count()
    page.locator('.vd-channel-title').click()
    assert rows.count() == 3
    page.get_by_label('Тема', exact=True).click()
    assert page.locator('html').get_attribute('data-theme') == 'light'
    assert page.locator('.vd-open-channel').first.is_visible()
    page.locator('.vd-star').nth(1).click()
    page.locator('.nvr-seg button').last.click()
    assert rows.count() == 1 and 'Camera 2' in rows.first.inner_text()
    page.locator('.nvr-seg button').first.click()
    page.locator('.vd-open-channel').nth(1).dblclick()
    page.locator('.nvr-wall.one').wait_for()
    layer = page.locator('.nvr-wall.one .cg-layer').first
    layer.hover()
    page.mouse.wheel(0, -250)
    page.wait_for_function("""() => {
        const v = document.querySelector('.nvr-wall.one .cg-layer')?.parentElement.querySelector('.nvr-gesture-media')
        return v && !v.style.transform.includes('scale(1)')
    }""")
    page.mouse.wheel(0, 500)
    page.wait_for_function("""document.querySelector('.nvr-wall.one .cg-layer').parentElement.querySelector('.nvr-gesture-media').style.transform.includes('scale(1)')""")
    page.locator('.vd-grids button').nth(1).click()
    assert not page.locator('.nvr-wall.one').count()
    assert 'Camera 2' in page.locator('.vd-current').inner_text()
    page.set_viewport_size({'width': 390, 'height': 844})
    page.locator('.nvr-foot').wait_for()
    assert page.locator('.vd-side').count() == 0
    page.set_viewport_size({'width': 1000, 'height': 600})
    page.locator('.vd-side').wait_for()
    assert 'Camera 2' in page.locator('.vd-current').inner_text()
    assert page.locator('.page-head h2').bounding_box()['y'] >= 0
    page.locator('.ph-more').click()
    page.get_by_role('menuitem', name='Кадр целиком').click()
    assert page.locator('.vd-stage').get_attribute('data-fit') == 'contain'
    side = page.locator('.vd-side').bounding_box()
    page.locator('.vd-actions').get_by_role('button', name='Архив', exact=True).click()
    page.locator('.archive').wait_for()
    assert page.locator('.vd-side').bounding_box() == side
    assert 'Camera 2' in page.locator('.campick').inner_text()
    page.locator('.vd-open-channel').first.click()
    page.locator('.campick').get_by_text('Camera 1', exact=True).wait_for()
    page.locator('.vd-side nav').get_by_text('Просмотр', exact=True).click()
    page.locator('.vd-stage').wait_for()
    assert page.locator('.vd-stage').get_attribute('data-fit') == 'contain'
    assert not errors, errors
    context.close()
    browser.close()
    print('ok desktop status, favorites, focus, resize and theme', engine.name)


if __name__ == '__main__':
    with TestServer() as server, sync_playwright() as playwright:
        assert server.call('POST', '/api/cameras', {'name': 'Demo', 'url': 'demo://test'})[0] == 200
        run(playwright.chromium, server)
        run(playwright.webkit, server)
