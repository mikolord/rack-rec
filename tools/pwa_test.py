"""Install Viora in a fresh Chromium profile, then reload without the server."""
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print('SKIP PWA: Playwright is not installed')
    raise SystemExit(0)

from srvtest import TestServer


def check(label, condition):
    print(('ok   ' if condition else 'FAIL ') + label)
    if not condition:
        raise AssertionError(label)


with sync_playwright() as playwright:
    if not Path(playwright.chromium.executable_path).is_file():
        print('SKIP PWA: Chromium is not installed')
        raise SystemExit(0)
    with TestServer() as server:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True,
                                      has_touch=True, color_scheme='dark')
        page = context.new_page()
        page.goto(server.base + '/manifest.json')
        page.evaluate("""async () => {
          await caches.open('rackrec-0.0.1');
          const other = await caches.open('unrelated-app');
          await other.put('/index.html', new Response('unrelated'));
        }""")
        page.goto(server.base + '/')
        page.wait_for_function('!!navigator.serviceWorker.controller', timeout=15000)
        version = server.call('GET', '/api/state')[1]['version']
        name = 'rackrec-' + version
        keys = page.evaluate('caches.keys()')
        check('новый кэш активен, посторонний сохранён', name in keys and 'unrelated-app' in keys and 'rackrec-0.0.1' not in keys)
        paths = page.evaluate("""async name => {
          await fetch('/api/state');
          await fetch('/manifest.json?different=1');
          return (await (await caches.open(name)).keys()).map(r => new URL(r.url).pathname + new URL(r.url).search);
        }""", name)
        check('в кэше только файлы оболочки', '/app.js?v=' + version in paths and '/styles.css?v=' + version in paths
              and '/manifest.json?v=3' in paths and '/manifest.json?different=1' not in paths
              and not any(p.startswith(('/api/', '/live/', '/rec/', '/s/')) for p in paths))
        context.set_offline(True)
        page.reload(wait_until='domcontentloaded')
        check('без сети открывается собственная версия Viora', page.title() == 'Viora' and page.evaluate('window.RR_BUILD') == version)
        check('API без сети не возвращает старые данные', page.evaluate("fetch('/api/state').then(() => false, () => true)"))
        page.get_by_role('heading', name='Нет связи с Viora').wait_for(timeout=5000)
        check('при потере сети видна кнопка повтора', page.get_by_role('button', name='Повторить').is_visible())
        context.set_offline(False)
        page.get_by_role('heading', name='Viora').wait_for(timeout=5000)
        check('после подключения снова доступен вход', page.get_by_role('button', name='Войти', exact=True).is_visible())
        page.evaluate("sessionStorage.setItem('rr_verfix', '0.1.0')")
        page.evaluate('syncBuildVersion(window.RR_BUILD)')
        check('после обновления можно вернуться на предыдущую версию', not page.evaluate("sessionStorage.getItem('rr_verfix')"))
        browser.close()
print('ВСЁ OK')
