"""Account scope for both roles on a real Hub and its connected server."""
import os
from pathlib import Path
import sys
import secrets

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from hub_fixture import TestServer, check, installation, join


def verify(browser, server, name, password, hub):
    origin = server.gateway.origin if hub else server.base
    context = browser.new_context(base_url=origin, ignore_https_errors=True,
                                  viewport={'width': 390, 'height': 844}, service_workers='block')
    try:
        assert context.request.post('/api/login', data={'name': name, 'password': password}).ok
        state = context.request.get('/api/state').json()
        assert state['hub']['enabled'] is hub
        page = context.new_page()
        page.goto('/#settings')
        title = 'Мой аккаунт Viora Hub' if hub else 'Мой аккаунт Viora'
        page.locator('.set-side').get_by_role('button', name=title, exact=False).click()
        pane = page.locator('.set-pane')
        pane.get_by_role('heading', name=title, exact=True).wait_for()
        assert pane.get_by_text(name, exact=True).is_visible()
        assert pane.get_by_text('Администратор' if name == 'admin' else 'Зритель', exact=True).is_visible()
        assert pane.get_by_text('Пароли камер, отдельных регистраторов и других серверов не меняются.', exact=False).is_visible()
        assert pane.get_by_text('Вход в Viora Hub' if hub else 'Вход на этот сервер Viora', exact=True).is_visible()
        assert pane.get_by_text('Пароль Viora Hub' if hub else 'Пароль этого сервера', exact=True).is_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
        if hub and name == 'admin':
            page.locator('.vr-back').click()
            page.locator('[data-recorder=local]').click()
            page.locator('.vr-menu [data-section=users]').click()
            page.get_by_text('Управлять аккаунтами Hub', exact=True).wait_for()
            row = page.locator('.user-row').filter(has_text='viewer')
            row.get_by_role('button', name='Изменить').click()
            assert row.locator('.perm-list').is_visible()
            assert not row.locator('input[type=password]').count()
            assert not row.get_by_text('Удалить', exact=True).count()
            with page.expect_request(lambda r: r.url.endswith('/api/users/viewer') and r.method == 'PUT') as request:
                row.get_by_role('button', name='Сохранить').click()
            assert set(request.value.post_data_json) == {'perms'}
            page.get_by_text('Управлять аккаунтами Hub', exact=True).click()
            page.get_by_text('Новый пользователь', exact=True).wait_for()
            page.locator('.user-row').filter(has_text='admin').get_by_role('button', name='Изменить').click()
            assert not page.locator('.user-row .user-edit input[type=password]').count()
            page.locator('.vr-back').click()
            page.get_by_text('Управлять аккаунтами Hub', exact=True).wait_for()
            assert page.locator('.settings').get_attribute('data-navigation') == 'back'
    finally:
        context.close()


def change_hub_password(browser, hub, site, current, local):
    # Both servers deliberately have a viewer with the same name.
    origin = hub.gateway.origin
    owner = browser.new_context(base_url=origin, ignore_https_errors=True, service_workers='block',
                                viewport={'width': 390, 'height': 844})
    second = browser.new_context(base_url=origin, ignore_https_errors=True)
    try:
        for ctx in (owner, second):
            assert ctx.request.post('/api/login', data={'name': 'viewer', 'password': current}).ok
        page = owner.new_page()
        page.goto('/#settings')
        page.locator('.vp-account').click()
        inputs = page.locator('.set-pane .panel[data-private] input[type=password]')
        new = secrets.token_urlsafe(22)
        for i, value in enumerate((current, new, new)):
            inputs.nth(i).fill(value)
        with page.expect_response(lambda r: r.url == origin + '/api/password') as saved:
            page.get_by_role('button', name='Сменить пароль', exact=True).click()
        assert saved.value.ok
        assert owner.request.get('/api/state').json()['authed'] is True
        assert second.request.get('/api/state').json()['authed'] is False
        assert second.request.post('/api/login', data={'name': 'viewer', 'password': new}).ok
        assert site.call('POST', '/api/login', {'name': 'viewer', 'password': local}, anon=True)[0] == 200
        assert site.call('POST', '/api/login', {'name': 'viewer', 'password': new}, anon=True)[0] == 401
        return new
    finally:
        owner.close()
        second.close()


def main():
    password = secrets.token_urlsafe(18)
    with installation() as hub, TestServer(env={'SSL_CERT_FILE': hub.gateway.ca}) as site, sync_playwright() as pw:
        for server in (hub, site):
            check(server, 'users', dict(name='viewer', password=password, role='viewer', cams=[]))
        join(hub, site, 'Тестовый объект')
        hub_password = password
        for engine in (pw.chromium, pw.webkit):
            if os.environ.get('RR_UI_ENGINE', engine.name) != engine.name:
                continue
            browser = engine.launch(headless=True)
            try:
                for server, is_hub in ((hub, True), (site, False)):
                    verify(browser, server, 'admin', server.password, is_hub)
                    verify(browser, server, 'viewer', hub_password if is_hub else password, is_hub)
                hub_password = change_hub_password(browser, hub, site, hub_password, password)
            finally:
                browser.close()
            print('ok account scope', engine.name, flush=True)


if __name__ == '__main__':
    main()
