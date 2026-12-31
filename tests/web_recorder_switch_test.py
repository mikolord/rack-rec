"""Exercise the actual production UI with synthetic cameras and the admin demo flag."""
from pathlib import Path
import os
import sys
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from srvtest import TestServer

DEST = os.environ.get('VIORA_SWITCH_SHOTS')
NAMES = ['Центральный вход', 'Парковка', 'Ворота', 'Сад', 'Терраса', 'Гараж']
HOME = 'Основной объект'


def run(engine, server, width):
    mobile = width < 900
    browser = engine.launch()
    context = browser.new_context(base_url=server.base, viewport={'width': width, 'height': 844 if mobile else 900},
                                  color_scheme='dark', has_touch=mobile, is_mobile=mobile,
                                  locale='ru-RU', service_workers='block', device_scale_factor=1)
    assert context.request.post('/api/login', data={'name': 'admin', 'password': server.password}).ok
    page = context.new_page()
    page.set_default_timeout(10000)
    errors, requests = [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('request', lambda r: requests.append((r.method, urlsplit(r.url).path)))
    def snap(key):
        if DEST:
            folder = Path(DEST)
            folder.mkdir(parents=True, exist_ok=True)
            page.wait_for_timeout(1000 if key == 'choose' else 450)
            page.screenshot(path=str(folder / f'{engine.name}-{width}-{key}.png'), animations='disabled')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), (key, width)
        assert not errors, errors
    def back():
        page.locator('.vr-back').click()
    def choose(key):
        page.locator(f'[data-recorder="{key}"]').click()
    def section(key):
        page.locator(f'.vr-menu [data-section="{key}"]').click()
    try:
        # Simulate a device that explicitly had the old preview off before the rollout.
        page.goto('/icon.svg')
        page.evaluate("localStorage.setItem('rr_demo_recorders','0');localStorage.setItem('rr_mobile_view','classic')")
        page.goto('/#settings')
        expect(page.locator('.set-side [data-recorder]')).to_have_count(4)
        assert page.locator('.set-side').get_by_text('Сервер Viora', exact=False).count() == 0
        assert page.evaluate("localStorage.getItem('rr_mobile_view')") == 'tiles'
        snap('settings')
        choose('local')
        expect(page.locator('.vr-menu .set-cell')).to_have_count(12)
        if mobile:
            # The first frame of the incoming panel must also fit a phone.
            assert page.locator('.set-pane').evaluate('''pane => {
                const push = pane.getAnimations().find(a => a.animationName === 'au-push');
                if (!push) return pane.getBoundingClientRect().right <= innerWidth + 1;
                push.pause();
                push.currentTime = 0;
                const fits = pane.getBoundingClientRect().right <= innerWidth + 1;
                push.finish();
                return fits;
            }'''), ('settings animation', width)
        snap('recorder')
        for key in ('connection', 'cameras', 'disk', 'ai', 'notify', 'net', 'users', 'security', 'rules', 'share', 'journal', 'about'):
            section(key)
            expect(page.locator('.vr-back')).to_contain_text(HOME)
            expect(page.locator('.set-pane .panel, .set-pane .spin, .set-pane .note').first).to_be_visible()
            if key in ('connection', 'disk'):
                snap('local-' + key)
            back()
        if mobile:
            back()
        choose('demo:office')
        requests.clear()
        section('cameras')
        expect(page.locator('.set-pane input[type=checkbox]')).to_have_count(3)
        page.locator('.set-pane input[type=checkbox]').first.uncheck()
        back()
        section('cameras')
        expect(page.locator('.set-pane input[type=checkbox]').first).not_to_be_checked()
        page.locator('.set-pane input[type=checkbox]').first.check()
        snap('examples')
        back()
        section('disk')
        expect(page.locator('.set-pane select').first).to_have_value('14')
        page.locator('.set-pane select').first.select_option('30')
        back()
        if mobile:
            back()
        choose('demo:home')
        section('disk')
        expect(page.locator('.set-pane select').first).to_have_value('14')
        back()
        assert not [(m, p) for m, p in requests if m not in ('GET', 'HEAD') and p != '/api/logout'], requests[-8:]
        page.locator('.vr-summary button').click()
        expect(page.locator('.vf-rec-name b')).to_have_text('Загородный дом')
        expect(page.locator('.vf-card')).to_have_count(6)
        snap('demo-home')
        if not mobile:
            expect(page.locator('.vf-card').first).to_be_in_viewport(ratio=.95)
            expect(page.locator('.vf-card').last).to_be_in_viewport(ratio=.95)
            assert page.locator('.vd-side .vd-sample-thumb').count() == 6
        if mobile:
            assert not page.locator('.guard-btn').count()
            menu = page.locator('.ph-more')
            def view_option(label):
                menu.click()
                page.get_by_role('menuitem', name=label, exact=label != 'Настроить окна').click()
            view_option('Настроить окна')
            editor = page.get_by_role('dialog', name='Настроить окна · Плитки')
            editor.get_by_role('button', name='3 столбца').click()
            first = editor.locator('.vf-grip').first
            second = editor.locator('.vf-grip').nth(1)
            first.scroll_into_view_if_needed()
            first_box, second_box = first.bounding_box(), second.bounding_box()
            page.mouse.move(first_box['x'] + 12, first_box['y'] + 13)
            page.mouse.down()
            page.mouse.move(second_box['x'] + 12, second_box['y'] + 24, steps=7)
            page.mouse.up()
            expect(editor.locator('[data-order-row] label').first).to_contain_text('Парковка')
            editor.get_by_label('Гараж', exact=True).uncheck()
            snap('arrange')
            editor.get_by_role('button', name='Готово').click()
            expect(page.locator('.vf-dense .vf-card')).to_have_count(5)
            expect(page.locator('.vf-card-title b').first).to_have_text('Парковка')
            for label in ('Лента', 'Мозаика'):
                view_option(label)
                expect(page.locator('.vf-card')).to_have_count(6)
                expect(page.locator('.vf-card-title b').first).to_have_text('Ворота')
            view_option('Плитки')
            expect(page.locator('.vf-dense .vf-card')).to_have_count(5)
            expect(page.locator('.vf-card-title b').first).to_have_text('Парковка')
            assert page.evaluate("localStorage.getItem('rr_cam_order')") is None
            view_option('Настроить окна')
            editor.get_by_role('button', name='Сбросить').click()
            editor.get_by_role('button', name='Готово').click()
            expect(page.locator('.vf-card')).to_have_count(6)
            page.locator('.vf').evaluate('''el => {
              const fire = (type, x) => {
                const t = {identifier: 4, target:el, clientX:x, clientY:270};
                const e = new Event(type,{bubbles:true,cancelable:true});
                Object.defineProperty(e, 'touches', {value:type === 'touchend' ? [] : [t]});
                Object.defineProperty(e, 'changedTouches', {value:[t]}); el.dispatchEvent(e);
              }; fire('touchstart',275); fire('touchend',65);
            }''')
        else:
            page.get_by_role('button', name='Следующий регистратор').click()
        expect(page.locator('.vf-rec-name b')).to_have_text('Офис')
        expect(page.locator('.vf-card')).to_have_count(3)
        snap('demo-office')
        page.get_by_role('button', name='Следующий регистратор').click()
        expect(page.locator('.vf-rec-name b')).to_have_text('Кофейня')
        page.locator('.vf-rec-settings').click()
        expect(page.locator('.set-pane h2')).to_have_text('Кофейня')
        if mobile:
            back()
        page.get_by_role('button', name='Вид и оформление', exact=True).click()
        page.get_by_role('checkbox', name='Показывать примеры').uncheck()
        if mobile:
            back()
        expect(page.locator('.set-side [data-recorder]')).to_have_count(1)
        page.reload()
        expect(page.locator('.set-side [data-recorder]')).to_have_count(1)
        page.get_by_role('button', name='Вид и оформление', exact=True).click()
        page.get_by_role('checkbox', name='Показывать примеры').check()
        page.goto('/#live')
        if mobile:
            expect(page.locator('.vf-rec-name b')).to_have_text(HOME)
            page.locator('.vf-rec-name').click()
            expect(page.locator('.vf-choices button')).to_have_count(4)
            snap('choose')
            page.locator('.vf-choices button').first.click()
        else:
            expect(page.locator('.vd-console')).to_be_visible()
            assert page.locator('.vd-console').bounding_box()['height'] > 320
            page.locator('.hub-switch-button').click()
            expect(page.locator('.hub-menu button')).to_have_count(4)
            snap('choose')
            page.locator('.hub-menu button').filter(has_text='Кофейня').click()
            expect(page.locator('.vf-rec-name b')).to_have_text('Кофейня')
            page.get_by_role('button', name='К своим камерам').click()
            expect(page.locator('.vd-console')).to_be_visible()
        page.wait_for_timeout(900)
        snap('live')
        assert not any('preview-' in path for _, path in requests), 'illustration sent to API'
        assert not errors, errors
        print('ok  demos, navigation, scoped settings and persistence', engine.name, width, flush=True)
    finally:
        if errors:
            print('browser errors', errors[:2])
        context.close()
        browser.close()


if __name__ == '__main__':
    with TestServer(env={'RR_DEMO_RECORDERS': '1'}) as server, sync_playwright() as pw:
        assert server.call('PUT', '/api/settings', {'name': HOME})[0] == 200
        for label in NAMES:
            assert server.call('POST', '/api/cameras', {'name': label, 'url': 'demo://test', 'force': True})[0] == 200
        for e, w in ((pw.webkit, 390), (pw.chromium, 1440), (pw.chromium, 360)):
            run(e, server, w)
