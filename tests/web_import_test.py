"""Import only selected synthetic NVR channels in desktop and mobile browsers."""
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from srvtest import TestServer


def run(engine, mobile):
    with TestServer() as server:
        browser = engine.launch(headless=True)
        context = browser.new_context(viewport={'width': 390 if mobile else 1440, 'height': 844 if mobile else 900},
                                      is_mobile=mobile, has_touch=mobile, color_scheme='dark', service_workers='block')
        jar = next(h.cookiejar for h in server.op.handlers if hasattr(h, 'cookiejar'))
        cookie = next(iter(jar))
        context.add_cookies([{'name': cookie.name, 'value': cookie.value, 'url': server.base}])
        page = context.new_page()
        errors, requests = [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('request', lambda request: requests.append(request.url) if '/api/nvr/channels/' in request.url else None)
        page.goto(server.base + '/#cameras')
        page.get_by_role('button', name='Каналы регистратора').click()
        dialog = page.get_by_role('dialog', name='Каналы регистратора')
        dialog.get_by_label('IP регистратора').fill('192.0.2.41')
        for mode in ('Tiandy', 'XMEye', 'Dahua'):
            dialog.locator('button[aria-haspopup=listbox]').first.click()
            page.get_by_role('option', name=mode).click()
            assert dialog.get_by_label('Порт RTSP').input_value() == '554'
        dialog.get_by_label('Порт RTSP').fill('8554')
        dialog.get_by_label('Число каналов').fill('3')
        assert not requests
        dialog.get_by_role('button', name='Показать каналы').click()
        dialog.get_by_role('button',name='Снять выбор').click()
        assert dialog.get_by_role('button',name='Добавить выбранные: 0').is_disabled()
        dialog.get_by_role('button',name='Выбрать все').click()
        dialog.get_by_label('Канал 2').uncheck()
        dialog.get_by_role('button', name='Добавить выбранные: 2').click()
        dialog.wait_for(state='detached')
        added = page.get_by_role('region', name='Подключённые камеры')
        for label in ('Канал 1', 'Канал 3'):
            added.get_by_text(label, exact=True).wait_for()
            if not mobile:
                page.locator('.vd-channels').get_by_text(label, exact=True).wait_for()
        assert page.get_by_text('Канал 2', exact=True).count() == 0
        assert len(requests) == 2
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
        assert not errors, errors
        context.close()
        browser.close()
        print('ok', engine.name, 'mobile' if mobile else 'desktop')


if __name__ == '__main__':
    with sync_playwright() as playwright:
        run(playwright.chromium, False)
        run(playwright.webkit, True)
