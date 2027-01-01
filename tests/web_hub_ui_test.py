"""Mobile and desktop browsers, two real recorders behind a private test HTTPS Hub."""
import os
from pathlib import Path
import sys
import socketserver
import threading
import time
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tools')]
from nvr_stream_test import Playback, pattern
from hub_fixture import TestServer, add_camera, check, edit, eventually, installation, join, recording

SHOTS = os.environ.get('VIORA_HUB_SHOTS')
FIRST, SECOND = 'Загородный дом', 'Офис'
CAMERAS = ['Главный вход', 'Парковка', 'Ворота', 'Задний двор']


def button(node, name):
    return node.get_by_role('button', name=name, exact=True)


def browser_context(browser, server, width, secure=False):
    base = server.gateway.origin if secure else server.base
    ctx = browser.new_context(base_url=base, viewport={'width': width, 'height': 844 if width < 600 else 900},
                              color_scheme='dark', has_touch=width < 600, is_mobile=width < 600,
                              ignore_https_errors=secure, service_workers='block', locale='ru-RU')
    assert ctx.request.post('/api/login', data={'name': 'admin', 'password': server.password}).ok
    page = ctx.new_page()
    page.set_default_timeout(12000)
    return ctx, page


def confirm(page, server):
    dialog = page.get_by_role('dialog', name='Подтверждение')
    dialog.locator('input[type="password"]').fill(server.password)
    button(dialog, 'Подтвердить').click()
    dialog.wait_for(state='hidden')


def settings(page):
    page.goto('/#settings')
    button(page, 'Viora Hub').click()
    button(page, 'Мой Hub').wait_for()


def enroll(browser, hub, site):
    """Read the real one-use code from one isolated browser, use it in another."""
    center, a = browser_context(browser, hub, 390, secure=True)
    obj, b = browser_context(browser, site, 390)
    try:
        settings(a)
        a.locator('.vh-settings form input').first.fill(FIRST)
        button(a, 'Создать код').click()
        confirm(a, hub)
        pair = a.locator('.vh-issued code').inner_text()
        assert len(pair) == 29
        settings(b)
        button(b, 'Подключить этот объект').click()
        b.get_by_label('Адрес Hub').fill(hub.gateway.origin)
        b.get_by_label('Код подключения').fill(pair)
        b.locator('.vh-rights input').first.check()
        b.locator('.vh-rights input').last.check()
        button(b, 'Подключить').click()
        confirm(b, site)
        button(b, 'Отключить от Hub').wait_for()
        a.locator('.vh-issued').wait_for(state='detached')
        a.locator('.vh-settings .vh-rows button').filter(has_text=FIRST).wait_for()
        assert not a.evaluate('(code) => JSON.stringify(localStorage).includes(code)', pair)
        assert not b.evaluate('(code) => JSON.stringify(localStorage).includes(code)', pair)
    finally:
        center.close()
        obj.close()


def run(browser, hub, width, name, sid, cid):
    ctx, page = browser_context(browser, hub, width, secure=True)
    errors, local_mix, foreign, media_calls = [], [], [], []
    selected = False
    page.on('pageerror', lambda e: errors.append(str(e)[:120]))

    def observe(request):
        url = urlsplit(request.url)
        path = url.path
        if url.scheme in ('http', 'https') and url.hostname != '127.0.0.1':
            foreign.append(url.hostname)
        if selected and path.startswith(('/api/archive/', '/rec/', '/api/events/')):
            local_mix.append(path)
        if path.startswith('/api/hub/sites/'):
            media_calls.append((request.method, path))
    page.on('request', observe)

    def shot(label):
        page.wait_for_timeout(420)
        if not page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'):
            print('overflow', label, page.evaluate('''() => [innerWidth, document.documentElement.scrollWidth,
                [...document.querySelectorAll("body *")].filter(x => x.getBoundingClientRect().right > innerWidth+1)
                .slice(0,8).map(x=>[x.tagName,x.className.baseVal || x.className,x.getBoundingClientRect().right])]'''), flush=True)
            raise AssertionError(label)
        if SHOTS:
            dest = Path(SHOTS)
            dest.mkdir(exist_ok=True, parents=True)
            page.screenshot(path=dest / f'{name}-{width}-{label}.png', animations='disabled')

    try:
        page.goto('/#live')
        page.locator('.hub-switch-button').click()
        page.get_by_placeholder('Поиск объектов').fill('загород')
        assert page.locator('.hub-menu button').count() == 1
        page.get_by_placeholder('Поиск объектов').fill('')
        shot('objects')
        page.locator('.hub-menu button').filter(has_text=FIRST).click()
        page.locator('.hub-camera').first.wait_for()
        selected = True
        assert page.locator('.hub-camera').count() == len(CAMERAS)
        page.wait_for_function("""() => [...document.querySelectorAll('.hub-camera img')].filter(i => i.naturalWidth > 0).length === 4""")
        shot('grid')
        page.locator('.hub-camera').filter(has_text=CAMERAS[0]).click()
        page.locator('.vh-large video').wait_for()
        page.wait_for_function("""() => {let v=document.querySelector('.vh-large video'); return v && v.videoWidth && v.currentTime > .1;}""", timeout=25000)
        shot('live')
        button(page, 'Архив').first.click()
        page.get_by_label('День архива').wait_for()
        page.locator('.vh-fragments button').first.click()
        page.wait_for_function("""() => {let v=document.querySelector('.vh-archive video'); return v && v.videoWidth && v.currentTime > .1;}""", timeout=18000)
        page.evaluate('window.scrollTo(0,0)')
        shot('archive')
        assert page.locator('.vh-archive video').evaluate('v=>v.currentSrc').startswith(
            hub.gateway.origin + '/api/hub/sites/' + sid + '/archive/' + cid + '/')
        assert page.get_by_role('slider', name='Время записи').count() == 1
        button(page, 'События').first.click()
        page.locator('.hub-site .vh-empty, .hub-site .vh-rows').first.wait_for()
        page.locator('.hub-switch-button').click()
        page.locator('.hub-menu button').filter(has_text=SECOND).click()
        page.locator('.hub-camera').filter(has_text='Ресепшен').wait_for()
        assert page.locator('.hub-camera').count() == 1 and not page.locator('.hub-site video').count()
        if width < 600:
            # Exercise both the live board and the header, never the player/timeline.
            def swipe(dx, board=False):
                el = page.locator('.hub-camera').first if board else page.locator('.hub-switch-button')
                moved = el.evaluate('''(el, dx) => {
                    const send = (name, points, change) => {
                      const ev = new Event(name, {bubbles:true});
                      Object.assign(ev, {touches: points, changedTouches: change});
                      el.dispatchEvent(ev);
                    };
                    send('touchstart', [{clientX:150,clientY:100}], []);
                    send('touchmove', [{clientX:150+dx*.6,clientY:101}], []);
                    const part = el.closest('.hub-site') || el.querySelector('span');
                    const motion = part.style.transform;
                    send('touchend', [], [{clientX:150+dx,clientY:102}]);
                    return motion;
                }''', dx)
                assert 'translateX(' in moved
            names = [s['name'] for s in check(hub, 'state')['hub']['sites']]
            dx = 95 if names.index(SECOND) > names.index(FIRST) else -95
            swipe(dx)
            page.locator('.hub-camera').filter(has_text=CAMERAS[0]).wait_for()
            swipe(-dx, board=True)
            page.locator('.hub-camera').filter(has_text='Ресепшен').wait_for()
        page.locator('.hub-switch-button').click()
        selected = False
        page.locator('.hub-menu button').filter(has_text='Этот сервер').click()
        page.locator('.hub-site').wait_for(state='detached')
        settings(page)
        page.locator('.vh-settings .vh-rows button').filter(has_text=FIRST).wait_for()
        shot('settings')
        page.locator('.vh-settings .vh-rows button').filter(has_text=FIRST).click()
        page.locator('.vh-site-editor').wait_for()
        shot('access')
        assert not local_mix and not foreign and not errors, (local_mix, foreign, errors)
        assert any(p.endswith('/live/stop') for _, p in media_calls)
        assert any('/events/' in p for _, p in media_calls)
        print('ok  Hub TLS, object switch, live video, archive, access settings', name, width, flush=True)
    finally:
        ctx.close()


def nvr_playback(browser, hub, name):
    """No local recording. Read H.264 via the real Hub, remote Viora and the RTSP fixture."""
    with socketserver.ThreadingTCPServer(('127.0.0.1', 0), Playback) as mock, \
            TestServer(env={'SSL_CERT_FILE': hub.gateway.ca}) as site:
        mock.nals, mock.seen = pattern(), set()
        mock.expected = ['/cam/playback?channel=2&subtype=0&starttime=2026_01_02_03_04_05&endtime=2026_01_02_03_04_07']
        threading.Thread(target=mock.serve_forever, daemon=True).start()
        ctx = None
        try:
            preview = check(site, 'nvr/channels/preview', dict(host='127.0.0.1', mode='dahua',
                            rtspPort=mock.server_address[1], count=2))
            check(site, 'nvr/channels/import', dict(preview=preview['preview'], channels=[2]))
            sid = join(hub, site, 'Регистратор')
            ctx, page = browser_context(browser, hub, 390 if name == 'webkit' else 1440, secure=True)
            page.goto('/#live')
            page.locator('.hub-switch-button').click()
            page.locator('.hub-menu button').filter(has_text='Регистратор').click()
            page.locator('.hub-camera').first.wait_for()
            button(page, 'Архив').first.click()
            button(page, 'Архив регистратора').click()
            dialog = page.get_by_role('dialog', name='Архив регистратора')
            dialog.get_by_label('Начало').fill('2026-01-02T03:04:05')
            dialog.get_by_label('Длительность, секунд').fill('2')
            button(dialog, 'Получить видео').click()
            clip = dialog.locator('video')
            clip.wait_for(timeout=20000)
            path = urlsplit(clip.evaluate('v=>v.src')).path
            assert path.startswith('/api/hub/sites/' + sid + '/archive/')
            # A different session of the same administrator cannot fetch this clip.
            check(hub, path, status=404, raw=True)
            clip.evaluate('v=>{v.muted=true;v.play().catch(()=>{});}')
            page.wait_for_function("""() => [...document.querySelectorAll('video')].some(v=>v.videoWidth===320 && v.currentTime>0)""", timeout=15000)
            assert mock.seen == {'/cam/playback'}
            with page.expect_response(lambda r: r.request.method == 'DELETE' and urlsplit(r.url).path == path[:-6]) as delete:
                button(dialog, 'Закрыть').click()
            assert delete.value.ok and ctx.request.get(path).status == 404
            edit(site, 'disconnect')
            print('ok  real remote recorder clip with no local recording, separate session and cleanup', name, flush=True)
        finally:
            if ctx:
                ctx.close()
            mock.shutdown()


def main():
    with installation() as hub, TestServer(env={'SSL_CERT_FILE': hub.gateway.ca}) as site, \
            TestServer(env={'SSL_CERT_FILE': hub.gateway.ca}) as second, sync_playwright() as pw:
        add_camera(hub, 'Локальная камера')
        ids = [add_camera(site, name) for name in CAMERAS]
        recording(site, ids[0], seconds=8)
        add_camera(second, 'Ресепшен')
        check(hub, 'users', dict(name='operator', role='viewer', password='isolated-viewer', cams=[]))
        for engine in (pw.chromium, pw.webkit):
            if os.environ.get('RR_UI_ENGINE', engine.name) != engine.name:
                continue
            browser = engine.launch(headless=True)
            if not check(hub, 'state')['hub']['sites']:
                enroll(browser, hub, site)
                join(hub, second, SECOND, archive=False)
            sid = next(s['id'] for s in check(hub, 'state')['hub']['sites'] if s['name'] == FIRST)
            for width in (390, 1440):
                run(browser, hub, width, engine.name, sid, ids[0])
            nvr_playback(browser, hub, engine.name)
            browser.close()


if __name__ == '__main__':
    main()
