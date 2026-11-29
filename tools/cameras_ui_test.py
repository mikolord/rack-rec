"""Camera management and discovery UI in a disposable browser when available."""
import os

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print('SKIP cameras UI: Playwright is not installed')
    raise SystemExit(0)

from srvtest import TestServer


def check(label, condition):
    print(('ok   ' if condition else 'FAIL ') + label)
    if not condition:
        raise AssertionError(label)


with sync_playwright() as playwright:
    engine = getattr(playwright, os.environ.get('RR_UI_ENGINE', 'chromium'))
    if not os.path.isfile(engine.executable_path):
        print('SKIP cameras UI: browser is not installed')
        raise SystemExit(0)
    with TestServer() as server:
        server.call('POST', '/api/cameras', {'name': 'Test One', 'url': 'demo://test'})
        browser = engine.launch(headless=True)
        context = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True,
                                      service_workers='block', color_scheme='dark', user_agent='Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)')
        jar = next(h.cookiejar for h in server.op.handlers if hasattr(h, 'cookiejar'))
        cookie = next(iter(jar))
        context.add_cookies([{'name': cookie.name, 'value': cookie.value, 'url': server.base}])
        page = context.new_page()
        page_errors = []
        page.on('pageerror', lambda error: page_errors.append(str(error)))
        searches = []
        crowd = {'enabled': False}

        def state(route):
            response = route.fetch()
            payload = response.json()
            for cam in payload.get('cameras', []):
                cam['host'] = '192.0.2.4'
            if crowd['enabled'] and payload.get('cameras'):
                original = payload['cameras'][0]
                payload['cameras'].extend(dict(original, id=f'{i:08x}', name=f'Test {i}') for i in range(1, 10))
            route.fulfill(response=response, json=payload)

        def discover(route):
            items = [
                {'ip': '192.0.2.4', 'brand': 'Already Added', 'activated': True},
                {'ip': '192.0.2.4', 'brand': 'Already Activated', 'activated': False},
            ]
            if searches:
                items.append({'ip': '192.0.2.5', 'brand': 'New Camera', 'activated': True})
            route.fulfill(json={'running': False, 'finished': 1 if searches else 0, 'items': items, 'auto': []})

        def start(route):
            searches.append(True)
            route.fulfill(json={'ok': True})

        page.route('**/api/state', state)
        page.route('**/api/discover', discover)
        page.route('**/api/discover/start', start)
        page.goto(server.base + '/#cameras')
        more = page.get_by_role('button', name='Действия: Test One')
        more.wait_for()
        check('connected camera in its own panel', page.get_by_role('region', name='Подключённые камеры').count() == 1)
        check('add and discovery in a separate panel', page.get_by_role('region', name='Добавить камеры').count() == 1)
        check('camera actions initially collapsed', more.get_attribute('aria-expanded') == 'false' and page.locator('.cam-connected-row').get_by_role('button', name='Настройки').count() == 0)
        check('no new scan on opening tab', not searches)
        check('connected devices excluded from discovery', page.get_by_text('Already Added').count() == 0 and page.get_by_text('Already Activated').count() == 0)
        more.click()
        check('camera actions expand in the card', more.get_attribute('aria-expanded') == 'true' and page.locator('.cam-action-buttons').is_visible())
        check('watch, settings and power available', page.locator('.cam-action-buttons').get_by_role('button').count() == 3)
        page.locator('.cam-connected-row .cam-power').click()
        page.wait_for_function("document.querySelector('.cam-connected-row')?.classList.contains('disabled')")
        check('power action still works', page.locator('.cam-connected-row .cam-power').get_attribute('aria-pressed') == 'false')
        more.click()
        check('camera actions collapse again', more.get_attribute('aria-expanded') == 'false')
        page.get_by_role('button', name='Найти камеры').click()
        page.get_by_text('New Camera').wait_for()
        check('button starts search and shows new camera', len(searches) == 1 and page.get_by_text('New Camera').count() == 1)
        check('already connected camera remains hidden after scan', page.get_by_text('Already Added').count() == 0)
        check('manual add and IP entry remain available', page.get_by_role('button', name='Вручную').is_visible() and page.get_by_placeholder('IP-адрес камеры').count() == 1)
        page.get_by_role('button', name='Демо PTZ').click()
        stage = page.locator('.cg-demo-stage')
        stage.wait_for()
        rect = stage.bounding_box()
        x, y = rect['x'] + rect['width'] * .45, rect['y'] + rect['height'] * .5
        page.mouse.move(x, y)
        page.mouse.down()
        page.wait_for_timeout(650)
        check('long press reveals PTZ joystick', page.locator('.cg-pad').is_visible())
        page.mouse.move(x + 30, y, steps=3)
        page.wait_for_timeout(320)
        check('demo joystick changes the picture', 'translate(0px, 0px)' not in page.locator('.cg-demo-picture').get_attribute('style'))
        page.mouse.move(rect['x'] + rect['width'] - 4, y)
        page.mouse.up()
        check('drag to edge pins joystick', page.locator('.cg-pinned').is_visible())
        page.get_by_role('button', name='Увеличить цифровой зум').click()
        page.wait_for_function("document.querySelector('.cg-demo-picture').style.transform.includes('scale(1.5)')")
        check('digital zoom changes demo picture', 'scale(1.5)' in page.locator('.cg-demo-picture').get_attribute('style'))
        page.get_by_role('button', name='Закрыть управление').click()
        check('pinned controls close', page.locator('.cg-pad').count() == 0)
        page.get_by_role('button', name='Закрыть демо').click()
        page.get_by_role('button', name='Демо зума').click()
        rect = page.locator('.cg-demo-stage').bounding_box()
        page.mouse.move(rect['x'] + rect['width'] / 2, rect['y'] + rect['height'] / 2)
        page.mouse.down()
        page.wait_for_timeout(600)
        check('zoom-only demo has no PTZ joystick', page.locator('.cg-pad').count() == 0 and page.locator('.cg-tools').is_visible())
        page.mouse.up()
        page.get_by_role('button', name='Увеличить цифровой зум').click()
        page.wait_for_function("document.querySelector('.cg-demo-picture').style.transform.includes('scale(1.5)')")
        check('zoom can be changed after release', 'scale(1.5)' in page.locator('.cg-demo-picture').get_attribute('style'))
        page.get_by_role('button', name='Закрыть управление').click()
        page.evaluate('window.__scrollCalls=0; window.__originalScroll=window.scrollBy; window.scrollBy=()=>window.__scrollCalls++')
        rect = page.locator('.cg-demo-stage').bounding_box()
        x, y = rect['x'] + rect['width'] / 2, rect['y'] + rect['height'] * .7
        page.mouse.move(x,y)
        page.mouse.down()
        page.mouse.move(x,y-40,steps=4)
        page.mouse.up()
        check('vertical scrolling remains available over the picture', page.evaluate('window.__scrollCalls > 0'))
        page.evaluate('window.scrollBy=window.__originalScroll')
        page.get_by_role('button', name='Закрыть демо').click()
        check('unsupported light control is hidden', page.evaluate("!hasCameraLight({}, {ok:true, aux:[], relays:[{token:'unknown'}]})"))
        check('reported light control is available', page.evaluate("hasCameraLight({}, {ok:true, aux:[{name:'Подсветка',state:'on',cmd:'test'}], relays:[]})"))
        check('unrelated auxiliary commands are not light', page.evaluate("cameraLightPairs({}, {aux:[{name:'Дворник',state:'on',cmd:'test'}], relays:[]}).length === 0"))
        page.evaluate("""() => {
            window.__testCalls = []; window.__originalApi = window.api;
            window.api = (method, path, body) => { window.__testCalls.push(body); return new Promise(resolve => setTimeout(() => resolve({ok:true}), 120)); };
            const root = document.createElement('div'); root.id = 'gesture-test';
            root.style.cssText = 'position:fixed;left:0;top:0;width:360px;height:200px;z-index:100;background:#222';
            document.body.appendChild(root);
            ReactDOM.render(React.createElement(CameraGesture, {cam:{id:'00000001',rights:['manage']},ptz:true,onZoom:()=>{}}),root);
        }""")
        layer = page.locator('#gesture-test .cg-layer')
        layer.wait_for()
        rect = layer.bounding_box()
        x, y = rect['x'] + 100, rect['y'] + 100
        page.mouse.move(x, y)
        page.mouse.down()
        page.wait_for_timeout(600)
        page.mouse.move(x + 30, y, steps=3)
        page.wait_for_timeout(250)
        page.mouse.up()
        count = page.evaluate('window.__testCalls.length')
        page.wait_for_timeout(700)
        check('PTZ commands are short and stop after release', count > 0 and page.evaluate("window.__testCalls.every(c => c.op === 'move' && c.seconds <= .35)") and page.evaluate('window.__testCalls.length') == count)
        page.evaluate("""() => { const root=document.getElementById('gesture-test'); ReactDOM.unmountComponentAtNode(root); root.remove(); window.api=window.__originalApi; }""")
        page.evaluate("""() => {
            window.__testCalls = []; window.__originalApi = window.api; window.__originalLiveVideo = window.LiveVideo;
            window.api = (method, path, body) => { if (method === 'GET' && path.endsWith('/ptz')) return Promise.resolve({ptz:true}); window.__testCalls.push(body); return Promise.resolve({ok:true}); };
            window.LiveVideo = () => React.createElement('div', null, 'test video');
            const root=document.createElement('div'); root.id='nvr-gesture-test'; root.style.cssText='position:fixed;left:0;top:0;width:360px;height:200px;z-index:100'; document.body.appendChild(root);
            const cam={id:'00000001',name:'test',enabled:true,demo:false,rights:['manage']};
            ReactDOM.render(React.createElement(NvrCell,{cam,box:{x:0,y:0,w:1,h:1},sel:true,drag:false,live:true,single:true,onDown:()=>{},onUp:()=>{}}),root);
        }""")
        layer = page.locator('#nvr-gesture-test .cg-layer')
        layer.wait_for()
        page.wait_for_timeout(100)
        rect = layer.bounding_box()
        x, y = rect['x'] + 100, rect['y'] + 100
        page.mouse.move(x, y)
        page.mouse.down()
        page.wait_for_timeout(600)
        check('open live camera shows PTZ joystick', page.locator('#nvr-gesture-test .cg-pad').is_visible())
        page.mouse.move(x + 30, y)
        page.wait_for_timeout(150)
        page.mouse.up()
        check('open live camera sends PTZ movement', page.evaluate("window.__testCalls.some(c => c && c.op === 'move')"))
        page.locator('#nvr-gesture-test').get_by_role('button', name='Увеличить цифровой зум').click()
        page.wait_for_function("document.querySelector('#nvr-gesture-test .nvr-gesture-media').style.transform.includes('scale(1.5)')")
        check('digital zoom affects live camera picture', page.locator('#nvr-gesture-test .nvr-gesture-media').evaluate("el => el.style.transform.includes('scale(1.5)')"))
        page.evaluate("""() => { const root=document.getElementById('nvr-gesture-test'); ReactDOM.unmountComponentAtNode(root); root.remove(); window.api=window.__originalApi; window.LiveVideo=window.__originalLiveVideo; }""")
        page.evaluate("""() => {
            window.__originalApi=window.api; window.__originalLiveVideo=window.LiveVideo;
            window.api=()=>Promise.resolve({ptz:false}); window.LiveVideo=()=>React.createElement('div',null,'test video');
            const root=document.createElement('div'); root.id='wall-test'; root.style.cssText='position:fixed;left:0;top:0;width:360px;z-index:100'; document.body.appendChild(root);
            const cams=[{id:'00000001',name:'one',enabled:true,demo:true},{id:'00000002',name:'two',enabled:true,demo:true}];
            ReactDOM.render(React.createElement(NvrWall,{cams,sel:'00000001',setSel:()=>{},single:true,setSingle:()=>{},live:true,quality:'sub',tick:0,sizes:[],wallRef:React.createRef()}),root);
        }""")
        layer = page.locator('#wall-test .cg-layer').first
        layer.wait_for()
        rect = layer.bounding_box()
        x, y = rect['x'] + rect['width'] * .8, rect['y'] + rect['height'] * .5
        page.mouse.move(x,y)
        page.mouse.down()
        page.mouse.move(x-100,y,steps=4)
        page.mouse.up()
        page.wait_for_function("document.querySelector('#wall-test .nvr-pages').scrollLeft > 0")
        check('camera swipe still works with the gesture layer', page.locator('#wall-test .nvr-pages').evaluate('(el) => el.scrollLeft > 0'))
        page.evaluate("""() => {const root=document.getElementById('wall-test'); ReactDOM.unmountComponentAtNode(root); root.remove(); window.api=window.__originalApi; window.LiveVideo=window.__originalLiveVideo;}""")
        page.evaluate("""() => {
            window.__originalApi=window.api;
            window.api = (method,path) => Promise.resolve(path.endsWith('/light') ? (path.includes('00000002') ? {ok:true,ircut:{mode:'AUTO',modes:['AUTO','ON','OFF']},aux:[{name:'Подсветка',state:'on',cmd:'on'},{name:'Подсветка',state:'off',cmd:'off'},{name:'Дворник',state:'on',cmd:'wiper'}],relays:[{token:'unknown'}]} : {ok:true,aux:[],relays:[{token:'unknown'}]}) : {ptz:false});
            const root=document.createElement('div'); root.id='nvr-page-test'; document.body.appendChild(root);
            window.__showNvr = id => { const cam={id,name:'Camera',enabled:true,demo:true,rights:['view','manage']};
              ReactDOM.render(React.createElement(NvrPage,{name:'Test',cams:[cam],favs:[],toggleFav:()=>{},sel:id,setSel:()=>{},single:false,setSingle:()=>{},onClose:()=>{},onEdit:()=>{},onRecSettings:()=>{},onSwap:()=>{},admin:true,paused:false,live:false,sizes:[]}),root); };
            window.__showNvr('00000001');
        }""")
        page.locator('.nvr-full').wait_for()
        page.wait_for_timeout(150)
        check('live camera list actions are icons only', page.locator('.nvr-rbtns .nvr-chip').count() == 2 and page.locator('.nvr-rbtns .nvr-chip span').count() == 0)
        check('light button hidden for unsupported camera', page.locator('.nvr-acts button').filter(has_text='Свет').count() == 0)
        page.evaluate("window.__showNvr('00000002')")
        page.locator('.nvr-acts button').filter(has_text='Свет').wait_for()
        page.locator('.nvr-acts button').filter(has_text='Свет').click()
        page.get_by_text('Режим изображения').wait_for()
        check('supported light presents clear modes', page.get_by_text('Авто — камера сама выбирает день или ночь.').is_visible() and page.get_by_role('button', name='Включить', exact=True).is_visible())
        check('unrelated relay and wiper hidden in light panel', page.get_by_text('Дворник').count() == 0 and page.get_by_text('Реле unknown').count() == 0)
        page.evaluate("""() => {const root=document.getElementById('nvr-page-test'); ReactDOM.unmountComponentAtNode(root); root.remove(); window.api=window.__originalApi;}""")
        crowd['enabled'] = True
        page.reload()
        page.get_by_role('button', name='Действия: Test One').wait_for()
        check('connected camera list scrolls inside its panel', page.locator('.cam-connected-list').evaluate('(el) => el.scrollHeight > el.clientHeight'))
        page.get_by_role('button', name='Показать камеры списком').click()
        check('compact view hides previews', page.locator('.cam-connected-row .cam-thumb-btn').count() == 0)
        page.reload()
        page.get_by_role('button', name='Показать камеры с превью').wait_for()
        check('camera view preference is saved', page.locator('.cam-connected-row .cam-thumb-btn').count() == 0)
        page.get_by_role('button', name='Показать камеры с превью').click()
        check('preview view can be restored', page.locator('.cam-connected-row .cam-thumb-btn').count() == 10)
        check('no horizontal overflow', not page.evaluate('document.documentElement.scrollWidth > innerWidth'))
        if os.environ.get('RR_CAMERA_SCREENSHOT'):
            page.screenshot(path=os.environ['RR_CAMERA_SCREENSHOT'], full_page=True)
        check('no uncaught browser errors', not page_errors)
        browser.close()
print('ВСЁ OK')
