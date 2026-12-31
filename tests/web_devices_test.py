"""Exercise TV pairing, style persistence and network controls through the browser."""
from pathlib import Path
import secrets
import sys
from playwright.sync_api import sync_playwright
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from srvtest import TestServer


def run(browser, mobile):
    with TestServer() as server:
        status, _ = server.call('POST','/api/users',{'name':'tvroom','role':'viewer',
                                                     'password':secrets.token_urlsafe(16),'perms':{'*':['view']}})
        assert status==200
        ctx=browser.new_context(viewport={'width':390 if mobile else 1440,'height':844 if mobile else 900},
                                is_mobile=mobile,has_touch=mobile,color_scheme='dark',service_workers='block')
        cookie=next(iter(next(h.cookiejar for h in server.op.handlers if hasattr(h,'cookiejar'))))
        ctx.add_cookies([{'name':cookie.name,'value':cookie.value,'url':server.base}])
        p=ctx.new_page()
        errors=[]
        p.on('pageerror',lambda e: errors.append(str(e)))
        p.set_default_timeout(10000)
        p.goto(server.base+'/#settings')
        p.locator('[data-recorder="local"]').click()
        p.get_by_role('button',name='Пользователи и права',exact=True).click()
        p.get_by_role('button',name='Получить код для ТВ').click()
        code=p.locator('.vi-tv-code').inner_text().replace(' ','')
        assert len(code)==8 and server.call('POST','/api/tv/pair',{'code':code},anon=True)[0]==200
        p.get_by_role('button',name='Закрыть и отменить код').click()
        p.locator('.vr-back').click()
        p.get_by_role('button',name='Сеть',exact=True).click()
        p.get_by_label('Общий лимит потоков').fill('16')
        p.get_by_role('checkbox', name='Экономить процессор при просмотре').uncheck()
        p.get_by_role('button',name='Сохранить лимит').click()
        p.get_by_text('Лимит сохранён').wait_for()
        state = server.call('GET','/api/state')[1]
        assert state['liveLimit']==16 and state['settings']['preferCopy'] is False
        p.get_by_label('Внешний адрес Viora',exact=True).fill('https://video.example.org')
        p.get_by_text('Сохранить подключения').click()
        p.get_by_text('Подключения сохранены').wait_for()
        assert server.call('GET','/api/state')[1]['settings']['publicUrl']=='https://video.example.org'
        if mobile:
            p.locator('.vr-back').click()
            p.locator('.vr-back').click()
        p.get_by_role('button', name='Вид и оформление', exact=True).click()
        p.get_by_role('button',name='Светлая',exact=True).click()
        assert p.locator('html').get_attribute('data-theme')=='light'
        p.reload()
        p.wait_for_function('document.documentElement.dataset.theme === "light"')
        assert not errors,errors
        ctx.close()
        print('ok web device settings', 'mobile' if mobile else 'desktop')


if __name__=='__main__':
    with sync_playwright() as pw:
        for engine, mobile in ((pw.chromium,False),(pw.webkit,True)):
            browser=engine.launch()
            try: run(browser,mobile)
            finally: browser.close()
