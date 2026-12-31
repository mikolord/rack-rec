"""Desktop and mobile Frigate settings against a temporary local server."""
import os
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from analytics_test import TestServer, fixture
from ai_worker_test import Worker


def run(browser, mobile):
    with TestServer() as server, Worker(server.data_dir):
        assert server.call('POST','/api/cameras',{'name':'У калитки','url':'demo://test'})[0]==200
        ctx=browser.new_context(viewport={'width':390 if mobile else 1440, 'height':844 if mobile else 900},
                                is_mobile=mobile,has_touch=mobile,color_scheme='dark',service_workers='block')
        cookie=next(iter(next(h.cookiejar for h in server.op.handlers if hasattr(h,'cookiejar'))))
        ctx.add_cookies([{'name':cookie.name,'value':cookie.value,'url':server.base}])
        p=ctx.new_page()
        errors=[]
        p.on('pageerror',lambda e: errors.append(str(e)))
        p.set_default_timeout(12000)
        p.goto(server.base+'/#settings')
        p.locator('[data-recorder="local"]').click()
        p.get_by_role('button',name='Видеоаналитика и Frigate').click()
        toggle=p.get_by_role('switch',name='Интеграция Frigate')
        toggle.wait_for()
        assert toggle.get_attribute('aria-checked')=='false'
        assert p.get_by_role('button',name='На этом сервере').get_attribute('aria-pressed') == 'true'
        p.get_by_label('Количество камер').fill('16')
        p.get_by_role('button',name='Проверить нагрузку').click()
        p.get_by_text('Запаса на постоянный анализ',exact=False).wait_for()
        assert p.get_by_text('47.8 мс',exact=True).is_visible()
        assert not server.call('GET','/api/frigate')[1]['settings']['enabled']
        sensitivity = p.get_by_label('Чувствительность движения',exact=True)
        assert sensitivity.input_value()=='8'
        sensitivity.fill('9')
        p.get_by_role('checkbox',name='У калитки').check()
        toggle.click()
        with p.expect_response(lambda r: r.url.endswith('/api/frigate') and r.request.method=='PUT') as resp:
            p.get_by_role('button',name='Сохранить и включить').click()
        assert resp.value.status==200 and resp.value.json()['settings']['enabled']
        p.get_by_role('button',name='Сохранить и включить').wait_for(state='hidden')
        settings=server.call('GET','/api/frigate')[1]['settings']
        assert settings['source']=='local' and settings['sensitivity']==9
        assert p.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1')
        if os.getenv('VIORA_TEST_SHOTS'):
            p.screenshot(path=os.path.join(os.environ['VIORA_TEST_SHOTS'],'ai-local-'+('mobile' if mobile else 'desktop')+'.png'),full_page=True)
        toggle.click()
        p.get_by_text('Приём событий выключен',exact=True).wait_for()
        p.get_by_role('button', name='Сервер Frigate',exact=True).click()
        p.get_by_label('Количество камер').fill('1')
        p.get_by_label('Адрес Frigate',exact=True).fill('http://127.0.0.1:'+str(mock.server_port))
        p.get_by_role('button',name='Проверить нагрузку').click()
        p.get_by_text('На текущей нагрузке справляется').wait_for()
        assert not server.call('GET','/api/frigate')[1]['settings']['enabled']
        p.locator('.vi-ai .sel').first.click()
        p.get_by_text('gate',exact=True).last.click()
        toggle.click()
        with p.expect_response(lambda r: r.url.endswith('/api/frigate') and r.request.method=='PUT') as resp:
            p.get_by_role('button',name='Сохранить и включить').click()
        assert resp.value.status==200 and resp.value.json()['settings']['enabled']
        p.get_by_role('button',name='Сохранить и включить').wait_for(state='hidden')
        assert server.call('GET','/api/frigate')[1]['settings']['enabled']
        assert p.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1')
        if os.getenv('VIORA_TEST_SHOTS'):
            p.screenshot(path=os.path.join(os.environ['VIORA_TEST_SHOTS'],'ai-'+('mobile' if mobile else 'desktop')+'.png'),full_page=True)
        toggle.click()
        p.get_by_text('Приём событий выключен',exact=True).wait_for()
        assert not server.call('GET','/api/frigate')[1]['settings']['enabled']
        assert not errors,errors
        ctx.close()
        print('ok Frigate UI', 'WebKit' if mobile else 'Chromium')


if __name__=='__main__':
    mock=fixture()
    try:
        with sync_playwright() as pw:
            for engine,mobile in [(pw.chromium,False),(pw.webkit,True)]:
                browser=engine.launch()
                try: run(browser,mobile)
                finally: browser.close()
    finally:
        mock.shutdown()
        mock.server_close()
