"""End-to-end permission checks on two mobile engines and two independent HLS sessions.

Run on the development Mac with Playwright, Chromium, WebKit and ffmpeg installed.
"""
from pathlib import Path
import secrets
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from srvtest import TestServer


def camera(server, name):
    payload = {'name': name, 'url': 'demo://test', 'force': True}
    return server.call('POST', '/api/cameras', payload)[1]['camera']['id']


def login(client, name, password):
    response = client.post('/api/login', data={'name': name, 'password': password})
    assert response.status == 200 and response.json().get('ok')


def viewer_page(browser, server, name, password, first, second):
    context = browser.new_context(base_url=server.base, viewport={'width': 390, 'height': 844},
                                  is_mobile=True, has_touch=True, color_scheme='dark', service_workers='block')
    login(context.request, name, password)
    page = context.new_page()
    errors = []
    calls = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('request', lambda request: calls.append(request.url))
    page.goto('/#cameras')
    page.locator('.dock .on').wait_for()
    assert 'Просмотр' in page.locator('.dock .on').inner_text()
    assert page.locator('.dock').get_by_text('Камеры', exact=True).count() == 0
    assert page.get_by_text('К камерам', exact=True).count() == 0
    if name == 'nobody':
        assert page.get_by_text('Обратись к администратору', exact=False).count() == 1
    else:
        with page.expect_request('**/api/archive/' + second + '/days'):
            page.goto('/#archive')
        assert not any('/api/archive/' + first in url for url in calls)
    assert not errors, errors
    context.close()
    print('ok', browser.browser_type.name, name)


def legacy_editor(browser, server, first):
    context = browser.new_context(base_url=server.base, viewport={'width': 390, 'height': 844},
                                  is_mobile=True, has_touch=True, color_scheme='dark', service_workers='block')
    login(context.request, 'admin', server.password)
    page = context.new_page()
    page.goto('/#settings')
    page.locator('[data-recorder="local"]').click()
    page.get_by_role('button', name='Пользователи и права', exact=True).tap()
    row = page.locator('.user-row').filter(has_text='legacy')
    row.get_by_role('button', name='Изменить').tap()
    assert row.locator('.perm-row').nth(0).locator('[aria-pressed=true]').count() == 0
    with page.expect_response('**/api/users/legacy') as response:
        row.get_by_role('button', name='Сохранить').tap()
    assert response.value.status == 200
    user = next(u for u in server.call('GET', '/api/users')[1]['users'] if u['name'] == 'legacy')
    assert user['perms'] == {first: ['view', 'archive']}
    context.close()
    print('ok legacy permissions survive editing')


def viewers(playwright, server, password):
    # Use a fresh camera: the previous browser sessions have their own idle timers.
    cid = camera(server, 'Test C')
    assert server.call('PUT', '/api/users/limited', {'perms': {cid: ['view']}})[0] == 200
    client = playwright.request.new_context(base_url=server.base)
    login(client, 'limited', password)
    path = '/api/cameras/' + cid + '/live'
    code, data = server.call('POST', path, {})
    assert code == 200
    assert client.post(path, data={}).status == 200
    assert client.get(data['url']).status == 200
    assert server.call('POST', path + '/stop', {})[0] == 200
    assert client.get(data['url']).status == 200
    assert client.post(path + '/stop', data={}).status == 200
    assert client.get(data['url']).status == 404
    client.dispose()
    print('ok two live sessions and shared HLS')


if __name__ == '__main__':
    with TestServer() as server, sync_playwright() as pw:
        first = camera(server, 'Test A')
        second = camera(server, 'Test B')
        password = secrets.token_urlsafe(16)
        for name, rights in [('nobody', {'perms': {}}), ('limited', {'perms': {first: ['view'], second: ['archive']}}),
                             ('legacy', {'cams': [first]})]:
            payload = {'name': name, 'password': password, 'role': 'viewer', **rights}
            assert server.call('POST', '/api/users', payload)[0] == 200
        for engine in [pw.chromium, pw.webkit]:
            browser = engine.launch(headless=True)
            for name in ['nobody', 'limited']:
                viewer_page(browser, server, name, password, first, second)
            if engine.name == 'chromium':
                legacy_editor(browser, server, first)
            browser.close()
        viewers(pw, server, password)
