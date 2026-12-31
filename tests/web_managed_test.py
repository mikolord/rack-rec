"""Exercise the embedded Frigate controls, using a local non-networked controller."""
import os
from pathlib import Path
import sys
import time

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from managed_test import Controller, TestServer
from ai_worker_test import Worker


def check_browser(engine, width):
    mobile = width < 800
    with TestServer() as server, Controller(server.data_dir) as peer, Worker(server.data_dir):
        ids = []
        for name in ['Подъезд', 'Ворота', 'Гараж']:
            code, result = server.call('POST', '/api/cameras', {'name': name, 'url': 'demo://test'})
            assert code == 200
            ids.append(result['camera']['id'])
        browser = engine.launch(headless=True)
        ctx = browser.new_context(viewport={'width': width, 'height': 844 if mobile else 980}, has_touch=mobile,
                                  is_mobile=mobile, color_scheme='dark', service_workers='block', device_scale_factor=1)
        cookie = next(iter(next(h.cookiejar for h in server.op.handlers if hasattr(h, 'cookiejar'))))
        ctx.add_cookies([{'name': cookie.name, 'value': cookie.value, 'url': server.base}])
        p = ctx.new_page()
        p.set_default_timeout(12000)
        errors = []
        p.on('pageerror', lambda e: errors.append(str(e)))
        screenshot_dir = os.environ.get('RR_MANAGED_SHOTS')

        def shot(name):
            if screenshot_dir:
                dest = Path(screenshot_dir)
                dest.mkdir(exist_ok=True, parents=True)
                p.screenshot(path=str(dest / ('%s-%s-%s.png' % (engine.name, width, name))), animations='disabled')

        def btn(name):
            return p.get_by_role('button', name=name, exact=True)

        def scroll_top():
            p.evaluate('window.scrollTo(0,0)')
            p.wait_for_timeout(350)

        p.goto(server.base + '/#settings')
        p.locator('[data-recorder="local"]').click()
        btn('Видеоаналитика и Frigate').click()
        switch = p.get_by_role('switch', name='Интеграция Frigate')
        switch.wait_for()
        assert switch.get_attribute('aria-checked') == 'false'
        assert btn('Видео').get_attribute('aria-pressed') == 'true'
        assert not p.get_by_label('Адрес Frigate', exact=True).count()
        btn('2 кадр/с').click()
        p.get_by_role('checkbox', name='Подъезд', exact=True).check()
        p.get_by_role('checkbox', name='Ворота', exact=True).check()
        assert p.get_by_label('Количество камер').input_value() == '2'
        scroll_top()
        shot('AI')
        btn('Аналитика камеры Ворота').click()
        p.get_by_role('checkbox', name='Свои объекты и порог').check()
        p.locator('.va-rule').get_by_role('button', name='Автобусы').click()
        p.get_by_label('Уверенность для Ворота').fill('82')
        btn('Нарисовать зону').click()
        p.wait_for_function("document.querySelector('.zone-box img').naturalWidth > 0")
        zone = p.locator('.zone-box')
        pos = zone.bounding_box()
        for x, y in ((.13, .23), (.81, .21), (.89, .78), (.14, .87)):
            zone.click(position={'x': int(x * pos['width']), 'y': int(y * pos['height'])})
        btn('Готово').click()
        p.get_by_label('Название зоны 1').fill('Въезд')
        p.locator('.va-rule').evaluate("e => e.scrollIntoView({block:'center'})")
        p.wait_for_timeout(300)
        shot('Zones')
        assert not p.evaluate('document.documentElement.scrollWidth > innerWidth')
        btn('Проверить нагрузку').click()
        p.locator('.vi-ai-verdict').wait_for()
        assert not peer.rules
        assert not server.call('GET', '/api/frigate')[1]['settings']['enabled']
        switch.click()
        with p.expect_response(lambda r: r.url.endswith('/api/frigate') and r.request.method == 'PUT') as response:
            btn('Сохранить и включить').click()
        assert response.value.status == 200
        for _ in range(60):
            if len(peer.rules) == 2:
                break
            time.sleep(.1)
        assert len(peer.rules) == 2
        rules = {r['id']: r for r in peer.rules}
        assert rules[ids[0]]['fps'] == 2 and not rules[ids[0]]['zones']
        assert rules[ids[1]]['minScore'] == 82 and len(rules[ids[1]]['zones'][0]) == 4
        assert 'bus' in rules[ids[1]]['labels'] and 'bus' not in rules[ids[0]]['labels']
        assert ids[2] not in rules
        saved = server.call('GET','/api/frigate')[1]['settings']
        assert saved['rules'][ids[1]]['zones'][0]['name'] == 'Въезд'
        assert all(not c.get('zones') for c in server.call('GET','/api/state')[1]['cameras'])
        p.get_by_text('Анализ видео · 2 из 2', exact=False).wait_for()
        scroll_top()
        shot('Active')
        switch.click()
        p.get_by_text('Аналитика выключена', exact=True).wait_for()
        assert not server.call('GET','/api/frigate')[1]['settings']['enabled']
        btn('Снимки').click()
        p.get_by_label('Чувствительность движения', exact=True).wait_for()
        btn('Внешний').click()
        p.get_by_label('Адрес Frigate', exact=True).wait_for()
        btn('Видео').click()
        assert not p.get_by_label('Адрес Frigate', exact=True).count()
        assert not errors, errors
        ctx.close()
        browser.close()
        print('ok embedded Frigate controls', engine.name, width, flush=True)


if __name__ == '__main__':
    with sync_playwright() as pw:
        for engine, width in ((pw.webkit, 390), (pw.chromium, 360), (pw.chromium, 1440)):
            check_browser(engine, width)
