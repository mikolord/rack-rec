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


def drag(page, target, x, y, dx, dy, hold=0):
    # Mobile WebKit emulates taps but does not deliver mouse drags to the page.
    if page.context.browser.browser_type.name == 'webkit':
        def pointer(kind, px, py):
            target.evaluate("""(el, [type, x, y]) => {
              el.dispatchEvent(new PointerEvent(type, {bubbles:true, cancelable:true,
                pointerId:1, pointerType:'touch', clientX:x, clientY:y}));
            }""", [kind, px, py])
        pointer('pointerdown', x, y)
        pointer('pointermove', x + dx, y + dy)
        if hold:
            page.wait_for_timeout(hold)
        pointer('pointerup', x + dx, y + dy)
    else:
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + dx, y + dy, steps=4)
        if hold:
            page.wait_for_timeout(hold)
        page.mouse.up()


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
        page.evaluate("""() => { window.__touchSwipe=(el, distance) => {
          const fire=(type,y)=>{ const t={identifier:1,target:el,clientX:100,clientY:y}, e=new Event(type,{bubbles:true,cancelable:true});
            Object.defineProperty(e,'touches',{value:type==='touchend'?[]:[t]}); Object.defineProperty(e,'changedTouches',{value:[t]}); el.dispatchEvent(e); };
          fire('touchstart',100); fire('touchmove',100+distance);
          const moving=(el.closest('.sheet') || el.closest('.pop-stack')).style.transform;
          fire('touchend',100+distance); return moving;
        }; }""")
        page.get_by_role('button', name='Вручную').wait_for()
        page.evaluate("() => { window.__oldMinHeight=document.body.style.minHeight; document.body.style.minHeight='2500px'; window.scrollTo(0, 100); }")
        page.wait_for_function('window.scrollY > 0')
        page.get_by_role('button', name='Вручную').tap()
        page.locator('.sheet-drag').wait_for()
        page.evaluate("window.__lockY = -parseFloat(document.body.style.top || '0')")
        check('background page locked while sheet is open', page.evaluate("document.body.style.position === 'fixed' && document.documentElement.style.overflow === 'hidden'"))
        page.evaluate("""() => { const host=document.createElement('div'); host.id='nested-pop'; document.body.appendChild(host);
          window.__nestedRoot=ReactDOM.createRoot(host); window.__nestedRoot.render(React.createElement(Select,{value:'a',options:[['a','One']],onChange:()=>{},title:'Choice'})); }""")
        page.locator('#nested-pop .sel').evaluate('el => el.click()')
        page.locator('.pop-stack').wait_for()
        page.locator('.pop-cancel').evaluate('el => el.click()')
        page.locator('.pop-stack').wait_for(state='detached')
        check('closing nested menu keeps background locked', page.evaluate("document.body.style.position === 'fixed'"))
        page.evaluate("() => { window.__nestedRoot.unmount(); document.getElementById('nested-pop').remove(); }")
        moved = page.locator('.sheet-drag').evaluate("el => window.__touchSwipe(el, 40)")
        check('sheet follows finger during touch', '40px' in moved)
        page.wait_for_timeout(250)
        check('short sheet swipe stays open', page.locator('.sheet').count() == 1)
        page.locator('.sheet h3 span').evaluate("el => window.__touchSwipe(el, 120)")
        page.locator('.sheet').wait_for(state='detached')
        check('sheet closes from its title with touch', page.locator('.sheet').count() == 0)
        check('page lock restores scroll position on close', page.evaluate("document.body.style.position !== 'fixed' && Math.abs(window.scrollY - window.__lockY) < 3"))
        page.evaluate("() => { document.body.style.minHeight=window.__oldMinHeight; window.scrollTo(0,0); }")
        page.evaluate("""() => { const host=document.createElement('div'); host.id='pop-test'; document.body.appendChild(host);
          window.__popRoot=ReactDOM.createRoot(host);
          window.__popRoot.render(React.createElement(Select,{value:'a',options:[['a','One'],['b','Two']],onChange:()=>{},title:'Тип записи'})); }""")
        page.locator('#pop-test .sel').evaluate('el => el.click()')
        page.locator('.pop-title').wait_for()
        moved = page.locator('.pop-title').evaluate("el => window.__touchSwipe(el, 120)")
        check('action menu follows finger', '120px' in moved)
        page.locator('.pop-stack').wait_for(state='detached')
        check('action menu closes from title', page.locator('.pop-stack').count() == 0)
        page.evaluate("""() => { window.__popRoot.render(React.createElement(DateField,{value:'2026-11-20',onChange:()=>{},title:'День записи'})); }""")
        page.locator('#pop-test .sel').evaluate('el => el.click()')
        page.locator('.pop-drag').wait_for()
        page.locator('.pop-drag').evaluate("el => window.__touchSwipe(el, 120)")
        page.locator('.pop-stack').wait_for(state='detached')
        check('calendar closes from handle', page.locator('.pop-stack').count() == 0)
        page.evaluate("() => { window.__popRoot.unmount(); document.getElementById('pop-test').remove(); }")
        more = page.get_by_role('button', name='Действия: Test One')
        more.wait_for()
        check('connected camera in its own panel', page.get_by_role('region', name='Подключённые камеры').count() == 1)
        check('add and discovery in a separate panel', page.get_by_role('region', name='Добавить камеры').count() == 1)
        check('camera actions initially collapsed', more.get_attribute('aria-expanded') == 'false' and page.locator('.cam-connected-row').get_by_role('button', name='Настройки').count() == 0)
        check('no new scan on opening tab', not searches)
        check('connected devices excluded from discovery', page.get_by_text('Already Added').count() == 0 and page.get_by_text('Already Activated').count() == 0)
        more.tap()
        check('camera actions expand in the card', more.get_attribute('aria-expanded') == 'true' and page.locator('.cam-action-buttons').is_visible())
        check('watch, settings and power available', page.locator('.cam-action-buttons').get_by_role('button').count() == 3)
        page.locator('.cam-connected-row .cam-power').tap()
        page.wait_for_function("document.querySelector('.cam-connected-row')?.classList.contains('disabled')")
        check('power action still works', page.locator('.cam-connected-row .cam-power').get_attribute('aria-pressed') == 'false')
        more.tap()
        check('camera actions collapse again', more.get_attribute('aria-expanded') == 'false')
        page.get_by_role('button', name='Найти камеры').tap()
        page.get_by_text('New Camera').wait_for()
        check('button starts search and shows new camera', len(searches) == 1 and page.get_by_text('New Camera').count() == 1)
        check('already connected camera remains hidden after scan', page.get_by_text('Already Added').count() == 0)
        check('manual add and IP entry remain available', page.get_by_role('button', name='Вручную').is_visible() and page.get_by_placeholder('IP-адрес камеры').count() == 1)
        check('temporary demo buttons are removed', page.locator('.cam-demos').count() == 0)
        page.evaluate("""() => { const host=document.createElement('div'); document.body.appendChild(host);
          window.__gestureDemoRoot=ReactDOM.createRoot(host);
          window.__gestureDemoRoot.render(React.createElement(GestureDemo,{kind:'zoom',onClose:()=>window.__gestureDemoRoot.unmount()})); }""")
        page.locator('.cg-demo-stage').wait_for()
        page.wait_for_timeout(150)
        page.evaluate("""() => {
          const el=document.querySelector('.cg-layer');
          const fire=(type,id,x)=>el.dispatchEvent(new PointerEvent(type,{bubbles:true,cancelable:true,pointerId:id,pointerType:'touch',clientX:x,clientY:100}));
          fire('pointerdown',1,100); fire('pointerdown',2,200); fire('pointermove',2,300); fire('pointerup',2,300); fire('pointerup',1,100);
        }""")
        page.wait_for_function("document.querySelector('.cg-demo-picture').style.transform.includes('scale(2)')")
        check('pinch zooms the demo', page.locator('.cg-demo-picture').evaluate("el => el.style.transform.includes('scale(2)')"))
        check('zoom does not animate behind the finger', page.locator('.cg-demo-picture').evaluate("el => getComputedStyle(el).transitionDuration === '0s'"))
        pan_before = page.locator('.cg-demo-picture').get_attribute('style')
        page.locator('.cg-demo-stage .cg-layer').evaluate("""el => {
          el.setPointerCapture=()=>{}; const r=el.getBoundingClientRect();
          const f=(type,x,y)=>el.dispatchEvent(new PointerEvent(type,{bubbles:true,cancelable:true,pointerId:22,pointerType:'touch',clientX:r.left+x,clientY:r.top+y}));
          f('pointerdown',120,80); f('pointermove',80,50); f('pointerup',80,50);
        }""")
        page.wait_for_function("before => document.querySelector('.cg-demo-picture').getAttribute('style') !== before", arg=pan_before)
        check('enlarged image can be dragged', page.locator('.cg-demo-picture').get_attribute('style') != pan_before)
        check('zoom buttons and long-press joystick are gone', page.locator('.cg-tools, .cg-pad').count() == 0)
        page.get_by_role('button', name='Закрыть демо').tap()
        check('unsupported light control is hidden', page.evaluate("!hasCameraLight({}, {ok:true, aux:[], relays:[{token:'unknown'}]})"))
        check('reported light control is available', page.evaluate("hasCameraLight({}, {ok:true, aux:[{name:'Подсветка',state:'on',cmd:'test'}], relays:[]})"))
        page.evaluate("""() => {
          window.__testCalls=[]; window.__originalApi=window.api;
          window.api=(method,path,body)=>{ window.__testCalls.push(body); return Promise.resolve(body.op==='zoom_status' ? {ok:true,position:0} : {ok:true}); };
          const root=document.createElement('div'); root.id='gesture-test'; root.style.cssText='position:fixed;left:0;top:0;width:360px;height:200px;z-index:100'; document.body.appendChild(root);
          ReactDOM.render(React.createElement(CameraGesture,{cam:{id:'00000001',rights:['manage']},ptz:{ptz:true,zoom_range:[0,1]},onZoom:z=>window.__zoom=z}),root);
        }""")
        page.wait_for_function("window.__testCalls.some(c => c.op === 'zoom_status')")
        page.wait_for_timeout(100)
        page.evaluate("""() => {
          const el=document.querySelector('#gesture-test .cg-layer');
          const fire=(type,id,x)=>el.dispatchEvent(new PointerEvent(type,{bubbles:true,cancelable:true,pointerId:id,pointerType:'touch',clientX:x,clientY:100}));
          fire('pointerdown',1,100); fire('pointerdown',2,200); fire('pointermove',2,300); fire('pointerup',2,300); fire('pointerup',1,100);
        }""")
        page.wait_for_timeout(100)
        check('pinch moves optical zoom first', page.evaluate("window.__testCalls.some(c => c.op === 'zoom_absolute' && c.position === 1) && window.__zoom === 1"))
        page.evaluate("""() => {
          const el=document.querySelector('#gesture-test .cg-layer');
          const fire=(type,id,x)=>el.dispatchEvent(new PointerEvent(type,{bubbles:true,cancelable:true,pointerId:id,pointerType:'touch',clientX:x,clientY:100}));
          fire('pointerdown',1,100); fire('pointerdown',2,200); fire('pointermove',2,300); fire('pointerup',2,300); fire('pointerup',1,100);
        }""")
        page.wait_for_function('window.__zoom === 2')
        check('digital zoom follows optical maximum', page.evaluate('window.__zoom === 2'))
        page.evaluate("""() => { const root=document.getElementById('gesture-test'); ReactDOM.unmountComponentAtNode(root); root.remove(); window.api=window.__originalApi; }""")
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
        drag(page, layer, x, y, -100, 0)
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
        page.evaluate("""() => { const id='00000002'; const cam={id,name:'Camera',enabled:true,demo:true,rights:['view','manage']};
          ReactDOM.render(React.createElement(NvrPage,{name:'Test',cams:[cam],favs:[],toggleFav:()=>{},sel:id,setSel:()=>{},single:true,setSingle:()=>{},onClose:()=>{},onEdit:()=>{},onRecSettings:()=>{},onSwap:()=>{},admin:true,paused:false,live:false,sizes:[]}),document.getElementById('nvr-page-test')); }""")
        quality = page.locator('.nvr-tools .nvr-q')
        initial = quality.inner_text()
        quality.tap()
        check('first quality tap changes quality only', quality.inner_text() != initial and page.locator('.nvr-panel').count() == 0)
        page.evaluate("window.__showNvr('00000001')")
        page.wait_for_timeout(150)
        check('live camera list actions are icons only', page.locator('.nvr-rbtns .nvr-chip').count() == 2 and page.locator('.nvr-rbtns .nvr-chip span').count() == 0)
        check('light button hidden for unsupported camera', page.locator('.nvr-acts button').filter(has_text='Свет').count() == 0)
        page.evaluate("window.__showNvr('00000002')")
        page.locator('.nvr-acts button').filter(has_text='Свет').wait_for()
        page.locator('.nvr-acts button').filter(has_text='Свет').tap()
        page.get_by_text('Режим изображения').wait_for()
        check('supported light presents clear modes', page.get_by_text('Авто — камера сама выбирает день или ночь.').is_visible() and page.get_by_role('button', name='Включить', exact=True).is_visible())
        check('unrelated relay and wiper hidden in light panel', page.get_by_text('Дворник').count() == 0 and page.get_by_text('Реле unknown').count() == 0)
        page.evaluate("""() => {const root=document.getElementById('nvr-page-test'); ReactDOM.unmountComponentAtNode(root); root.remove(); window.api=window.__originalApi;}""")
        page.evaluate("""() => {
          window.__originalApi=window.api;
          const now=Date.now()/1000;
          window.api=()=>Promise.resolve({events:[{id:'abcdef000001',t:now-30,end:now-10,kind:'motion',cam:'00000001',snap:true,data:{}},{id:'abcdef000002',t:now-86400,kind:'offline',cam:'00000001',snap:false,data:{}}]});
          const root=document.createElement('div'); root.id='events-test'; root.style.cssText='position:fixed;inset:0;overflow:auto;background:#111;z-index:10';document.body.appendChild(root);
          ReactDOM.render(React.createElement(EventsTab,{s:{cameras:[{id:'00000001',name:'Test camera',host:'192.0.2.1'}]},onArchive:(id,t)=>window.__eventArchive=id}),root);
        }""")
        event_root = page.locator('#events-test')
        event_root.get_by_text('Test camera').wait_for()
        check('events grouped by day and camera', event_root.locator('.ev-day').count() == 2 and event_root.locator('.ev-group-head').count() == 1)
        check('event actions hidden until selected', event_root.locator('.ev-entry-actions').count() == 0)
        event_root.locator('.ev-group-head').tap()
        check('camera expands event list', event_root.locator('.ev-entry-head').count() == 1)
        event_root.locator('.ev-entry-head').tap()
        check('event actions appear on selection', event_root.get_by_role('button', name='В архив').is_visible() and event_root.get_by_text('Скачать').is_visible())
        event_root.get_by_role('button', name='Снимок').tap()
        page.locator('.ev-preview .cg-layer').evaluate("""el => {
          el.setPointerCapture=()=>{}; const r=el.getBoundingClientRect();
          const f=(type,id,x)=>el.dispatchEvent(new PointerEvent(type,{bubbles:true,cancelable:true,pointerId:id,pointerType:'touch',clientX:r.left+x,clientY:r.top+r.height/2}));
          f('pointerdown',21,100); f('pointerdown',22,200); f('pointermove',22,300); f('pointerup',22,300); f('pointerup',21,100);
        }""")
        page.wait_for_function("document.querySelector('.ev-big').style.transform.includes('scale(2)')")
        check('event image supports pinch zoom', page.locator('.ev-big').evaluate("el => el.style.transform.includes('scale(2)')"))
        page.get_by_role('button', name='Закрыть снимок').tap()
        event_root.get_by_role('button', name='В архив').tap()
        check('event opens the camera archive', page.evaluate("window.__eventArchive === '00000001'"))
        photo_height = event_root.locator('.ev-group-head').bounding_box()['height']
        event_root.get_by_role('button', name='Показать события списком').tap()
        check('compact event view hides thumbnails', event_root.locator('.ev-group-head img, .ev-entry-head img').count() == 0)
        check('compact event group is thinner', event_root.locator('.ev-group-head').bounding_box()['height'] < photo_height)
        page.evaluate("""() => {const root=document.getElementById('events-test'); ReactDOM.unmountComponentAtNode(root); root.remove(); window.api=window.__originalApi;}""")
        page.evaluate("""() => {
          window.__originalApi=window.api; window.__ptzCalls=[]; window.__ptzActive=0; window.__ptzMax=0;
          window.api=(method,path,body)=>{ window.__ptzCalls.push(body); window.__ptzActive++; window.__ptzMax=Math.max(window.__ptzMax,window.__ptzActive); return new Promise(resolve=>setTimeout(()=>{window.__ptzActive--;resolve({ok:true});},100)); };
          const root=document.createElement('div'); root.id='ptz-stick-test'; root.style.cssText='position:fixed;left:0;top:0;width:300px;height:300px;z-index:100';document.body.appendChild(root);
          ReactDOM.render(React.createElement(Ptz,{cam:{id:'00000001'},info:{ptz:true,presets:[]},setInfo:()=>{}}),root);
        }""")
        stick = page.locator('#ptz-stick-test .ptz-stick')
        stick.wait_for()
        rect = stick.bounding_box()
        x, y = rect['x'] + rect['width']/2, rect['y'] + rect['height']/2
        drag(page, stick, x, y, 45, -15, hold=260)
        count = page.evaluate('window.__ptzCalls.length')
        page.wait_for_timeout(350)
        check('PTZ stick sends bounded movement without overlapping', count > 0 and page.evaluate("window.__ptzMax === 1 && window.__ptzCalls.every(c => c.op === 'move' && c.seconds <= .35 && c.x > 0)") )
        check('PTZ stick sends no new commands after release', page.evaluate('window.__ptzCalls.length') == count)
        page.evaluate("""() => {const root=document.getElementById('ptz-stick-test'); ReactDOM.unmountComponentAtNode(root); root.remove(); window.api=window.__originalApi;}""")
        page.evaluate("""() => {
          window.__originalApi=window.api; window.__originalLiveVideo=window.LiveVideo;
          window.api=()=>Promise.resolve({ptz:false}); window.LiveVideo=({cam})=>React.createElement('div',{'data-live-camera':cam.id},'live');
          const root=document.createElement('div'); root.id='selection-test'; document.body.appendChild(root);
          const cams=[{id:'00000001',name:'First',enabled:true,demo:true},{id:'00000002',name:'Second',enabled:true,demo:true}];
          function Harness(){ const [sel,setSel]=React.useState(cams[0].id); return React.createElement(NvrPage,{name:'Test',cams,favs:[],toggleFav:()=>{},sel,setSel,single:true,setSingle:()=>{},onClose:()=>{},onEdit:()=>{},onRecSettings:()=>{},onSwap:()=>{},admin:true,paused:false,live:true,sizes:[]}); }
          ReactDOM.render(React.createElement(Harness),root);
        }""")
        check('next camera starts in advance', page.locator('[data-live-camera="00000002"]').count() == 1)
        page.evaluate("window.__preloadedNode = document.querySelector('[data-live-camera=\"00000002\"]')")
        page.locator('.nvr-full .nvr-row').nth(1).tap()
        page.wait_for_timeout(250)
        check('choosing a camera changes the visible live page', page.locator('.nvr-pages').evaluate('(el) => Math.round(el.scrollLeft / el.clientWidth)') == 1 and page.locator('[data-live-camera="00000002"]').count() == 1)
        check('switching retains prepared video element', page.evaluate("window.__preloadedNode === document.querySelector('[data-live-camera=\"00000002\"]')"))
        page.evaluate("""() => {const root=document.getElementById('selection-test'); ReactDOM.unmountComponentAtNode(root); root.remove(); window.api=window.__originalApi; window.LiveVideo=window.__originalLiveVideo;}""")
        page.evaluate("""() => {
          window.__origHls=window.useHls; window.__origSetInterval=window.setInterval; window.__origClearInterval=window.clearInterval; window.__origNow=Date.now;
          window.__fakeNow=100000; Date.now=()=>window.__fakeNow; window.__watch=null;
          window.setInterval=(f,ms)=>ms===5000 ? (window.__watch=f,999999) : window.__origSetInterval(f,ms);
          window.clearInterval=id=>{if(id!==999999) window.__origClearInterval(id)};
          window.useHls=()=>{}; const root=document.createElement('div'); root.id='stall-test'; document.body.appendChild(root);
          function Harness(){const video=React.useRef(null), [st,setSt]=React.useState({phase:'starting',error:''});window.__stallPhase=st.phase;return React.createElement(LiveVideo,{video,cam:{id:'00000001',enabled:true},st,setSt,tick:0,setTick:()=>{},quality:'sub',muted:true});}
          ReactDOM.render(React.createElement(Harness),root);
        }""")
        page.wait_for_function('typeof window.__watch === "function"')
        check('loading indicator shown while live starts', page.locator('#stall-test .nvr-loading[role=status]').count() == 1)
        page.evaluate('window.__watch(); window.__fakeNow += 31000; window.__watch()')
        page.wait_for_function("window.__stallPhase === 'error'")
        check('stalled live video triggers recovery', page.evaluate("window.__stallPhase === 'error'"))
        page.evaluate("""() => {const root=document.getElementById('stall-test'); ReactDOM.unmountComponentAtNode(root); root.remove(); window.useHls=window.__origHls; window.setInterval=window.__origSetInterval; window.clearInterval=window.__origClearInterval; Date.now=window.__origNow;}""")
        page.evaluate("""() => {
          window.__origApiPatrol=window.api; window.__savedPatrol=null;
          const presets=[{token:'one',name:'Двор'},{token:'two',name:'Ворота'}];
          window.api=(method,path,body)=>{
            if(method==='GET' && path==='patrol') return Promise.resolve({routes:[],cameras:[{id:'00000001',name:'Тест',ptz:true,presets}],modes:[{id:'cycle',text:'По кругу'},{id:'back',text:'Туда-обратно'}]});
            if(method==='GET' && path==='patrol/plan') return Promise.resolve({plan:[]});
            if(method==='GET' && path.endsWith('/ptz')) return Promise.resolve({ptz:true,presets});
            if(method==='POST' && path==='patrol') {window.__savedPatrol=body;return Promise.resolve({ok:true});}
            return Promise.resolve({ok:true});
          };
          const root=document.createElement('div'); root.id='patrol-ui-test'; root.style.cssText='position:fixed;left:0;top:0;width:300px;height:300px;z-index:10';document.body.appendChild(root);
          ReactDOM.render(React.createElement(Ptz,{cam:{id:'00000001'},info:{ptz:true,presets:[]},setInfo:()=>{},admin:true}),root);
        }""")
        page.locator('#patrol-ui-test').get_by_role('button', name='Обход').tap()
        dialog = page.get_by_role('dialog', name='Обход · позиции камеры')
        dialog.get_by_role('button', name='+ Новый маршрут').tap()
        dialog.get_by_role('button', name='Двор', exact=True).tap()
        dialog.get_by_role('button', name='Ворота', exact=True).tap()
        check('patrol positions retain selection order', dialog.locator('.pz-step').count() == 2 and 'Двор' in dialog.locator('.pz-step').nth(0).inner_text())
        dialog.locator('.pz-step input').nth(0).fill('15')
        dialog.get_by_label('Название маршрута').fill('Ночной')
        dialog.get_by_label('Только по расписанию').tap()
        dialog.get_by_role('button', name='Сохранить', exact=True).tap()
        page.wait_for_function('window.__savedPatrol !== null')
        check('patrol sends camera, positions, durations and schedule', page.evaluate("window.__savedPatrol.cam === '00000001' && window.__savedPatrol.name === 'Ночной' && window.__savedPatrol.presets.join(',') === 'one,two' && window.__savedPatrol.holds.join(',') === '15,30' && window.__savedPatrol.schedule.days.length === 7"))
        dialog.get_by_role('button', name='Закрыть').tap()
        page.evaluate("""() => {const root=document.getElementById('patrol-ui-test'); ReactDOM.unmountComponentAtNode(root); root.remove(); window.api=window.__origApiPatrol;}""")
        page.evaluate("""() => {
          const root=document.createElement('div'); root.id='frame-test'; root.style.cssText='position:fixed;width:300px;height:180px;z-index:9';document.body.appendChild(root);
          window.__zoomFrames=[]; ReactDOM.render(React.createElement(CameraGesture,{cam:{id:'frame-test'},ptz:null,onZoom:z=>window.__zoomFrames.push(z)}),root);
        }""")
        page.wait_for_function('window.__zoomFrames.length > 0')
        counts = page.evaluate("""() => {
          const oldRaf=window.requestAnimationFrame, oldCancel=window.cancelAnimationFrame, callbacks=[];
          window.requestAnimationFrame=f=>{ callbacks.push(f); return 99; }; window.cancelAnimationFrame=()=>{};
          const el=document.querySelector('#frame-test .cg-layer'); el.setPointerCapture=()=>{};
          const f=(type,id,x)=>el.dispatchEvent(new PointerEvent(type,{bubbles:true,cancelable:true,pointerId:id,pointerType:'touch',clientX:x,clientY:100}));
          const initial=window.__zoomFrames.length;
          f('pointerdown',1,100);f('pointerdown',2,200);f('pointermove',2,230);f('pointermove',2,260);f('pointermove',2,300);f('pointerup',2,300);f('pointerup',1,100);
          const queued=callbacks.length, before=window.__zoomFrames.length-initial;
          callbacks.forEach(cb=>cb());
          const after=window.__zoomFrames.length-initial, final=window.__zoomFrames.at(-1);
          window.requestAnimationFrame=oldRaf;window.cancelAnimationFrame=oldCancel;
          return {queued,before,after,final};
        }""")
        check('touch updates are coalesced into one frame', counts == {'queued': 1, 'before': 0, 'after': 1, 'final': 2})
        page.evaluate("""() => {const root=document.getElementById('frame-test'); ReactDOM.unmountComponentAtNode(root); root.remove();}""")
        crowd['enabled'] = True
        page.reload()
        page.get_by_role('button', name='Действия: Test One').wait_for()
        check('connected camera list scrolls inside its panel', page.locator('.cam-connected-list').evaluate('(el) => el.scrollHeight > el.clientHeight'))
        check('both camera panels fit above the dock', page.evaluate("""() => { const a=document.querySelector('.cam-section-connected').getBoundingClientRect(), b=document.querySelector('.cam-section-add').getBoundingClientRect(), dock=document.querySelector('.dock').getBoundingClientRect(); return a.height > 100 && b.height > 100 && Math.abs(a.height-b.height) < 3 && b.bottom <= dock.top + 3; }"""))
        check('add panel scrolls independently', page.locator('.cam-section-add').evaluate("el => ['auto','scroll'].includes(getComputedStyle(el).overflowY)"))
        page.get_by_role('button', name='Показать камеры списком').tap()
        check('compact view hides previews', page.locator('.cam-connected-row .cam-thumb-btn').count() == 0)
        page.reload()
        page.get_by_role('button', name='Показать камеры с превью').wait_for()
        check('camera view preference is saved', page.locator('.cam-connected-row .cam-thumb-btn').count() == 0)
        page.get_by_role('button', name='Показать камеры с превью').tap()
        check('preview view can be restored', page.locator('.cam-connected-row .cam-thumb-btn').count() == 10)
        check('no horizontal overflow', not page.evaluate('document.documentElement.scrollWidth > innerWidth'))
        if os.environ.get('RR_CAMERA_SCREENSHOT'):
            page.screenshot(path=os.environ['RR_CAMERA_SCREENSHOT'], full_page=True)
        page.goto(server.base + '/#settings')
        page.locator('.set-group-label').first.wait_for()
        check('settings groups are compact and placeholders hidden', page.locator('.set-group-label').count() == 3 and page.get_by_role('button', name='AI-функции').count() == 0 and page.get_by_role('button', name='Обновление', exact=True).count() == 0)
        check('settings rows fit touch targets', page.locator('.set-cell').first.evaluate('el => el.getBoundingClientRect().height >= 44 && el.getBoundingClientRect().height <= 48'))
        if os.environ.get('RR_SETTINGS_SCREENSHOT'):
            page.screenshot(path=os.environ['RR_SETTINGS_SCREENSHOT'])
        page.locator('[data-recorder="local"]').click()
        page.get_by_role('button', name='Пользователи и права', exact=True).tap()
        page.get_by_text('Новый пользователь', exact=True).wait_for()
        check('camera permissions have a compact scrollable list', page.locator('.perm-list').count() > 0 and page.locator('.perm-list .perm-row').count() >= 2)
        check('permission buttons expose selected state', page.locator('.perm-list button[aria-pressed]').count() >= 3)
        rows = page.locator('.perm-list .perm-row')
        first_cam = rows.nth(1)
        chips = first_cam.locator('.perm-chips button')
        check('camera inherits viewing and archive by default', chips.nth(0).get_attribute('aria-pressed') == 'true'
              and chips.nth(1).get_attribute('aria-pressed') == 'true')
        chips.nth(0).tap()
        check('removing view revokes every right for this camera', first_cam.locator('[aria-pressed=true]').count() == 0)
        first_cam.get_by_role('button', name='Как у всех').tap()
        check('reset restores inherited permissions', first_cam.locator('[aria-pressed=true]').count() == 2)
        chips.nth(2).tap()
        chips.nth(1).tap()
        check('removing archive also removes management', first_cam.locator('[aria-pressed=true]').count() == 1
              and chips.nth(0).get_attribute('aria-pressed') == 'true')
        check('users have their own settings section', page.get_by_text('Новый пользователь', exact=True).is_visible())
        moved = page.locator('.set-pane').evaluate("""el => {
          const fire=(type,x,y)=>{ const t={identifier:1,target:el,clientX:x,clientY:y}, e=new Event(type,{bubbles:true,cancelable:true});
            Object.defineProperty(e,'touches',{value:type==='touchend'?[]:[t]}); Object.defineProperty(e,'changedTouches',{value:[t]}); el.dispatchEvent(e); };
          fire('touchstart',5,300); fire('touchmove',55,302); const transform=el.style.transform; fire('touchend',55,302); return transform;
        }""")
        check('screen follows finger during swipe', '50px' in moved)
        page.wait_for_timeout(250)
        check('short swipe returns to same section', page.get_by_text('Новый пользователь', exact=True).is_visible() and page.locator('.set-pane').evaluate("el => el.style.transform === ''"))
        page.locator('.set-pane').evaluate("""el => {
          const fire=(type,x,y)=>{ const t={identifier:1,target:el,clientX:x,clientY:y}, e=new Event(type,{bubbles:true,cancelable:true});
            Object.defineProperty(e,'touches',{value:type==='touchend'?[]:[t]}); Object.defineProperty(e,'changedTouches',{value:[t]}); el.dispatchEvent(e); };
          fire('touchstart',5,300); fire('touchmove',100,302); fire('touchend',120,302);
        }""")
        page.get_by_role('button', name='Безопасность', exact=True).wait_for()
        check('swipe from left returns to settings list', page.get_by_role('button', name='Безопасность', exact=True).is_visible())
        page.get_by_role('button', name='Безопасность', exact=True).tap()
        check('server security stays separate from personal login', page.get_by_text('Подтверждение действий', exact=True).is_visible() and page.get_by_text('Пароль этого сервера', exact=True).count() == 0)
        page.locator('.nav-back').tap()
        page.locator('.vr-back').tap()
        page.locator('.set-me').tap()
        check('account owns password and MFA without server controls', page.get_by_text('Новый пользователь', exact=True).count() == 0 and page.get_by_text('Пароль этого сервера', exact=True).is_visible() and page.get_by_text('Двухфакторная защита', exact=True).is_visible() and page.get_by_text('Подтверждение действий', exact=True).count() == 0)
        page.locator('.nav-back').tap()
        page.locator('[data-recorder="local"]').tap()
        check('one system entry under the selected recorder', page.get_by_role('button', name='Система и обновления', exact=True).count() == 1)
        page.get_by_role('button', name='Система и обновления', exact=True).tap()
        check('backup remains in system', page.get_by_text('Резервная копия', exact=False).count() > 0)
        check('GitHub update panel is in system', page.get_by_text('Обновление Viora', exact=True).count() == 1)
        page.goto(server.base + '/#cameras')
        page.get_by_role('button', name='Действия: Test One').wait_for()
        page.locator('.dock').evaluate("""el => {
          const fire=(type,x,y)=>{ const t={identifier:1,target:el,clientX:x,clientY:y}, e=new Event(type,{bubbles:true,cancelable:true});
            Object.defineProperty(e,'touches',{value:type==='touchend'?[]:[t]}); Object.defineProperty(e,'changedTouches',{value:[t]}); el.dispatchEvent(e); };
          fire('touchstart',280,800); fire('touchend',120,801);
        }""")
        page.locator('main.dock-slide-left').wait_for()
        check('swiping dock changes tab with animation', page.locator('.dock button.on').inner_text().strip() == 'Настройки')
        page.locator('.dock').evaluate("""el => {
          const fire=(type,x,y)=>{ const t={identifier:1,target:el,clientX:x,clientY:y}, e=new Event(type,{bubbles:true,cancelable:true});
            Object.defineProperty(e,'touches',{value:type==='touchend'?[]:[t]}); Object.defineProperty(e,'changedTouches',{value:[t]}); el.dispatchEvent(e); };
          fire('touchstart',120,800); fire('touchend',280,801);
        }""")
        page.locator('main.dock-slide-right').wait_for()
        check('swiping dock back selects previous tab', page.locator('.dock button.on').inner_text().strip() == 'Камеры')
        check('no uncaught browser errors', not page_errors)
        browser.close()
print('ВСЁ OK')
