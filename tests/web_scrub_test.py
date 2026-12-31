"""Desktop archive scrubber against an isolated copy of the web shell and mock API."""
from datetime import datetime, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def run(engine, base, day, d0, width=1440, height=900):
    browser = engine.launch(headless=True)
    context = browser.new_context(viewport={'width': width, 'height': height}, color_scheme='dark', service_workers='block')
    page = context.new_page()
    errors, requests, downloads, urls = [], [], [], []
    page.on('pageerror', lambda error: errors.append(str(error)))
    records = [{'start': d0 + 100, 'end': d0 + 200, 'file': '00000001/first.mp4', 'size': 10000},
               {'start': d0 + 300, 'end': d0 + 400, 'file': '00000001/second.mp4', 'size': 10000}]

    def api(route):
        path = urlsplit(route.request.url).path
        requests.append(path)
        urls.append(route.request.url)
        if path == '/api/state':
            route.fulfill(json={'authed': False, 'setupNeeded': False})
        elif path.endswith('/days'):
            if '/00000004/' in path:
                route.fulfill(status=403, json={'error': 'Нет доступа'})
            else:
                route.fulfill(json={'days': [] if '/00000002/' in path or '/00000003/' in path else [day]})
        elif path.endswith('/nvr'):
            route.fulfill(json={'supported': '/00000002/' in path, 'family': 'dahua', 'maxSeconds': 60})
        elif path.endswith('/clip'):
            downloads.append(route.request.url)
            route.fulfill(status=200, body=b'fixture', content_type='video/mp4')
        elif path.startswith('/api/archive/'):
            requested_day = parse_qs(urlsplit(route.request.url).query).get('day', [day])[0]
            empty = '/00000002' in path or '/00000003' in path or requested_day != day
            rows = ([records[0], {'start': d0 + 7200, 'end': d0 + 7300, 'file': '00000006/later.mp4'}] if '/00000006' in path else records)
            route.fulfill(json={'day': requested_day, 'start': d0, 'end': d0 + 86400,
                                'timeline': [] if empty else [{'start': r['start'], 'end': r['end']} for r in rows],
                                'segments': [] if empty else rows,
                                'events': [] if empty else [{'id': 'e1', 't': d0 + 120, 'end': d0 + 125, 'data': {}}]})
        elif path.endswith('/bookmarks'):
            route.fulfill(json={'bookmarks': []})
        elif path.endswith('/locks'):
            route.fulfill(json={'locks': []})
        else:
            route.fulfill(json={})

    page.route('**/api/**', api)
    page.route('**/rec/**', lambda route: route.fulfill(status=404))
    page.goto(base)
    page.evaluate("""() => {
      const host = document.createElement('div'); host.id = 'scrub-test';
      host.style.cssText = 'position:fixed;left:20px;top:200px;width:min(1000px, calc(100vw - 280px));z-index:20'; document.body.appendChild(host);
      window.__scrubRoot = ReactDOM.createRoot(host); window.__seeks = [];
      window.__renderScrub = cam => window.__scrubRoot.render(React.createElement(DeskScrub, {cam, onSeek:(...args)=>window.__seeks.push(args)}));
      window.__renderScrub({id:'00000001',name:'Демо',enabled:true,rights:['view','archive']});
    }""")
    scrub = page.locator('.vd-scrub')
    scrub.get_by_role('slider').wait_for()
    assert 100 <= scrub.bounding_box()['height'] <= 138
    assert scrub.locator('.vd-scrub-recorded').count() == 2
    assert scrub.locator('.vd-scrub-mark').count() == 1
    scrub.get_by_role('group', name='Дата архива').get_by_role('button').click()
    page.locator('.cal').wait_for()
    page.locator('.cal-d.today').click()
    previous = datetime.fromtimestamp(d0 - 86400).strftime('%Y-%m-%d')
    scrub.get_by_role('group', name='Дата архива').get_by_role('button').click()
    if previous[:7] != day[:7]:
        page.get_by_role('button', name='Предыдущий месяц').click()
    page.locator('.cal-d').get_by_text(str(int(previous[-2:])), exact=True).click()
    page.get_by_text('Записей за этот день нет').wait_for()
    assert any('day=' + previous in url for url in urls)
    scrub.get_by_role('group', name='Дата архива').get_by_role('button').click()
    page.locator('.pop-foot').get_by_role('button', name='Сегодня').click()
    scrub.get_by_role('slider').wait_for()
    if os.environ.get('VIORA_SCRUB_SHOT'):
        scrub.screenshot(path=os.environ['VIORA_SCRUB_SHOT'] + '-' + engine.name + f'-{width}x{height}.png')
    track = scrub.get_by_role('slider')
    box = track.bounding_box()
    page.mouse.click(box['x'] + box['width'] * .375, box['y'] + box['height'] / 2)
    call = page.evaluate('window.__seeks.at(-1)')
    assert call[0] == '00000001' and abs(call[1] - (d0 + 150)) < 2 and call[2] is False, call
    page.mouse.click(box['x'] + box['width'] * .6, box['y'] + box['height'] / 2)
    assert page.get_by_text('В этом месте нет записи').is_visible()
    assert page.evaluate('window.__seeks.length') == 1
    scrub.get_by_role('button', name='Выбрать фрагмент').click()
    selected = page.evaluate('window.__seeks.at(-1)')
    assert selected[0] == '00000001' and selected[2] is True and d0 + 300 <= selected[1] < d0 + 400
    # The existing archive opens exactly that instant and exposes the ordinary selection/download controls.
    page.evaluate("""([t]) => {
      const host = document.createElement('div'); host.id = 'archive-test'; document.body.appendChild(host);
      window.__archiveRoot = ReactDOM.createRoot(host);
      window.__archiveRoot.render(React.createElement(ArchivePlayer, {cam:{id:'00000001',name:'Демо',enabled:true,record:'off'},admin:false,seek:{cid:'00000001',t,n:1,range:true}}));
    }""", [d0 + 350])
    page.locator('#archive-test .ap-sel').wait_for()
    page.locator('#archive-test .ap-sel').get_by_role('button', name='Скачать').click()
    page.wait_for_function("document.querySelector('#archive-test .ap-sel') !== null")
    page.wait_for_function("document.querySelector('#archive-test video').getAttribute('src')?.includes('second.mp4')")
    actual = page.locator('#archive-test .player-time').inner_text()
    expected = datetime.fromtimestamp(d0 + 350).strftime('%H:%M:%S')
    assert actual == expected, (actual, expected)
    assert len(downloads) == 1 and f'from={d0 + 320}' in downloads[0] and f'to={d0 + 380}' in downloads[0], downloads
    page.evaluate("window.__archiveRoot.unmount(); document.getElementById('archive-test').remove()")
    # No archive permission means no request or clickable recording.
    before = len(requests)
    page.evaluate("window.__renderScrub({id:'00000005',name:'Закрыто',rights:['view']})")
    page.get_by_text('Нет доступа к архиву этой камеры').wait_for()
    page.wait_for_timeout(100)
    assert not any('00000005' in p for p in requests[before:])
    page.evaluate("window.__renderScrub({id:'00000004',name:'Отказ',rights:['archive']})")
    page.get_by_text('Нет доступа к архиву этой камеры').wait_for()
    page.evaluate("window.__renderScrub({id:'00000003',name:'Пусто',rights:['archive']})")
    page.get_by_text('Записей за этот день нет').wait_for()
    assert scrub.locator('.vd-scrub-recorded').count() == 0
    page.evaluate("window.__renderScrub({id:'00000002',name:'Очень длинное название регистратора и камеры',rights:['archive']})")
    page.get_by_text('Локальных записей нет. Можно открыть архив регистратора.').wait_for()
    bounds = scrub.bounding_box()
    for element in scrub.locator('button').all():
        rect = element.bounding_box()
        assert rect['x'] >= bounds['x'] and rect['x'] + rect['width'] <= bounds['x'] + bounds['width'] + 1, (width, rect, bounds)
    scrub.get_by_role('button', name='Архив регистратора').click()
    page.get_by_role('dialog', name='Архив регистратора').wait_for()
    page.get_by_role('dialog', name='Архив регистратора').get_by_role('button', name='Закрыть').click()
    page.evaluate("window.__renderScrub({id:'00000006',name:'Ранние записи',rights:['archive']})")
    scrub.get_by_role('button', name='Предыдущий час').wait_for()
    scrub.get_by_role('button', name='Предыдущий час').click()
    assert scrub.locator('.vd-scrub-recorded').count() == 1
    assert scrub.get_by_role('button', name='Следующий час').is_enabled()
    assert not errors, errors
    context.close()
    browser.close()
    print('ok desktop scrub', engine.name, width, height)


def refresh_test(engine, base):
    browser = engine.launch(headless=True)
    context = browser.new_context(viewport={'width': 1000, 'height': 600}, color_scheme='dark', timezone_id='Europe/Moscow', service_workers='block')
    page = context.new_page()
    page.clock.install(time='2026-01-02T20:57:30Z')
    requests = []
    d0 = int(datetime(2026, 1, 1, 21, tzinfo=timezone.utc).timestamp())
    state = {'extra': False}
    def api(route):
        url = route.request.url
        path = urlsplit(url).path
        if path == '/api/state':
            route.fulfill(json={'authed': False, 'setupNeeded': False})
        elif path.endswith('/days'):
            requests.append(url)
            route.fulfill(json={'days': ['2026-01-02']})
        elif path.endswith('/nvr'):
            route.fulfill(json={'supported': False})
        elif path.startswith('/api/archive/'):
            requests.append(url)
            nextday = '2026-01-03' in url
            segs = [] if nextday else [{'start': d0 + 86000, 'end': d0 + (86280 if state['extra'] else 86220)}]
            route.fulfill(json={'day': '2026-01-03' if nextday else '2026-01-02', 'start': d0 + (86400 if nextday else 0),
                                'end': d0 + (172800 if nextday else 86400), 'segments': segs, 'timeline': segs, 'events': []})
        else:
            route.fulfill(json={})
    page.route('**/api/**', api)
    page.goto(base)
    page.evaluate("""() => {
      const host = document.createElement('div'); host.id = 'refresh-test'; host.style.cssText = 'position:fixed;top:100px;left:20px;width:700px'; document.body.appendChild(host);
      window.__refreshRoot = ReactDOM.createRoot(host);
      window.__renderRefresh = (live, online=true) => window.__refreshRoot.render(React.createElement(DeskScrub, {cam:{id:'00000001',name:'Демо',online,rights:['archive']}, live, onSeek:()=>{}}));
      window.__renderRefresh(true);
    }""")
    track = page.get_by_role('slider', name='Время записи')
    track.wait_for()
    page.get_by_text('Прямой эфир', exact=True).wait_for()
    track.focus()
    page.keyboard.press('ArrowLeft')
    cursor = track.get_attribute('aria-valuenow')
    state['extra'] = True
    count = len(requests)
    page.clock.fast_forward(60000)
    page.wait_for_function("n => document.querySelector('[aria-label=\"Время записи\"]')?.getAttribute('aria-valuemax') > n", arg=d0 + 86220)
    assert len(requests) > count and track.get_attribute('aria-valuenow') == cursor
    page.evaluate("window.__renderRefresh(true, false)")
    page.get_by_text('Записи', exact=True).wait_for()
    assert page.get_by_text('Прямой эфир', exact=True).count() == 0
    page.evaluate("window.__renderRefresh(false)")
    page.get_by_text('Записи', exact=True).wait_for()
    assert page.get_by_text('Прямой эфир', exact=True).count() == 0
    page.evaluate("Object.defineProperty(document, 'hidden', {configurable:true, value:true}); document.dispatchEvent(new Event('visibilitychange'))")
    count = len(requests)
    page.clock.fast_forward(60000)
    assert len(requests) == count
    page.evaluate("Object.defineProperty(document, 'hidden', {configurable:true, value:false}); document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_function("() => document.querySelector('.vd-scrub') !== null")
    page.clock.fast_forward(180000)
    page.get_by_text('Записей за этот день нет').wait_for()
    assert any('day=2026-01-03' in url for url in requests), requests
    context.close()
    browser.close()
    print('ok refresh, background, midnight and stop', engine.name)


def main():
    with tempfile.TemporaryDirectory(prefix='viora-scrub-test-') as tmp:
        web = Path(tmp) / 'web'
        shutil.copytree(ROOT / 'web', web, ignore=shutil.ignore_patterns('node_modules', '.bundle.jsx', 'app.js', '__pycache__'))
        bundle = web / 'bundle.jsx'
        bundle.write_text('\n'.join(p.read_text() for p in sorted((web / 'src').glob('*.jsx'))))
        babel = ROOT / 'web' / 'node_modules' / '.bin' / 'babel'
        subprocess.run([str(babel), str(bundle), '--presets=@babel/preset-react', '--minified', '--no-comments', '-o', str(web / 'app.js')], cwd=ROOT / 'web', check=True)
        http = ThreadingHTTPServer(('127.0.0.1', 0), partial(Quiet, directory=str(web)))
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{http.server_port}/'
        now = datetime.now()
        day = now.strftime('%Y-%m-%d')
        d0 = int(time.mktime(now.replace(hour=0, minute=0, second=0, microsecond=0).timetuple()))
        try:
            with sync_playwright() as pw:
                run(pw.chromium, base, day, d0)
                run(pw.webkit, base, day, d0)
                run(pw.chromium, base, day, d0, 1000, 600)
                run(pw.webkit, base, day, d0, 1000, 600)
                refresh_test(pw.chromium, base)
                refresh_test(pw.webkit, base)
        finally:
            http.shutdown()
            http.server_close()
            thread.join()


if __name__ == '__main__':
    main()
