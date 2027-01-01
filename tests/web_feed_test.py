"""Mobile recorder feed against a temporary web copy and synthetic cameras."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def run(engine, base, shots):
    browser = engine.launch(headless=True)
    context = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True,
                                  color_scheme='dark', service_workers='block', device_scale_factor=1)
    page = context.new_page()
    errors, active, peak, calls = [], set(), [0], []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def api(route):
        path = urlsplit(route.request.url).path
        calls.append(path)
        if path == '/api/state':
            route.fulfill(json={'authed': False, 'setupNeeded': False})
        elif '/live' in path and '/cameras/' in path:
            cid = path.split('/cameras/')[1].split('/')[0]
            if path.endswith('/stop'):
                active.discard(cid)
                route.fulfill(json={'ok': True})
            else:
                active.add(cid)
                peak[0] = max(peak[0], len(active))
                route.fulfill(json={'ok': True, 'url': '/fake.m3u8'})
        elif path.endswith('/ptz'):
            route.fulfill(json={'ptz': True, 'pan_tilt': True, 'presets': []})
        elif path.endswith('/light'):
            route.fulfill(json={'supported': False})
        elif path.endswith('/days'):
            route.fulfill(json={'days': []})
        elif path.endswith('/nvr'):
            route.fulfill(json={'supported': False})
        elif path.startswith('/api/archive/'):
            route.fulfill(json={'day': '2026-01-01', 'start': 0, 'end': 86400, 'segments': [], 'timeline': [], 'events': []})
        elif path.endswith('/bookmarks'):
            route.fulfill(json={'bookmarks': []})
        elif path.endswith('/locks'):
            route.fulfill(json={'locks': []})
        elif path.endswith('/snapshot.jpg'):
            route.fulfill(status=404)
        else:
            route.fulfill(json={})

    page.route('**/api/**', api)
    page.route('**/fake.m3u8', lambda route: route.fulfill(status=404))
    page.goto(base)
    page.evaluate("""() => {
      document.getElementById('root').style.display='none';
      const host=document.createElement('div'); host.id='feed-test'; document.body.appendChild(host);
      window.__feedRoot=ReactDOM.createRoot(host); window.__settings=[]; window.__emptyClosed=0;
      window.__cams=Array.from({length:16},(_,i)=>({id:(i+1).toString(16).padStart(8,'0'), name:(i<8?'Дом ':'Офис ')+(i%8+1), recorderId:i<8?'local':'rec-b',enabled:true,online:true,rights:['view','archive','manage'],rec:{state:'recording'}}));
      window.__s={recorders:[{id:'local',name:'Дом'},{id:'rec-b',name:'Офис'}],liveLimit:3,settings:{},cameras:window.__cams};
      window.__renderFeed=(extra={})=>window.__feedRoot.render(React.createElement(LiveView,{key:extra.key || 'normal',s:window.__s,cams:extra.empty?[]:window.__cams,name:'Дом',admin:true,arm:'off',reload:()=>{},onEdit:()=>{},onRecSettings:(...a)=>window.__settings.push(a),onEmptyDemoClose:()=>window.__emptyClosed++,desktop:false,...extra}));
      window.__renderFeed();
    }""")
    page.locator('#feed-test .nvr-card').wait_for()
    menu = page.locator('#feed-test .ph-more')
    menu.click()
    page.get_by_role('menuitem', name='Плитки', exact=True).click()
    page.locator('.vf-tiles .vf-card').first.wait_for()
    assert page.locator('.vf-tiles .vf-card').count() == 8
    first, second = page.locator('.vf-card').nth(0).bounding_box(), page.locator('.vf-card').nth(1).bounding_box()
    assert second['x'] > first['x'] and abs(first['y'] - second['y']) < 2
    assert page.locator('.vf-media').first.evaluate("el => Math.abs(el.clientWidth / el.clientHeight - 16/9) < .03")
    assert page.locator('.vf-media video').first.evaluate("el => getComputedStyle(el).objectFit === 'contain'")
    page.wait_for_timeout(800)
    assert peak[0] <= 3, peak
    page.locator('.vf-card').last.scroll_into_view_if_needed()
    page.wait_for_timeout(800)
    assert peak[0] <= 3 and len(active) <= 3, (peak, active)
    page.evaluate("Object.defineProperty(document, 'hidden', {configurable:true,value:true}); document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_function("document.querySelectorAll('.vf-media video').length === 0")
    page.evaluate("Object.defineProperty(document, 'hidden', {configurable:true,value:false}); document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_function("document.querySelectorAll('.vf-media video').length > 0")
    page.evaluate('window.scrollTo(0,0)')
    page.get_by_role('button', name='Следующий регистратор').click()
    expect(page.locator('.vf-rec-name b')).to_have_text('Офис')
    page.get_by_role('button', name='Настройки регистратора', exact=True).click()
    assert page.evaluate('window.__settings.at(-1)') == ['rec-b', 'recorder']
    page.get_by_role('button', name='В избранное: Офис 1').click()
    page.get_by_role('button', name='Избранное', exact=True).click()
    assert page.locator('.vf-card').count() == 1
    assert page.evaluate("JSON.parse(localStorage.getItem('rr_fav')).includes('00000009')")
    page.get_by_role('button', name='Открыть камеру: Офис 1').click()
    page.locator('.nvr-full').wait_for()
    assert page.locator('.nvr-full .nvr-label').first.inner_text() == 'Офис 1'
    page.locator('.nvr-full').get_by_role('button', name='Поворот').click()
    page.locator('.nvr-panel .ptz-stick').wait_for()
    fullscreen = page.locator('.nvr-full').get_by_role('button', name='Во весь экран')
    assert fullscreen.is_enabled()
    page.locator('.nvr-panel').get_by_role('button', name='Закрыть').click()
    if page.evaluate("!!document.querySelector('.nvr-full .nvr-wall').requestFullscreen"):
        fullscreen.click()
        page.wait_for_function('document.fullscreenElement !== null')
        page.evaluate('document.exitFullscreen()')
    page.locator('.nvr-full .nvr-back').click()
    page.locator('.nvr-full').wait_for(state='detached')
    page.get_by_role('button', name='Архив: Офис 1').click()
    page.locator('.nvr-arch').wait_for()
    page.wait_for_function("() => document.querySelector('.nvr-arch-in') !== null")
    page.locator('.nvr-full .nvr-back').click()
    page.wait_for_timeout(300)
    page.locator('.nvr-full .nvr-back').click()
    page.locator('.nvr-full').wait_for(state='detached')
    assert any('/api/archive/00000009/' in x for x in calls), calls
    menu.click()
    page.get_by_role('menuitem', name='Демо-регистраторы', exact=False).click()
    page.locator('.vf-demo-badge').wait_for()
    expect(page.locator('.vf-rec-name b')).to_have_text('Загородный дом')
    page.locator('.vf-rec-name').click()
    chooser = page.get_by_role('dialog', name='Выбрать регистратор')
    assert chooser.locator('.vf-choices button').count() == 5
    assert 'Загородный дом' in chooser.locator('[aria-pressed=true]').inner_text()
    chooser.get_by_role('button', name='Кофейня').click()
    chooser.wait_for(state='detached')
    expect(page.locator('.vf-rec-name b')).to_have_text('Кофейня')
    assert page.locator('.vf-card').count() == 3
    menu.click()
    page.get_by_role('menuitem', name='Выбрать регистратор').click()
    chooser.get_by_role('button', name='Загородный дом').click()
    chooser.wait_for(state='detached')
    expect(page.locator('.vf-card')).to_have_count(6)
    assert page.get_by_text('ДЕМО', exact=True).count() == 1
    assert page.get_by_text('Пример камеры', exact=True).count() == 0
    assert page.evaluate("JSON.parse(localStorage.getItem('rr_fav')).includes('00000009')")
    page.wait_for_timeout(300)
    page.screenshot(path=str(shots / f'{engine.name}-tiles.png'), full_page=True, animations='disabled')
    for mode, label in [('feed', 'Лента'), ('mosaic', 'Мозаика')]:
        menu.click()
        page.get_by_role('menuitem', name=label, exact=True).click()
        page.locator('.vf-' + mode + ' .vf-card').first.wait_for()
        if mode == 'mosaic':
            assert abs(page.locator('.vf-card').first.bounding_box()['width'] - page.locator('.vf-card').last.bounding_box()['width']) < 2
        page.screenshot(path=str(shots / f'{engine.name}-{mode}.png'), full_page=True, animations='disabled')
    page.get_by_role('button', name='Открыть демо: Ворота').click()
    page.get_by_role('dialog', name='Демо: Ворота').wait_for()
    page.screenshot(path=str(shots / f'{engine.name}-demo-full.png'), full_page=True, animations='disabled')
    page.get_by_role('dialog', name='Демо: Ворота').get_by_role('button', name='Закрыть').click()
    page.locator('.vf').evaluate("""el => {
      const fire=(type,x,y)=>{const t={identifier:1,target:el,clientX:x,clientY:y};const e=new Event(type,{bubbles:true,cancelable:true});Object.defineProperty(e,'touches',{value:type==='touchend'?[]:[t]});Object.defineProperty(e,'changedTouches',{value:[t]});el.dispatchEvent(e);};
      fire('touchstart',300,300);fire('touchend',190,302);
    }""")
    expect(page.locator('.vf-rec-name b')).to_have_text('Офис')
    assert page.evaluate("localStorage.getItem('rr_mobile_recorder')") == 'demo:office'
    page.get_by_role('button', name='Выключить демо', exact=True).click()
    assert page.evaluate("localStorage.getItem('rr_demo_recorders')") == '0'
    assert page.evaluate('window.__emptyClosed') == 1
    expect(page.locator('.vf-rec-name b')).to_have_text('Офис')
    assert page.evaluate("localStorage.getItem('rr_mobile_real_recorder')") == 'rec-b'
    assert page.locator('.vf-card').count() == 1
    assert peak[0] <= 3, peak
    assert not errors, errors
    context.close()
    browser.close()
    print('ok mobile feed', engine.name, 'peak', peak[0])


def direct_link(engine, base, shots, width=390, height=844):
    browser = engine.launch(headless=True)
    mobile = width < 761
    context = browser.new_context(viewport={'width': width, 'height': height}, is_mobile=mobile, has_touch=mobile,
                                  color_scheme='dark', service_workers='block', device_scale_factor=1)
    page = context.new_page()
    errors, paths = [], []
    page.on('pageerror', lambda error: errors.append(str(error)))
    def api(route):
        path = urlsplit(route.request.url).path
        paths.append(path)
        if path == '/api/state':
            route.fulfill(json={'authed': True, 'user': {'name':'admin', 'role':'admin'}, 'settings': {'name':'Viora'},
                                'cameras': [], 'recorders': [], 'problems': [], 'liveLimit': 8})
        elif path == '/api/discover':
            route.fulfill(json={'items': [], 'running': False})
        else:
            route.fulfill(json={})
    page.route('**/api/**', api)
    page.goto(base + '#live?demo=tiles')
    page.locator('.vf-tiles .vf-card').first.wait_for()
    assert page.locator('.vf-card').count() == 6
    assert page.locator('.vf-demo-badge').inner_text() == 'ДЕМО'
    expect(page.locator('.vf-rec-name b')).to_have_text('Загородный дом')
    assert page.evaluate('location.hash') == '#live'
    assert page.evaluate("localStorage.getItem('rr_demo_recorders')") == '1'
    page.screenshot(path=str(shots / f'full-{engine.name}-{width}-tiles.png'), full_page=True, animations='disabled')
    if mobile:
        assert page.locator('.dock').is_visible()
        for mode, label in [('feed', 'Лента'), ('mosaic', 'Мозаика')]:
            page.locator('.ph-more').click()
            page.get_by_role('menuitem', name=label, exact=True).click()
            page.locator('.vf-' + mode + ' .vf-card').first.wait_for()
            page.screenshot(path=str(shots / f'full-{engine.name}-{width}-{mode}.png'), full_page=True, animations='disabled')
    else:
        assert page.locator('.vf').bounding_box()['width'] <= 492
    page.get_by_role('button', name='Выключить демо', exact=True).click()
    page.get_by_text('Камер пока нет', exact=True).wait_for()
    assert page.evaluate("localStorage.getItem('rr_demo_recorders')") == '0'
    page.reload()
    page.get_by_text('Камер пока нет', exact=True).wait_for()
    # A new link while already on settings must be handled without a reload.
    page.evaluate("location.hash = '#settings'")
    page.wait_for_function("location.hash === '#settings'")
    page.evaluate("location.hash = '#live?demo=feed'")
    page.locator('.vf-feed .vf-card').first.wait_for()
    expect(page.locator('.vf-rec-name b')).to_have_text('Загородный дом')
    page.evaluate("location.hash = '#live?demo=1'")
    page.locator('.vf-feed .vf-card').first.wait_for()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    assert not any('/api/cameras/' in path for path in paths), paths
    assert not errors, errors
    context.close()
    browser.close()
    print('ok direct demo link', engine.name, width)


def desktop_preservation(engine, base):
    browser = engine.launch(headless=True)
    context = browser.new_context(viewport={'width': 1440, 'height': 900}, color_scheme='dark', service_workers='block')
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.add_init_script("localStorage.setItem('rr_mobile_view','feed'); localStorage.setItem('rr_demo_recorders','1');")
    def api(route):
        path = urlsplit(route.request.url).path
        if path == '/api/state':
            route.fulfill(json={'authed': True, 'user': {'name':'admin', 'role':'admin'}, 'settings': {'name':'Viora'},
                                'cameras': [{'id':'00000001','name':'Реальная камера','recorderId':'local','enabled':True,'online':True,'rights':['view','archive','manage'],'rec':{'state':'off'}}],
                                'recorders': [{'id':'local','name':'Viora'}], 'problems': [], 'liveLimit': 8})
        elif path.endswith('/days'):
            route.fulfill(json={'days': []})
        elif path.endswith('/nvr'):
            route.fulfill(json={'supported': False})
        elif '/live' in path:
            route.fulfill(json={'ok': True, 'url': '/fake.m3u8'})
        elif path.endswith('/snapshot.jpg'):
            route.fulfill(status=404)
        else:
            route.fulfill(json={})
    page.route('**/api/**', api)
    page.route('**/fake.m3u8', lambda route: route.fulfill(status=404))
    page.goto(base + '#live')
    page.locator('.vd-layout').wait_for()
    assert page.locator('.vf').count() == 0
    page.evaluate("location.hash = '#settings'")
    page.wait_for_function("location.hash === '#settings'")
    page.evaluate("location.hash = '#live?demo=mosaic'")
    page.locator('.vf-mosaic .vf-card').first.wait_for()
    assert page.locator('.vf-demo-badge').is_visible()
    page.get_by_role('button', name='Выключить демо', exact=True).click()
    page.locator('.vd-layout').wait_for()
    assert page.locator('.vf').count() == 0
    assert not errors, errors
    context.close()
    browser.close()
    print('ok desktop preserved with real camera', engine.name)


def main():
    with tempfile.TemporaryDirectory(prefix='viora-feed-test-') as tmp:
        web = Path(tmp) / 'web'
        shutil.copytree(ROOT / 'web', web, ignore=shutil.ignore_patterns('node_modules', '.bundle.jsx', 'app.js', '__pycache__'))
        bundle = web / 'bundle.jsx'
        bundle.write_text('\n'.join(p.read_text() for p in sorted((web / 'src').glob('*.jsx'))))
        babel = ROOT / 'web' / 'node_modules' / '.bin' / 'babel'
        subprocess.run([str(babel), str(bundle), '--presets=@babel/preset-react', '--minified', '--no-comments', '-o', str(web / 'app.js')], cwd=ROOT / 'web', check=True)
        http = ThreadingHTTPServer(('127.0.0.1', 0), partial(Quiet, directory=str(web)))
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        shots = Path(os.environ.get('VIORA_FEED_SHOTS', tmp))
        shots.mkdir(parents=True, exist_ok=True)
        try:
            with sync_playwright() as pw:
                for engine in [pw.chromium, pw.webkit]:
                    run(engine, f'http://127.0.0.1:{http.server_port}/', shots)
                    direct_link(engine, f'http://127.0.0.1:{http.server_port}/', shots)
                    direct_link(engine, f'http://127.0.0.1:{http.server_port}/', shots, 360, 800)
                    direct_link(engine, f'http://127.0.0.1:{http.server_port}/', shots, 1440, 900)
                    desktop_preservation(engine, f'http://127.0.0.1:{http.server_port}/')
        finally:
            http.shutdown()
            http.server_close()
            thread.join()


if __name__ == '__main__':
    main()
