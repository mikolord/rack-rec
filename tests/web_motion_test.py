"""Swipe the production feed with synthetic cameras and verify intermediate frames."""
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from srvtest import TestServer


def touch(page, kind, x, y=302, fingers=1):
    page.locator('.vf').evaluate("""(el,[type,x,y,n])=>{
        const target = el.querySelector('.vf-media') || el;
        const t = {identifier:7, target, clientX:x, clientY:y};
        const ev = new Event('touch'+type, {bubbles:true,cancelable:true});
        Object.defineProperty(ev,'touches',{value: type==='end'||type==='cancel' ? [] : Array(n).fill(t)});
        Object.defineProperty(ev,'changedTouches',{value:[t]});
        target.dispatchEvent(ev);
    }""", [kind, x, y, fingers])


def run(server, engine, width):
    browser = engine.launch()
    ctx = browser.new_context(base_url=server.base, viewport={'width': width, 'height': 844},
                              locale='ru-RU', has_touch=True, is_mobile=True, color_scheme='dark',
                              reduced_motion='no-preference', service_workers='block', device_scale_factor=1)
    assert ctx.request.post('/api/login', data={'name': 'admin', 'password': server.password}).ok
    page = ctx.new_page()
    errors, calls = [], []
    page.on('pageerror', lambda err: errors.append(str(err)))
    page.on('request', lambda r: calls.append(urlsplit(r.url).path))
    shots = os.environ.get('VIORA_MOTION_SHOTS')
    def snap(key):
        if shots:
            path = Path(shots)
            path.mkdir(exist_ok=True, parents=True)
            page.screenshot(path=path / f'{engine.name}-{width}-{key}.png')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'), key
    def title(text):
        expect(page.locator('.vf-rec-name b')).to_have_text(text)
    def settled():
        page.wait_for_function("""() => {
          const t = document.querySelector('.vf-track');
          return t && !t.style.transform && !t.getAnimations().length && !document.querySelector('.vf-adjacent');
        }""")
    def offset():
        return page.locator('.vf-track').evaluate("e => new DOMMatrix(getComputedStyle(e).transform).m41")
    def shift(a, b):
        touch(page, 'start', a)
        touch(page, 'move', b)
    try:
        page.goto('/')
        title('Основной объект')
        expect(page.locator('.vf-dots button')).to_have_count(4)
        page.get_by_role('button', name='Следующий регистратор').click()
        title('Загородный дом')
        settled()
        page.wait_for_timeout(140)
        snap('home')
        calls.clear()
        shift(318, 156)
        expect(page.locator('.vf-adjacent .vf-glance')).to_have_count(3)
        assert abs(offset() + 162) < 2
        assert page.locator('.vf-adjacent :is(video, img, a, button, input)').count() == 0
        assert page.locator('.vf-caption-next').inner_text().startswith('Офис')
        title('Загородный дом')
        snap('mid-swipe')
        touch(page, 'cancel', 156)
        settled()
        title('Загородный дом')
        assert offset() == 0
        # A finger moving mostly vertically should scroll, even when it later drifts sideways.
        touch(page, 'start', 304)
        touch(page, 'move', 288, 246)
        touch(page, 'end', 90, 260)
        settled()
        title('Загородный дом')
        shift(185, 153)
        touch(page, 'end', 153)
        settled()
        title('Загородный дом')
        shift(310, 208)
        touch(page, 'move', 184, fingers=2)
        touch(page, 'end', 100)
        settled()
        title('Загородный дом')
        shift(310, 190)
        touch(page, 'end', 163)
        title('Офис')
        settled()
        assert page.evaluate("localStorage.getItem('rr_mobile_recorder')") == 'demo:office'
        snap('office')
        shift(80, 197)
        assert offset() > 110
        touch(page, 'end', 212)
        title('Загородный дом')
        page.locator('.vf-dots button').last.click()
        title('Кофейня')
        settled()
        shift(310, 90)
        assert -55 < offset() < 0
        touch(page, 'end', 80)
        settled()
        title('Кофейня')
        snap('coffee')
        assert not any('/snapshot.jpg' in p or '/live/' in p or 'preview-' in p for p in calls), calls[-10:]
        if engine.name == 'chromium':
            # Real touch input also exercises CSS touch-action, pointer cancellation
            # and synthetic click suppression. Start the next swipe during settling.
            session = ctx.new_cdp_session(page)
            def swipe(a, b):
                def send(kind, x=None):
                    points = [] if x is None else [{'x': x, 'y': 312, 'id': 0}]
                    session.send('Input.dispatchTouchEvent', {'type': kind, 'touchPoints': points})
                send('touchStart', a)
                for i in range(1, 8):
                    send('touchMove', round(a + (b - a) * i / 7))
                send('touchEnd')
            for start, end, expected in ((46, 291, 'Загородный дом'), (302, 45, 'Кофейня')):
                swipe(start, end)
                page.wait_for_timeout(48)
                swipe(start, end)
                title(expected)
                settled()
                assert not page.locator('.vf-zoom,[role=dialog]').count()
            session.detach()
        # Check visible feedback before the release, then exercise the settings path.
        star = page.locator('.vf-star').first
        star.evaluate("b => b.dispatchEvent(new PointerEvent('pointerdown', {bubbles:true, isPrimary:true, button:0}))")
        assert star.evaluate("b => b.getAnimations().some(a=>a.effect.getKeyframes().some(k=>k.scale))")
        page.locator('.dock').get_by_text('Настройки', exact=True).click()
        expect(page.locator('main.dock-slide-left .settings')).to_be_visible()
        page.wait_for_timeout(400)
        snap('settings')
        page.locator('.vp-account').click()
        expect(page.locator('.set-pane .page-head h2')).to_have_text('Мой аккаунт Viora Hub')
        expect(page.get_by_text('Пароль Viora Hub', exact=True)).to_be_visible()
        assert page.locator('.vp-login-scope').get_by_text('viora.example.org', exact=True).is_visible()
        page.wait_for_timeout(420)
        snap('account')
        page.locator('.vr-back').click()
        expect(page.locator('.settings[data-navigation=back] .set-side')).to_be_visible()
        page.locator('[data-recorder=local]').click()
        expect(page.locator('.settings[data-navigation=forward] .vr-menu')).to_be_visible()
        page.wait_for_timeout(360)
        snap('recorder')
        page.locator('.vr-menu [data-section=connection]').click()
        assert page.get_by_text('Подключение и пароли камер', exact=True).is_visible()
        assert page.get_by_text('Мой пароль', exact=True).count() == 0
        page.locator('.vr-back').click()
        page.locator('.vr-menu [data-section=users]').click()
        expect(page.get_by_text('Управлять аккаунтами Hub', exact=True)).to_be_visible()
        assert page.get_by_text('Новый пользователь', exact=True).count() == 0
        page.get_by_text('Управлять аккаунтами Hub', exact=True).click()
        expect(page.get_by_text('Новый пользователь', exact=True)).to_be_visible()
        page.locator('.dock').get_by_text('Просмотр', exact=True).click()
        title('Кофейня')
        page.locator('.vf-rec-name').click()
        dialog = page.get_by_role('dialog', name='Выбрать регистратор')
        expect(dialog).to_be_visible()
        dialog.get_by_role('button', name='Закрыть').click()
        expect(dialog).to_have_count(0)
        assert not page.evaluate('document.body.style.position')
        page.emulate_media(reduced_motion='reduce')
        shift(70, 234)
        assert offset() == 0 and not page.locator('.vf-adjacent').count()
        touch(page, 'end', 253)
        title('Офис')
        assert not page.locator('.vf-track').evaluate('t => t.getAnimations().length')
        page.locator('.dock').get_by_text('Настройки', exact=True).click()
        page.locator('.vp-account').click()
        assert not page.locator('.set-pane').evaluate('el => el.getAnimations().length')
        assert not errors, errors[:2]
        print('ok  swipe, release, cancellation, scroll, scope, dialogs and reduced motion', engine.name, width, flush=True)
    finally:
        ctx.close()
        browser.close()


if __name__ == '__main__':
    with TestServer(env={'RR_DEMO_RECORDERS': '1', 'RR_HUB_ENABLED': '1',
                         'RR_PUBLIC_ORIGIN': 'https://viora.example.org'}) as server, sync_playwright() as pw:
        assert server.call('PUT', '/api/settings', {'name': 'Основной объект'})[0] == 200
        for label in ('Вход', 'Гараж'):
            assert server.call('POST', '/api/cameras', {'name': label, 'url': 'demo://test', 'force': True})[0] == 200
        for e, width in ((pw.webkit, 390), (pw.chromium, 360)):
            if os.environ.get('RR_UI_ENGINE', e.name) == e.name:
                run(server, e, width)
