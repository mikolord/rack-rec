"""Phone PWA visual and behaviour checks with isolated demo cameras."""
import os
from pathlib import Path
import sys
import tempfile

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from srvtest import TestServer

SHOTS_TMP = None if os.environ.get('VIORA_TEST_SHOTS') else tempfile.TemporaryDirectory(prefix='viora-shots-')
OUT = Path(os.environ.get('VIORA_TEST_SHOTS') or SHOTS_TMP.name)
PHASE = os.environ.get('VIORA_PHASE', 'after')


def run(engine, server, width, height, mobile):
    browser = engine.launch(headless=True)
    context = browser.new_context(viewport={'width': width, 'height': height}, is_mobile=mobile, has_touch=mobile,
                                  color_scheme='dark', service_workers='block', device_scale_factor=1)
    jar = next(h.cookiejar for h in server.op.handlers if hasattr(h, 'cookiejar'))
    cookie = next(iter(jar))
    context.add_cookies([{'name': cookie.name, 'value': cookie.value, 'url': server.base}])
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(server.base + '/#live')
    page.locator('.nvr-cell').first.wait_for()
    page.wait_for_timeout(3000)
    device = f'{engine.name}-{width}x{height}'
    page.screenshot(path=str(OUT / f'{PHASE}-{device}-aurora.png'), full_page=True, animations='disabled')
    assert page.locator('html').get_attribute('data-look') == 'aurora'
    assert page.locator('main select, .nvr-view-controls, .rr-install').count() == 0
    if not mobile:
        assert page.locator('.vd-open-channel').count() == 4
        assert page.locator('.vd-grids button').count() == 4
        assert page.evaluate('document.documentElement.scrollHeight <= innerHeight + 2'), device
        page.locator('.vd-star').first.click()
        page.reload()
        page.locator('.vd-open-channel').first.wait_for()
        assert page.locator('.vd-star').first.get_attribute('aria-pressed') == 'true'
        assert page.evaluate('document.documentElement.scrollHeight <= innerHeight + 2'), device
        page.locator('.vd-open-channel').nth(1).click()
        assert page.locator('.vd-open-channel').nth(1).get_attribute('aria-pressed') == 'true'
        page.locator('.vd-open-channel').nth(1).dblclick()
        page.locator('.nvr-wall.one').wait_for()
        page.get_by_role('button', name='4 камеры', exact=True).click()
        page.locator('.nvr-wall.one').wait_for(state='detached')
        assert page.locator('.vd-scrub').is_visible()
        assert page.locator('.vd-actions').is_visible()
        assert page.locator('.vd-actions').bounding_box()['y'] < height
    else:
        assert page.locator('.vd-side, .vd-actions, .vd-scrub').count() == 0
        assert page.locator('.nvr-foot button span').all_text_contents() == ['Стоп', 'Архив', 'Ещё']
        page.locator('.nvr-foot button').last.tap()
        page.locator('.nvr-full .nvr-acts').wait_for()
        page.screenshot(path=str(OUT / f'{PHASE}-{device}-more.png'), animations='disabled')
        page.locator('.nvr-full .nvr-back').tap()
        page.locator('.nvr-full').wait_for(state='detached')
        page.locator('.ph-more').tap()
        page.locator('.pop.phone').wait_for()
        page.get_by_role('menuitem', name='Настроить окна').wait_for()
        page.locator('.pop-cancel').tap()
        page.locator('.pop.phone').wait_for(state='detached')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    if mobile:
        dock = page.locator('.dock')
        assert dock.is_visible()
        for button in dock.locator('button').all():
            rect = button.bounding_box()
            assert rect and rect['width'] >= 44 and rect['height'] >= 44, (device, rect)
    if PHASE == 'after' and mobile:
        context.set_offline(True)
        page.locator('.rr-offline').get_by_text('Нет связи с регистратором', exact=True).wait_for()
        context.set_offline(False)
        page.locator('.rr-offline').wait_for(state='detached')
        page.evaluate("Object.defineProperty(document, 'hidden', {configurable:true, value:true}); document.dispatchEvent(new Event('visibilitychange'))")
        page.wait_for_function("document.querySelectorAll('.nvr-cell video').length === 0")
        page.evaluate("Object.defineProperty(document, 'hidden', {configurable:true, value:false}); document.dispatchEvent(new Event('visibilitychange'))")
        page.wait_for_function("document.querySelectorAll('.nvr-cell video').length > 0")
    assert not errors, errors
    context.close()
    browser.close()
    print('ok', PHASE, device)


def installation(engine, server):
    browser = engine.launch(headless=True)
    context = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, service_workers='block', color_scheme='dark',
                                  user_agent='Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Version/17.0 Mobile/15E148 Safari/604.1')
    jar = next(h.cookiejar for h in server.op.handlers if hasattr(h, 'cookiejar'))
    cookie = next(iter(jar))
    context.add_cookies([{'name': cookie.name, 'value': cookie.value, 'url': server.base}])
    page = context.new_page()
    page.goto(server.base + '/#live')
    page.locator('.nvr-card').wait_for()
    assert page.locator('.rr-install').count() == 0
    page.locator('.dock').get_by_role('button', name='Настройки').tap()
    page.get_by_role('button', name='Вид и оформление', exact=True).tap()
    page.get_by_role('button', name='Как добавить').wait_for()
    page.wait_for_timeout(3000)
    page.screenshot(path=str(OUT / 'after-iphone-install.png'), full_page=True, animations='disabled')
    page.get_by_role('button', name='Как добавить').click()
    page.get_by_role('dialog', name='Добавить Viora на экран «Домой»').get_by_text('Safari', exact=False).wait_for()
    page.get_by_role('button', name='Понятно').click()
    page.get_by_role('button', name='Скрыть подсказку установки').click()
    page.reload()
    page.get_by_role('button', name='Вид и оформление', exact=True).tap()
    page.get_by_role('heading', name='Вид и оформление', exact=True).wait_for()
    assert page.get_by_role('button', name='Как добавить').count() == 0
    context.close()
    browser.close()
    print('ok iphone installation help and dismissal')


if __name__ == '__main__':
    OUT.mkdir(parents=True, exist_ok=True)
    with TestServer() as server, sync_playwright() as playwright:
        for n in range(1, 5):
            assert server.call('POST', '/api/cameras', {'name': f'Демо {n}', 'url': 'demo://test'})[0] == 200
        for engine in [playwright.webkit, playwright.chromium]:
            for width, height in [(390, 844), (360, 800)]:
                run(engine, server, width, height, True)
            run(engine, server, 1440, 900, False)
            run(engine, server, 1366, 768, False)
        if PHASE == 'after':
            installation(playwright.webkit, server)
