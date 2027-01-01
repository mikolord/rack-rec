"""Recorder settings QA on a disposable TestServer and synthetic endpoints.

Run: VIORA_RECORDER_SHOTS="$TMPDIR/recorder-shots" python3 -B tests/web_recorders_test.py
No physical devices are contacted; documentation-only IPs identify the groups.
"""
import json
import os
from pathlib import Path
import sys
import tempfile

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from srvtest import TestServer


def import_group(server, host, title, count):
    code, preview = server.call('POST', '/api/nvr/channels/preview',
                                {'host': host, 'mode': 'dahua', 'count': count, 'rtspPort': 554})
    assert code == 200 and len(preview['channels']) == count, (code, preview)
    code, result = server.call('POST', '/api/nvr/channels/import',
                               {'preview': preview['preview'], 'channels': list(range(1, count + 1)), 'recorderName': title})
    assert code == 200 and result['count'] == count, (code, result)


def state(server):
    code, value = server.call('GET', '/api/state')
    assert code == 200 and value['authed']
    return value


def capture(page, shots, engine, name):
    page.screenshot(path=str(shots / f'recorders-{engine}-{name}.png'), full_page=True, animations='disabled')


def run(engine, shots):
    with TestServer() as server:
        import_group(server, '192.0.2.41', 'Домашний регистратор', 2)
        import_group(server, '192.0.2.42', 'Офисный регистратор', 1)
        code, result = server.call('POST', '/api/cameras', {'name': 'Прямая камера', 'url': 'demo://test', 'force': True})
        assert code == 200 and result.get('ok'), result
        before = state(server)
        by_name = {r['name']: r['id'] for r in before['recorders']}
        assert {'Домашний регистратор', 'Офисный регистратор', 'Viora'} <= set(by_name), by_name
        home_id, office_id = by_name['Домашний регистратор'], by_name['Офисный регистратор']
        original_members = {rid: {c['id'] for c in before['cameras'] if c['recorderId'] == rid}
                            for rid in (home_id, office_id, 'local')}
        assert list(map(len, original_members.values())) == [2, 1, 1]
        config_path = Path(server.data_dir) / 'config.json'
        others = original_members[office_id] | original_members['local']
        before_other_cameras = {c['id']: c for c in json.loads(config_path.read_text())['cameras'] if c['id'] in others}
        browser = engine.launch(headless=True)
        context = browser.new_context(base_url=server.base, viewport={'width': 390, 'height': 844}, is_mobile=True,
                                      has_touch=True, color_scheme='dark', service_workers='block', device_scale_factor=1)
        jar = next(h.cookiejar for h in server.op.handlers if hasattr(h, 'cookiejar'))
        cookie = next(iter(jar))
        context.add_cookies([{'name': cookie.name, 'value': cookie.value, 'url': server.base}])
        page = context.new_page()
        errors, writes = [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('request', lambda request: writes.append((request.method, urlsplit_path(request.url)))
                if request.method in ('POST', 'PUT', 'DELETE') else None)
        # Never start an actual RTSP or snapshot process during visual checks.
        page.route('**/api/cameras/*/live**', lambda route: route.fulfill(json={'ok': True, 'url': '/fake.m3u8'}))
        page.route('**/api/cameras/*/snapshot.jpg*', lambda route: route.fulfill(status=404))
        page.route('**/fake.m3u8', lambda route: route.fulfill(status=404))
        page.goto('/#settings')
        side = page.locator('.set-side')
        side.get_by_role('button', name='Мой аккаунт', exact=False).wait_for()
        assert side.get_by_text('Моё устройство', exact=True).is_visible()
        assert side.get_by_text('Мои регистраторы', exact=True).is_visible()
        assert side.get_by_text('Сервер Viora', exact=False).count() == 0
        assert side.get_by_role('button', name='Домашний регистратор', exact=False).is_visible()
        assert side.get_by_role('button', name='Офисный регистратор', exact=False).is_visible()
        assert side.get_by_text('Этот регистратор', exact=False).count() == 1
        capture(page, shots, engine.name, 'groups')

        side.get_by_role('button', name='Мой аккаунт', exact=False).click()
        pane = page.locator('.set-pane')
        pane.get_by_role('heading', name='Мой аккаунт Viora').wait_for()
        assert pane.get_by_role('heading', name='Пароль этого сервера').is_visible()
        assert pane.get_by_text('Пароли камер, отдельных регистраторов и других серверов не меняются.', exact=False).is_visible()
        assert pane.get_by_text('Логин на регистраторе').count() == 0
        capture(page, shots, engine.name, 'account')
        page.locator('.nav-back').click()
        side.get_by_role('button', name='Вид и оформление', exact=True).click()
        pane.get_by_role('heading', name='Вид и оформление').wait_for()
        assert pane.get_by_text('Эти настройки сохраняются только в этом браузере', exact=False).is_visible()
        assert pane.get_by_text('Логин на регистраторе').count() == 0
        device_before = state(server)
        pane.get_by_role('button', name='Лента', exact=True).click()
        assert page.evaluate("localStorage.getItem('rr_mobile_view')") == 'feed'
        device_after = state(server)
        assert device_before['settings'] == device_after['settings']
        capture(page, shots, engine.name, 'device')
        page.locator('.nav-back').click()
        side.locator('[data-recorder="local"]').click()
        assert pane.get_by_role('button', name='Система и обновления', exact=True).count() == 1
        pane.get_by_role('button', name='Система и обновления', exact=True).click()
        pane.get_by_role('heading', name='Система и обновления').wait_for()
        assert pane.locator('.vr-back').inner_text() == 'Viora'
        assert pane.get_by_label('Имя регистратора').is_visible()
        assert pane.get_by_text('Логин на регистраторе').count() == 0
        capture(page, shots, engine.name, 'server')
        page.locator('.vr-back').click()
        page.locator('.vr-back').click()

        side.get_by_role('button', name='Домашний регистратор', exact=False).click()
        pane.get_by_role('heading', name='Домашний регистратор', exact=True).wait_for()
        pane.locator('[data-section="cameras"]').click()
        assert pane.locator('.vp-members button').count() == 2
        page.locator('.vr-back').click()
        pane.locator('[data-section="connection"]').click()
        assert pane.get_by_text('Подключение регистратора', exact=True).is_visible()
        assert pane.get_by_label('Название в Viora').input_value() == 'Домашний регистратор'
        pane.get_by_label('Название в Viora').fill('Дом после переименования')
        with page.expect_response(lambda response: response.request.method == 'PUT' and '/api/recorders/' + home_id in response.url) as reply:
            pane.get_by_role('button', name='Сохранить название').click()
        assert reply.value.status == 200
        page.get_by_text('Название сохранено', exact=True).wait_for()
        renamed = state(server)
        now = {r['id']: r['name'] for r in renamed['recorders']}
        assert now[home_id] == 'Дом после переименования'
        assert now[office_id] == 'Офисный регистратор' and now['local'] == 'Viora'
        assert all({c['id'] for c in renamed['cameras'] if c['recorderId'] == rid} == ids for rid, ids in original_members.items())
        after_other_cameras = {c['id']: c for c in json.loads(config_path.read_text())['cameras'] if c['id'] in others}
        assert before_other_cameras == after_other_cameras
        capture(page, shots, engine.name, 'renamed')
        page.locator('.nav-back').click()
        page.locator('.vr-back').click()
        side.locator('[data-recorder="local"]').click()
        pane.get_by_role('heading', name='Viora', exact=True).wait_for()
        pane.locator('[data-section="connection"]').click()
        assert pane.get_by_text('Прямое подключение', exact=True).is_visible()
        assert pane.get_by_role('button', name='Мой пароль', exact=True).count() == 0
        page.locator('.vr-back').click()
        pane.locator('[data-section="cameras"]').click()
        assert pane.get_by_text('Прямая камера', exact=True).is_visible()
        assert pane.get_by_text('Логин на регистраторе').count() == 0
        capture(page, shots, engine.name, 'direct')
        page.locator('.vr-back').click()
        page.locator('.vr-back').click()

        # Import uses only a generated Dahua template; no network discovery/probing.
        side.get_by_role('button', name='Добавить регистратор').click()
        page.get_by_role('button', name='Регистратор в локальной сети', exact=False).click()
        dialog = page.get_by_role('dialog', name='Каналы регистратора')
        dialog.get_by_label('Название регистратора').fill('Складской регистратор')
        dialog.get_by_label('IP регистратора').fill('192.0.2.43')
        dialog.get_by_text('ONVIF — получить каналы', exact=True).click()
        page.get_by_role('option', name='Dahua — шаблон', exact=False).click()
        dialog.get_by_label('Число каналов').fill('2')
        capture(page, shots, engine.name, 'import-form')
        dialog.get_by_role('button', name='Показать каналы').click()
        dialog.get_by_role('button', name='Добавить выбранные: 2').wait_for()
        dialog.get_by_role('button', name='Добавить выбранные: 2').scroll_into_view_if_needed()
        capture(page, shots, engine.name, 'import-preview')
        dialog.get_by_role('button', name='Добавить выбранные: 2').click()
        dialog.wait_for(state='detached')
        side.get_by_role('button', name='Складской регистратор', exact=False).wait_for()
        imported = state(server)
        added = next(r for r in imported['recorders'] if r['name'] == 'Складской регистратор')
        assert sum(c['recorderId'] == added['id'] for c in imported['cameras']) == 2
        assert next(r['name'] for r in imported['recorders'] if r['id'] == office_id) == 'Офисный регистратор'
        capture(page, shots, engine.name, 'imported')

        # The feed gear must open this recorder, not the previously selected local group.
        page.evaluate("id => { localStorage.setItem('rr_mobile_view','tiles'); localStorage.setItem('rr_mobile_recorder', id); localStorage.setItem('rr_demo_recorders','0'); }", office_id)
        page.goto('/#live')
        page.locator('.vf-rec-name b').wait_for()
        assert page.locator('.vf-rec-name b').inner_text() == 'Офисный регистратор'
        page.get_by_role('button', name='Настройки регистратора', exact=True).click()
        page.locator('.set-pane').get_by_role('heading', name='Офисный регистратор', exact=True).wait_for()
        assert page.evaluate("localStorage.getItem('rr_set_recorder')") == office_id
        pane.locator('[data-section="cameras"]').click()
        assert page.locator('.set-pane .vp-members button').count() == 1
        capture(page, shots, engine.name, 'feed-gear')
        assert not errors, errors
        assert not any('/discover/start' in path for _, path in writes), writes
        context.close()
        desktop = browser.new_context(base_url=server.base, viewport={'width': 1440, 'height': 900}, color_scheme='dark', service_workers='block')
        desktop.add_cookies([{'name': cookie.name, 'value': cookie.value, 'url': server.base}])
        wide = desktop.new_page()
        wide.on('pageerror', lambda error: errors.append(str(error)))
        wide.goto('/#settings')
        wide_side = wide.locator('.set-side')
        wide_side.get_by_role('button', name='Дом после переименования', exact=False).click()
        wide_pane = wide.locator('.set-pane')
        wide_pane.get_by_role('heading', name='Дом после переименования').wait_for()
        wide_pane.locator('[data-section="cameras"]').click()
        assert wide_pane.locator('.vp-members button').count() == 2
        wide_side.get_by_role('button', name='Офисный регистратор', exact=False).click()
        wide_pane.get_by_role('heading', name='Офисный регистратор').wait_for()
        wide_pane.locator('[data-section="cameras"]').click()
        assert wide_pane.locator('.vp-members button').count() == 1
        assert wide.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
        capture(wide, shots, engine.name, 'desktop')
        assert not errors, errors
        desktop.close()
        browser.close()
        print('ok recorder settings', engine.name)


def urlsplit_path(url):
    from urllib.parse import urlsplit
    return urlsplit(url).path


if __name__ == '__main__':
    temporary = None
    if os.environ.get('VIORA_RECORDER_SHOTS'):
        shots = Path(os.environ['VIORA_RECORDER_SHOTS'])
        shots.mkdir(parents=True, exist_ok=True)
    else:
        temporary = tempfile.TemporaryDirectory(prefix='viora-recorder-shots-')
        shots = Path(temporary.name)
    try:
        with sync_playwright() as pw:
            run(pw.chromium, shots)
            run(pw.webkit, shots)
    finally:
        if temporary:
            temporary.cleanup()
