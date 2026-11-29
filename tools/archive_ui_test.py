"""Archive timeline, touch gestures and iPhone prewarming in a browser when available."""
import os
from pathlib import Path
import re
import sys
import time

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print('SKIP archive UI: Playwright is not installed')
    raise SystemExit(0)

from srvtest import TestServer


def check(label, condition):
    print(('ok   ' if condition else 'FAIL ') + label)
    if not condition:
        raise AssertionError(label)


with sync_playwright() as playwright:
    if not os.path.isfile(playwright.chromium.executable_path):
        print('SKIP archive UI: browser is not installed')
        raise SystemExit(0)
    with TestServer() as server:
        _, result = server.call('POST', '/api/cameras', {'name': 'demo', 'url': 'demo://test'})
        cid = result['camera']['id']
        day = time.strftime('%Y-%m-%d')
        folder = Path(server.rec_dir) / cid / day
        folder.mkdir(parents=True)
        for hour in ('06', '12', '18'):
            path = folder / (hour + '-00-00.mp4')
            path.write_bytes(b'0' * 2048)
            start = time.mktime(time.strptime(day + ' ' + hour + ':00:00', '%Y-%m-%d %H:%M:%S'))
            os.utime(path, (start + 1800, start + 1800))
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True,
                                      color_scheme='dark', user_agent='Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)')
        jar = next(h.cookiejar for h in server.op.handlers if hasattr(h, 'cookiejar'))
        cookie = next(iter(jar))
        context.add_cookies([{'name': cookie.name, 'value': cookie.value, 'url': server.base}])
        context.add_init_script('Date.now = () => ' + str(int(time.mktime(time.strptime(day + ' 20:00:00', '%Y-%m-%d %H:%M:%S')) * 1000)) + ';')
        context.add_init_script("""Object.defineProperty(navigator, 'standalone', { value: true });
            Object.defineProperty(HTMLMediaElement.prototype, 'readyState', { get() { return 4; } });
            Object.defineProperty(HTMLMediaElement.prototype, 'paused', { get() { return false; } });
            HTMLMediaElement.prototype.play = function() { return Promise.resolve(); };""")
        page = context.new_page()
        requests = []

        def media(route):
            requests.append((route.request.url, route.request.headers.get('range', '')))
            route.fulfill(status=206, body=b'0', headers={'Content-Range': 'bytes 0-0/2048',
                          'Accept-Ranges': 'bytes', 'Content-Type': 'video/mp4'})

        page.route('**/rec/**', media)

        def archive_day(route):
            response = route.fetch()
            payload = response.json()
            start = time.mktime(time.strptime(day + ' 18:20:00', '%Y-%m-%d %H:%M:%S'))
            payload['events'] = [
                {'id': 'early1', 't': start - 12 * 3600, 'end': start - 12 * 3600 + 30, 'data': {}},
                {'id': 'motion1', 't': start, 'end': start + 120, 'data': {}},
                {'id': 'alarm1', 't': start + 300, 'end': start + 330, 'data': {'alarm': True}},
            ]
            route.fulfill(response=response, json=payload)

        page.route(re.compile(r'/api/archive/[0-9a-f]{8}\?day='), archive_day)
        page.goto(server.base + '/#archive')
        bar = page.get_by_role('slider', name='Время записи')
        bar.wait_for()
        page.wait_for_timeout(600)
        check('latest recording is prepared before playback', any('18-00-00' in u and r == 'bytes=0-0' for u, r in requests))
        check('horizontal timeline is visible', bar.is_visible() and page.locator('.ar-edge').count() == 0)
        check('archive shows selected local recorder', page.locator('.ar-recorder-select').inner_text().find('Регистратор') >= 0)
        check('demo recorders removed', page.locator('.ar-demo, .ar-recorder-select .sel').count() == 0)
        check('initial window is 15 minutes', page.locator('.tl-under .tl-span').inner_text() == '15 мин')
        check('initial view leaves a little space after recording', page.locator('.tl-range').inner_text().endswith('18:32'))
        head_ratio = bar.locator('.tl-head').evaluate("el => parseFloat(el.style.left)")
        check('initial playhead is near the recorded end', 75 < head_ratio < 90)
        check('initial time agrees with playhead', page.locator('.tl-clock').inner_text() == '18:29:00')
        check('motion time is shown above the track', '18:20:00' in page.locator('.tl-event-frame.motion').inner_text())
        check('alarm time is shown above the track', '18:25:00' in page.locator('.tl-event-frame.alarm').inner_text())
        check('only events in the visible interval appear above', page.locator('.tl-event-frame').count() == 2)
        check('daily list includes all day events', page.locator('.ap-list .ap-ev').count() == 3)
        check('event cards show images', page.locator('.tl-event-frame img').count() == 2)
        motion_width = page.locator('.tl-evs .motion').bounding_box()['width']
        alarm_width = page.locator('.tl-evs .alarm').bounding_box()['width']
        check('event blocks reflect duration', motion_width > alarm_width and alarm_width >= 4)
        check('motion and alarm have different colors', page.locator('.tl-evs .motion').evaluate('(el) => getComputedStyle(el).backgroundColor') != page.locator('.tl-evs .alarm').evaluate('(el) => getComputedStyle(el).backgroundColor'))
        page.locator('.tl-event-frame.motion').click()
        page.wait_for_timeout(300)
        check('event button seeks to its recording', any('18-00-00' in u and r != 'bytes=0-0' for u, r in requests))
        page.locator('.ap .player .cg-layer').evaluate("""el => {
          el.setPointerCapture=()=>{};
          const r=el.getBoundingClientRect();
          const f=(type,id,x)=>el.dispatchEvent(new PointerEvent(type,{bubbles:true,cancelable:true,pointerType:'touch',pointerId:id,clientX:r.left+x,clientY:r.top+r.height/2}));
          f('pointerdown',31,100); f('pointerdown',32,200); f('pointermove',32,300); f('pointerup',32,300); f('pointerup',31,100);
        }""")
        page.wait_for_function("document.querySelector('.ap .player video').style.transform.includes('scale(2)')")
        check('archive video pinch magnifies the image', page.locator('.ap .player video').evaluate("el => el.style.transform.includes('scale(2)')"))
        original_transform = page.locator('.ap .player video').evaluate('el => el.style.transform')
        page.locator('.ap .player .cg-layer').evaluate("""el => {
          const r=el.getBoundingClientRect(); el.setPointerCapture=()=>{};
          const f=(type,x,y)=>el.dispatchEvent(new PointerEvent(type,{bubbles:true,cancelable:true,pointerId:50,pointerType:'touch',clientX:r.left+x,clientY:r.top+y}));
          f('pointerdown',120,80); f('pointermove',80,50); f('pointerup',80,50);
        }""")
        page.wait_for_function("before => document.querySelector('.ap .player video').style.transform !== before", arg=original_transform)
        check('archive enlarged image can be dragged', page.locator('.ap .player video').evaluate('el => el.style.transform') != original_transform)
        page.locator('.tl-mini').evaluate("""el => { el.setPointerCapture = () => {}; const r = el.getBoundingClientRect();
            el.dispatchEvent(new PointerEvent('pointerdown', {bubbles:true, pointerId:30, pointerType:'touch',
                clientX:r.left+r.width/2, clientY:r.top+r.height/2, button:0})); }""")
        check('playhead stays visible after moving view', page.locator('.tl-head').is_visible())
        check('moving view updates event images', page.locator('.tl-event-frame').count() == 0 and page.locator('.tl-no-events').is_visible())
        check('daily event list is unchanged', page.locator('.ap-list .ap-ev').count() == 3)
        for _ in range(7):
            button = page.get_by_role('button', name='Мельче')
            if not button.is_enabled():
                break
            button.click()
        check('zoom out reaches the full day', page.locator('.tl-under .tl-span').inner_text() == 'день')
        check('wider view includes earlier event', page.locator('.tl-event-frame').count() == 3)
        check('future is excluded from the overview', page.locator('.tl-range').inner_text().endswith('18:30'))
        bar.focus()
        page.keyboard.press('End')
        check('keyboard cannot select future', float(bar.get_attribute('aria-valuenow')) < time.mktime(time.strptime(day + ' 18:30:00', '%Y-%m-%d %H:%M:%S')))
        check('playhead remains visible at the end', page.locator('.tl-head').is_visible())
        rect = bar.bounding_box()
        y = rect['y'] + rect['height'] / 2
        page.mouse.move(rect['x'] + rect['width'] * .25, y)
        page.mouse.down()
        page.mouse.move(rect['x'] + rect['width'] * .2705, y)
        page.mouse.up()
        page.wait_for_timeout(2400)
        check('drag selects expected recording', any('06-00-00' in u and r != 'bytes=0-0' for u, r in requests))
        check('next recording prepared after playback starts', any('12-00-00' in u and r == 'bytes=0-0' for u, r in requests))
        count = len([r for r in requests if r[1] != 'bytes=0-0'])
        # Synthetic pointer sequences exercise two independent touches without a remote debugging port.
        bar.evaluate("el => { el.setPointerCapture = () => {}; }")
        def pointer(kind, ident, fraction):
            bar.evaluate("""(el, v) => { const r = el.getBoundingClientRect();
                el.dispatchEvent(new PointerEvent(v.kind, {bubbles:true, pointerId:v.id, pointerType:'touch',
                    clientX:r.left+r.width*v.x, clientY:r.top+r.height/2, button:0, buttons:v.kind === 'pointerup' ? 0 : 1})); }""",
                {'kind': kind, 'id': ident, 'x': fraction})
        pointer('pointerdown', 11, .35)
        pointer('pointerdown', 12, .65)
        pointer('pointermove', 11, .15)
        pointer('pointermove', 12, .85)
        pointer('pointerup', 11, .15)
        pointer('pointerup', 12, .85)
        check('pinch zooms in', page.locator('.tl-under .tl-span').inner_text() != 'день')
        check('pinch does not seek', len([r for r in requests if r[1] != 'bytes=0-0']) == count)
        before = page.locator('.tl-under .tl-span').inner_text()
        pointer('pointerdown', 21, .15)
        pointer('pointerdown', 22, .85)
        pointer('pointermove', 21, .35)
        pointer('pointermove', 22, .65)
        pointer('pointerup', 21, .35)
        pointer('pointerup', 22, .65)
        check('pinch zooms out', page.locator('.tl-under .tl-span').inner_text() != before)
        page.get_by_role('button', name='Крупнее').click()
        check('zoom buttons work', page.locator('.tl-under .tl-span').inner_text() != 'день')
        pointer('pointerdown', 31, .1)
        pointer('pointermove', 31, .4)
        check('playhead remains visible while panning', page.locator('.tl-head').is_visible())
        pointer('pointerup', 31, .4)
        check('playhead remains visible after panning', page.locator('.tl-head').is_visible())
        check('PWA disables text selection', page.evaluate("getComputedStyle(document.body).userSelect") == 'none')
        check('PWA preserves input selection', page.evaluate("""() => { const input=document.createElement('input');
            document.body.appendChild(input); const style=getComputedStyle(input).userSelect; input.remove(); return style; }""") == 'text')
        check('PWA suppresses context menu outside inputs', page.evaluate("""() => !document.body.dispatchEvent(new MouseEvent('contextmenu', {bubbles:true,cancelable:true}))"""))
        check('PWA preserves input context menu', page.evaluate("""() => { const input=document.createElement('input'); document.body.appendChild(input);
            const allowed=input.dispatchEvent(new MouseEvent('contextmenu', {bubbles:true,cancelable:true})); input.remove(); return allowed; }"""))
        page.locator('button.ap-more').click()
        page.get_by_role('menuitem', name=re.compile('Выделить отрезок')).click()
        check('range handles remain available', page.locator('.tl-sel').is_visible() and page.locator('.tl-h').count() == 2)
        check('no horizontal overflow', not page.evaluate('document.documentElement.scrollWidth > innerWidth'))
        early_page = context.new_page()
        early_now = int(time.mktime(time.strptime(day + ' 18:10:00', '%Y-%m-%d %H:%M:%S')))
        early_page.add_init_script('Date.now = () => ' + str(early_now * 1000) + ';')
        early_page.goto(server.base + '/#archive')
        early_bar = early_page.get_by_role('slider', name='Время записи')
        early_bar.wait_for()
        check('recording timestamps beyond now cannot be selected', int(early_bar.get_attribute('aria-valuemax')) < early_now)
        early_bar.focus()
        early_page.keyboard.press('End')
        check('end key cannot enter the future', int(early_bar.get_attribute('aria-valuenow')) < early_now)
        early_page.close()
        gap_page = context.new_page()
        gap_now = int(time.mktime(time.strptime(day + ' 17:00:00', '%Y-%m-%d %H:%M:%S')))
        gap_page.add_init_script('Date.now = () => ' + str(gap_now * 1000) + ';')
        gap_page.goto(server.base + '/#archive')
        gap_bar = gap_page.get_by_role('slider', name='Время записи')
        gap_bar.wait_for()
        gap_bar.focus()
        gap_page.keyboard.press('End')
        gap_page.wait_for_timeout(200)
        check('gap before a future recording does not start it', gap_page.locator('.player-time').count() == 0)
        gap_page.close()
        browser.close()
print('ВСЁ OK')
