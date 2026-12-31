"""Invitation flow through mobile browser."""
import os
import re
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print('SKIP invitations UI: Playwright is not installed')
    raise SystemExit(0)
from srvtest import TestServer

with sync_playwright() as playwright, TestServer() as server:
    engine = playwright.chromium
    if not os.path.isfile(engine.executable_path):
        print('SKIP invitations UI: browser is not installed')
        raise SystemExit(0)
    browser = engine.launch(headless=True)
    admin = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, service_workers='block')
    jar = next(h.cookiejar for h in server.op.handlers if hasattr(h, 'cookiejar'))
    cookie = next(iter(jar))
    admin.add_cookies([{'name': cookie.name, 'value': cookie.value, 'url': server.base}])
    page = admin.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(server.base + '/#settings')
    page.locator('[data-recorder="local"]').click()
    page.get_by_role('button', name='Пользователи и права', exact=True).click()
    page.get_by_role('button', name='Создать ссылку').click()
    page.get_by_text(re.compile(r'^Ссылка до \d')).wait_for()
    link = page.locator('.note div').filter(has_text='#invite=').inner_text()
    assert '#invite=' in link
    guest = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, service_workers='block')
    visitor = guest.new_page()
    visitor.on('pageerror', lambda e: errors.append(str(e)))
    visitor.goto(link)
    visitor.get_by_label('Имя').fill('invited')
    visitor.locator('input[type=password]').first.fill('guest-password')
    visitor.get_by_label('Повтори пароль').fill('guest-password')
    visitor.get_by_role('button', name='Отправить заявку').click()
    visitor.get_by_text('Заявка отправлена', exact=False).wait_for()
    page.reload()
    page.locator('[data-recorder="local"]').click()
    page.get_by_role('button', name='Пользователи и права', exact=True).click()
    page.get_by_text('invited', exact=True).wait_for()
    page.get_by_role('button', name='Рассмотреть').click()
    page.get_by_role('button', name='Подтвердить').click()
    page.get_by_text('Доступ подтверждён').wait_for()
    visitor.get_by_role('button', name='Перейти ко входу').click()
    visitor.get_by_label('Имя').fill('invited')
    visitor.locator('input[type=password]').first.fill('guest-password')
    visitor.get_by_role('button', name='Войти', exact=True).click()
    visitor.get_by_role('navigation').wait_for()
    assert not errors, errors
    print('ok   invitation, approval and login in mobile browser')
    browser.close()
print('ВСЁ OK')
