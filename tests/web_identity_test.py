"""Browser integration for Viora sign-in. Test loopback only, no third-party accounts or mail.

The browser follows real HTTPS redirects against a temporary loopback server. Its
cookie jar and the Viora endpoints run normally. Provider consent pages, upstream
OAuth responses and mail delivery use fixtures. No global trust settings change.
"""
import contextlib
import json
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.request
from urllib.parse import parse_qs, urlencode, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tools')]

from rackrec import mfa
from tools.identity_tls import issue_certificate
PASSWORD = 'example-password'
PROVIDERS = {'accounts.google.com': 'google', 'oauth.yandex.ru': 'yandex', 'oauth.telegram.org': 'telegram'}


def fixture():
    # This file is not part of the application, update package or Docker image.
    from rackrec import identity_mail, server, sso_providers
    if os.environ.get('RR_BIND') != '127.0.0.1' or not Path(server.DATA, 'test-fixture').is_file():
        raise SystemExit('Not a local test')
    def exchange(provider, client_id, secret, callback, code, verifier, nonce):
        if code != 'simulated-' + provider:
            raise sso_providers.ProviderError()
        return dict(sub='demo-subject', label='demo.user@example.org' if provider == 'google' else 'Демо')
    def mail(app, recipient, subject, body):
        found = re.search(r'Код: (\d{8})', body)
        if found:
            Path(server.DATA, 'mail-code').write_text(found[1])
        return True
    sso_providers.exchange = exchange
    identity_mail.queue = mail
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(Path(server.DATA, 'certificate.pem'), Path(server.DATA, 'test-key.pem'))

    class LoopbackTLS(server.Server):
        def get_request(self):
            conn, peer = super().get_request()
            return tls.wrap_socket(conn, server_side=True, do_handshake_on_connect=False), peer

        def finish_request(self, request, client_address):
            try:
                request.do_handshake()
            except ssl.SSLError as exc:
                # Chromium probes the temporary self-signed certificate before it
                # retries in the isolated test context. No HTTP request was made.
                if exc.reason == 'SSLV3_ALERT_CERTIFICATE_UNKNOWN':
                    return
                raise
            super().finish_request(request, client_address)

    server.Server = LoopbackTLS
    server.main()


@contextlib.contextmanager
def local_server():
    from rackrec import auth
    with tempfile.TemporaryDirectory(prefix='viora-login-') as folder:
        root = Path(folder)
        (root / 'test-fixture').touch()
        issue_certificate(root)
        config = dict(settings={'email': {'host': 'mail.example.org', 'port': 465,
                                          'sender': 'demo@example.org', 'secure': True}},
                      users=[{'name': 'demo', 'auth': auth.hash_password(PASSWORD), 'role': 'admin'}])
        (root / 'config.json').write_text(json.dumps(config))
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        env = dict(os.environ, RR_DATA=folder, RR_PORT=str(port), RR_LIVE=str(root / 'live'),
                   RR_REC=str(root / 'rec'), RR_WEB=str(ROOT / 'web'), RR_BIND='127.0.0.1',
                   RR_AUTOSEARCH='0', RR_TRUSTED_PROXIES='127.0.0.1')
        proc = subprocess.Popen([sys.executable, __file__, '--fixture'], env=env, cwd=ROOT,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            site = f'https://localhost:{port}'
            tls = ssl.create_default_context(cafile=str(root / 'certificate.pem'))
            for _ in range(120):
                if proc.poll() is not None:
                    raise RuntimeError('Test server exited during startup')
                try:
                    with urllib.request.urlopen(site + '/api/state', context=tls, timeout=1) as r:
                        assert json.load(r)['version']
                    break
                except OSError:
                    time.sleep(.1)
            else:
                raise RuntimeError('Local TLS server did not start')
            yield site, root
        finally:
            proc.terminate()
            proc.wait(timeout=12)
            logs = proc.stdout.read()
            proc.stdout.close()
            assert b'Traceback' not in logs and b'extensions failed' not in logs


def consent(route, site):
    req = route.request
    parts = urlsplit(req.url)
    if parts.hostname in PROVIDERS:
        args = parse_qs(parts.query)
        provider = PROVIDERS[parts.hostname]
        target = args['redirect_uri'][0]
        assert target == site + '/api/identity/callback/' + provider
        assert 'code_verifier' not in args and 'client_secret' not in args
        query = urlencode({'state': args['state'][0], 'code': 'simulated-' + provider})
        # A document exercises a cross-site, top-level navigation with SameSite=Lax.
        return route.fulfill(status=200, content_type='text/html', body='<a href="' + target + '?' + query + '">Confirm demo</a>')
    if req.url.startswith(site + '/'):
        return route.continue_()
    return route.abort()


def invitation(browser, admin, site, mobile):
    link = admin.request.post(site + '/api/invitations', data={}).json()
    assert link['origin'] == site
    guest = browser.new_context(viewport={'width': 390 if mobile else 1280, 'height': 850},
                                is_mobile=mobile, has_touch=mobile, ignore_https_errors=True, service_workers='block')
    guest.route('**/*', lambda route: consent(route, site))
    page = guest.new_page()
    page.set_default_timeout(8000)
    page.goto(site + '/#invite=' + link['token'])
    button = lambda name: page.get_by_role('button', name=name, exact=True)
    button('Принять приглашение через Яндекс ID').click()
    page.get_by_text('Confirm demo').click()
    page.get_by_text('Заверши регистрацию', exact=True).wait_for()
    page.get_by_label('Логин').fill('guest')
    page.get_by_label('Резервный пароль').fill(PASSWORD)
    page.get_by_label('Повтори пароль').fill(PASSWORD)
    button('Отправить заявку').click()
    page.get_by_text('Заявка отправлена', exact=True).wait_for()
    assert not guest.request.get(site + '/api/state').json()['authed']
    pending = admin.request.get(site + '/api/invitations').json()['pending']
    assert len(pending) == 1 and pending[0]['name'] == 'guest'
    assert admin.request.post(site + '/api/invitations/pending/' + pending[0]['id'],
                              data=dict(action='approve', role='viewer', perms={'*': ['view']})).ok
    button('Ко входу').click()
    button('Войти с помощью Яндекс ID').click()
    page.get_by_text('Confirm demo').click()
    page.locator('.dock').wait_for(state='attached')
    me = guest.request.get(site + '/api/state').json()['user']
    assert me['name'] == 'guest' and me['role'] == 'viewer'
    assert guest.request.get(site + '/api/identity/config').status == 403
    guest.close()


def test(engine, mobile):
    with local_server() as (site, folder):
        browser = engine.launch(headless=True)
        mode = 'phone' if mobile else 'desktop'
        ctx = browser.new_context(viewport={'width': 390 if mobile else 1280, 'height': 844 if mobile else 860},
                                  is_mobile=mobile, has_touch=mobile, color_scheme='dark', service_workers='block',
                                  ignore_https_errors=True)
        ctx.route('**/*', lambda route: consent(route, site))
        page = ctx.new_page()
        page.set_default_timeout(8000)
        if os.environ.get('VIORA_QA_TRACE'):
            page.on('response', lambda r: print('response', r.status, urlsplit(r.url).path[:60])
                    if '/api/' in r.url else None)
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        button = lambda name: page.get_by_role('button', name=name, exact=True)
        field = lambda name: page.get_by_label(name, exact=False)
        def snap(label):
            page.wait_for_function('document.documentElement.scrollWidth <= window.innerWidth + 1')
            if os.environ.get('VIORA_QA_SCREENSHOTS'):
                path = Path(os.environ['VIORA_QA_SCREENSHOTS']) / f'{engine.name}-{mode}-{label}.png'
                path.parent.mkdir(parents=True, exist_ok=True)
                page.evaluate('window.scrollTo(0, 0)')
                page.screenshot(path=str(path), animations='disabled', full_page=False)
        page.goto(site + '/')
        field('Имя пользователя').wait_for()
        assert page.locator('.vi-login-provider').count() == 0
        snap('local')
        field('Имя пользователя').fill('demo')
        field('Пароль').fill(PASSWORD)
        button('Войти').click()
        page.locator('.dock').wait_for(state='attached')
        page.goto(site + '/#settings')
        button('Viora Hub').click()
        button('Вход и регистрация').click()
        field('HTTPS-адрес Viora').fill(site)
        for i, label in enumerate(['Google', 'Яндекс ID', 'Telegram']):
            row = page.locator('.vi-config-details').filter(has_text=label)
            row.locator('summary').click()
            row.get_by_label('Идентификатор приложения').fill(str(100 + i))
            row.get_by_label('Секрет приложения').fill('test-client')
            row.get_by_label('Включить вход через').check()
            row.locator('summary').click()
        field('Восстановление пароля по почте').check()
        field('Текущий пароль администратора').fill(PASSWORD)
        button('Сохранить').click()
        page.get_by_text('Настройки входа сохранены').wait_for()
        assert field('Текущий пароль администратора').input_value() == ''
        page.get_by_text('Настройки входа сохранены').wait_for(state='hidden')
        snap('configuration')
        if mobile:
            page.locator('.vr-back').click()
            page.locator('.vr-back').click()
        page.locator('.vp-account').click()
        button('Привязать Google').wait_for()
        snap('account')
        button('Привязать Google').click()
        field('Текущий пароль Viora').fill(PASSWORD)
        button('Продолжить').click()
        page.get_by_text('Confirm demo').click()
        button('Подтвердить привязку').wait_for()
        page.get_by_text('demo.user@example.org', exact=True).wait_for()
        cookies = {c['name']: c for c in ctx.cookies(site)}
        for key in ['__Host-viora_login', 'rr_session']:
            assert cookies[key]['httpOnly'] and cookies[key]['secure'] and cookies[key]['sameSite'] == 'Lax'
        assert not any(p['linked'] for p in ctx.request.get(site + '/api/identity/me').json()['providers'])
        snap('review')
        button('Подтвердить привязку').click()
        try:
            button('Отвязать Google').wait_for()
        except Exception:
            if os.environ.get('VIORA_QA_TRACE'):
                print('page', urlsplit(page.url).hostname, page.locator('body').inner_text()[:250], errors[:2])
            raise
        button('Добавить почту').click()
        field('Электронная почта').fill('demo@example.org')
        field('Текущий пароль Viora').fill(PASSWORD)
        button('Отправить код').click()
        field('Код из письма').wait_for()
        field('Код из письма').fill((folder / 'mail-code').read_text())
        button('Подтвердить почту').click()
        page.get_by_text('demo@example.org', exact=True).wait_for()
        page.get_by_text('Почта подтверждена', exact=True).wait_for(state='hidden')
        snap('linked')
        button('Выйти на других устройствах').click()
        field('Текущий пароль Viora').fill(PASSWORD)
        button('Завершить сеансы').click()
        button('Отвязать Google').wait_for()
        button('Выйти из аккаунта').click()
        button('Войти с помощью Google').wait_for()
        snap('login')
        if mobile:
            page.set_viewport_size({'width': 320, 'height': 690})
            snap('small')
            page.set_viewport_size({'width': 390, 'height': 844})
        button('Войти с помощью Telegram').click()
        page.get_by_text('Confirm demo').click()
        page.get_by_text('Нет привязки к Viora', exact=True).wait_for()
        button('Ко входу').click()
        button('Войти с помощью Яндекс ID').click()
        page.get_by_text('Confirm demo').click()
        page.get_by_text('Нет привязки к Viora', exact=True).wait_for()
        button('Ко входу').click()
        button('Войти с помощью Google').click()
        page.get_by_text('Confirm demo').click()
        page.locator('.dock').wait_for(state='attached')
        page.goto(site + '/#settings')
        page.locator('.vp-account').click()
        button('Выйти из аккаунта').click()
        button('Войти с помощью Google').wait_for()
        button('Не получается войти?').click()
        field('Электронная почта').fill('demo@example.org')
        button('Отправить код').click()
        field('Код из письма').wait_for()
        snap('reset')
        field('Код из письма').fill((folder / 'mail-code').read_text())
        field('Новый пароль').fill('fresh-test-password')
        field('Повтори пароль').fill('fresh-test-password')
        button('Изменить пароль').click()
        page.get_by_text('Пароль изменён', exact=True).wait_for()
        button('Ко входу').click()
        field('Логин или почта').fill('demo@example.org')
        page.locator('input[type=password]').fill('fresh-test-password')
        button('Войти').click()
        page.locator('.dock').wait_for(state='attached')
        invitation(browser, ctx, site, mobile)
        page.goto(site + '/#settings')
        page.locator('.vp-account').click()
        panel = page.locator('section.panel').filter(has_text='Двухфакторная защита')
        panel.get_by_label('Текущий пароль').fill('fresh-test-password')
        button('Подключить приложение').click()
        secret = panel.locator('.note .mono').inner_text().strip()
        panel.get_by_label('Код из приложения').fill(mfa.code_at(secret, int(time.time() // 30)))
        panel.get_by_role('button', name='Включить', exact=True).click()
        recovery = panel.locator('.note.good .mono').inner_text().split()
        assert len(recovery) == 8
        button('Выйти из аккаунта').click()
        button('Войти с помощью Google').click()
        page.get_by_text('Confirm demo').click()
        field('Код второго фактора').wait_for()
        assert not ctx.request.get(site + '/api/state').json()['authed']
        snap('factor')
        field('Код второго фактора').fill(recovery[0])
        button('Подтвердить').click()
        page.locator('.dock').wait_for(state='attached')
        assert ctx.request.get(site + '/api/mfa').json()['remaining'] == 7
        assert not errors, errors
        print('ok  ', engine.name, mode, 'HTTPS, account linking, recovery, invitations, MFA and sign-in')
        ctx.close()
        browser.close()


if __name__ == '__main__':
    if '--fixture' in sys.argv:
        fixture()
    else:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            for browser in os.getenv('VIORA_QA_ENGINES', 'chromium webkit').split():
                for mobile in (True, False):
                    test(getattr(pw, browser), mobile)
