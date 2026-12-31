"""Remote settings through a real Hub and a separate recorder."""
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tools')]
from hub_fixture import TestServer, add_camera, check, eventually, installation, join
from web_hub_ui_test import browser_context, button, confirm


def main():
    with installation() as hub, TestServer(env={'SSL_CERT_FILE': hub.gateway.ca}, password='recorder only') as site, sync_playwright() as pw:
        add_camera(site, 'Двор')
        sid = join(hub, site, 'Офис')
        browser = pw.chromium.launch(headless=True)
        ctx, page = browser_context(browser, hub, 390, secure=True)
        calls, errors = [], []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.on('request', lambda r: calls.append((r.method, urlsplit(r.url).path)))
        try:
            page.goto('/#settings')
            page.locator('[data-recorder="hub:' + sid + '"]').click()
            page.locator('[data-section="disk"]').click()
            page.get_by_text('Управление не разрешено на объекте.', exact=False).wait_for()
            assert not any(path.endswith('/admin') for _, path in calls)
            # The permission can be issued only on the recorder itself.
            recorder_ctx, recorder = browser_context(browser, site, 390)
            recorder.goto('/#settings')
            button(recorder, 'Viora Hub').click()
            manage = recorder.get_by_role('checkbox', name='Управление через Hub', exact=False)
            manage.wait_for()
            assert not manage.is_checked()
            recorder.get_by_role('checkbox', name='Все камеры', exact=False).uncheck()
            assert not manage.is_enabled()
            recorder.get_by_role('checkbox', name='Все камеры', exact=False).check()
            manage.check()
            button(recorder, 'Сохранить доступ').click()
            confirm(recorder, site)
            eventually(lambda: check(hub, 'hub/sites/' + sid).get('manage'))
            page.reload()
            page.locator('[data-recorder="hub:' + sid + '"]').click()
            calls.clear()
            page.locator('[data-section="disk"]').click()
            field = page.get_by_label('Хранить записи, дней')
            field.wait_for()
            previous = int(field.input_value())
            field.fill(str(previous + 1))
            button(page, 'Сохранить').click()
            confirm(page, hub)
            eventually(lambda: check(site, 'state')['settings']['keepDays'] == previous + 1)
            page.locator('.vr-back').click()
            page.locator('[data-section="ai"]').click()
            page.get_by_label('Чувствительность').wait_for()
            page.locator('.vr-back').click()
            page.locator('[data-section="users"]').click()
            page.get_by_label('Название объекта').wait_for()
            assert page.get_by_label('Название объекта').input_value() == 'Офис'
            assert page.get_by_text('Новый пользователь', exact=True).count() == 0
            manage.uncheck()
            button(recorder, 'Сохранить доступ').click()
            confirm(recorder, site)
            eventually(lambda: not check(hub, 'hub/sites/' + sid).get('manage'))
            recorder_ctx.close()
            assert not errors, errors
            assert not any(path in ('/api/settings', '/api/frigate') for _, path in calls)
            print('ok  remote settings: permission, isolated edit and sections', flush=True)
        finally:
            ctx.close()
            browser.close()


if __name__ == '__main__':
    main()
