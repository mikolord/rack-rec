"""One installation is one trust domain. No shared login broker or cross-site lookups."""
import contextlib
import copy
import functools
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import shutil
import ssl
import time
import urllib.parse

from . import auth, ext, mfa, sso_providers

PROVIDERS = sso_providers.PROVIDERS
NO_STORE = {'Cache-Control': 'private, no-store', 'Referrer-Policy': 'no-referrer'}
FACTOR = {'ok': False, 'needCode': True}
RETRY = 'Слишком много попыток. Попробуй позже.'
STALE = 'Время подтверждения истекло. Начни заново.'


class Rejection(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def require(condition, message, status=400):
    if not condition:
        raise Rejection(status, message)


def private_route(method, path, *, public=False, role='admin'):
    """Only same-origin JSON writes. GETs and errors must never be cached."""
    def register(func):
        @ext.route(method, 'identity/' + path, public=public, role=role)
        @functools.wraps(func)
        def run(h, app, m):
            try:
                if method == 'POST':
                    origin = request_origin(h)
                    require(origin and h.headers.get('Origin') == origin and
                            h.headers.get_content_type() == 'application/json',
                            'Открой Viora по защищённому адресу этого сервера.', 403)
                return func(h, app, m)
            except Rejection as e:
                return h.err(e.status, str(e))
        return run
    return register


def ok(h, data=None, headers=None):
    return h.send(200, data if data is not None else {'ok': True},
                  headers={**NO_STORE, **(headers or {})})


def origin_of(value):
    """Validate an explicit origin. Do not construct callback URLs from forwarded hosts."""
    require(isinstance(value, str) and len(value) <= 300, 'Проверь адрес сервера.')
    value = value.strip()
    if not value:
        return ''
    why = 'Укажи HTTPS-адрес сервера без пути, например https://video.example.org'
    require(re.fullmatch(r'https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?/?', value), why)
    url = urllib.parse.urlsplit(value)
    try:
        port = url.port
    except ValueError:
        raise Rejection(400, why) from None
    host = url.hostname
    require(host and len(host) <= 253 and all(
        re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label)
        for label in host.split('.')) and port != 0, why)
    return 'https://' + host + (':' + str(port) if port and port != 443 else '')


def pinned_origin():
    """Operator setting. Only an explicit origin can be a redirect destination."""
    return origin_of(os.environ.get('RR_PUBLIC_ORIGIN', ''))


def public_alias():
    """Only a host explicitly kept by the operator may serve an old client."""
    return origin_of(os.environ.get('RR_PUBLIC_ALIAS', ''))


def initialize(cfg):
    origin, alias = pinned_origin(), public_alias()
    if alias and (not origin or alias == origin):
        raise RuntimeError('RR_PUBLIC_ALIAS requires a different RR_PUBLIC_ORIGIN')
    if not origin:
        return
    with cfg.lock:
        saved = cfg.data.get('identity', {})
        current = saved.get('origin')
        if current == origin:
            return
        if current:
            if current != alias:
                raise RuntimeError('RR_PUBLIC_ORIGIN differs from the saved HTTPS origin')
            # A relay that has already been paired pins its Hub URL. Never
            # change a working federation or an OAuth callback implicitly.
            if (cfg.data.get('hub', {}).get('sites') or saved.get('mail')
                    or any(v.get('enabled') for v in saved.get('providers', {}).values())):
                raise RuntimeError('Disconnect sites and disable external login and mail before migration')
        cfg.data.setdefault('identity', {})['origin'] = origin
        try:
            cfg.save()
        except Exception:
            if current:
                saved['origin'] = current
            else:
                cfg.data['identity'].pop('origin', None)
            raise


def restore_origin(folder, old, target):
    """Deployment rollback with both servers stopped. Only undo our own change."""
    from pathlib import Path
    import tempfile

    old, target = origin_of(old), origin_of(target)
    if not old or not target or old == target:
        raise ValueError('Invalid origin migration')
    # Do not let Store initialise a missing/damaged file on rollback.
    path = Path(folder) / 'config.json'
    if path.is_symlink() or not path.is_file():
        raise ValueError('Missing configuration')
    data = json.loads(path.read_text(encoding='utf-8'))
    current = data['identity']['origin']
    if current == old:
        return
    if current != target:
        raise ValueError('The public origin has changed again')
    data['identity']['origin'] = old
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=folder, delete=False) as pending:
        json.dump(data, pending, ensure_ascii=False, indent=1)
        pending.flush()
        os.fsync(pending.fileno())
    os.replace(pending.name, path)


def gateway_redirect(h):
    """Handle a dedicated TLS gateway before reading credentials or request bodies.

    The LAN address is still usable directly. Forwarded headers from arbitrary
    clients are never evidence of a secure connection or a different client IP.
    """
    origin = pinned_origin()
    if not origin or not trusted_proxy(h) or isinstance(h.connection, ssl.SSLSocket):
        return False
    if ipaddress.ip_address(h.client_address[0]).is_loopback and 'X-Forwarded-Proto' not in h.headers:
        return False
    hosts = h.headers.get_all('Host', [])
    alias = public_alias()
    legacy = bool(alias and hosts == [alias[8:]])
    if hosts != [origin[8:]] and not legacy:
        h.close_connection = True
        h.err(421, 'Адрес не совпадает с защищённым адресом сервера.')
        return True
    proto = h.headers.get_all('X-Forwarded-Proto', [])
    if proto == ['https']:
        # Only browser entry points move. Installed clients, the service
        # worker, shared clips and already playing streams keep their origin.
        path = h.path.partition('?')[0]
        if (legacy and h.command in ('GET', 'HEAD') and path in ('/', '/index.html')
                and h.headers.get('Sec-Fetch-Mode', 'navigate') == 'navigate'):
            h.send(307, b'', headers={**NO_STORE, 'Location': origin + '/'})
            return True
        return False
    h.close_connection = True
    # Never redirect a request carrying a body, a ticket, a path or a query.
    if proto == ['http'] and h.command in ('GET', 'HEAD'):
        h.send(308, b'', headers={**NO_STORE, 'Location': origin + '/'})
    else:
        h.err(403, 'Открой Viora по HTTPS.')
    return True


def trusted_proxy(h):
    addresses = os.environ.get('RR_TRUSTED_PROXIES', '127.0.0.1,::1')
    return h.client_address[0] in {v.strip() for v in addresses.split(',') if v.strip()}


def client_ip(h):
    # Hard-coded hop count: a trusted proxy overwrites X-Real-IP, not an arbitrary chain.
    if trusted_proxy(h):
        values = h.headers.get_all('X-Real-IP', [])
        if len(values) == 1:
            try:
                return str(ipaddress.ip_address(values[0]))
            except ValueError:
                pass
    return h.client_address[0]


def https_request(h):
    return (isinstance(h.connection, ssl.SSLSocket)
            or (trusted_proxy(h) and h.headers.get_all('X-Forwarded-Proto', []) == ['https']))


def request_origin(h):
    hosts = h.headers.get_all('Host', [])
    if len(hosts) != 1:
        return ''
    if https_request(h):
        try:
            return origin_of('https://' + hosts[0])
        except Rejection:
            return ''
    if (re.fullmatch(r'(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?', hosts[0])
            and ipaddress.ip_address(h.client_address[0]).is_loopback
            and ipaddress.ip_address(h.ip()).is_loopback):
        return 'http://' + hosts[0]
    return ''


def configured(cfg, h):
    origin = cfg.data.get('identity', {}).get('origin')
    return bool(origin and origin == request_origin(h))


def enabled(cfg, h, provider):
    item = cfg.data.get('identity', {}).get('providers', {}).get(provider, {})
    return bool(configured(cfg, h) and provider in PROVIDERS and item.get('enabled')
                and item.get('clientId') and item.get('secret')
                and (provider == 'yandex' or shutil.which('openssl')))


def now():
    return time.monotonic()


_COOKIE = '__Host-viora_login'
FLOW_TTL = 300


def flow_cookie(value=''):
    return (f'{_COOKIE}={value}; Path=/; Secure; HttpOnly; SameSite=Lax; '
            f'Max-Age={FLOW_TTL if value else 0}')


def flow_token(h):
    values = [part.partition('=')[2] for line in h.headers.get_all('Cookie', [])
              for part in map(str.strip, line.split(';')) if part.partition('=')[0] == _COOKIE]
    return values[0] if len(values) == 1 and re.fullmatch(r'[A-Za-z0-9_-]{43}', values[0]) else ''


def clear_flow(h, app, headers):
    token = flow_token(h)
    if token:
        with app.auth_lock:
            app.identity.flows.discard(token)
        cookies = headers.get('Set-Cookie', [])
        headers['Set-Cookie'] = (cookies if isinstance(cookies, list) else [cookies]) + [flow_cookie()]
    return headers


class ShortLived:
    """Bounded per-process challenges. Call only while holding app.auth_lock."""
    def __init__(self):
        self.items = {}

    def put(self, key, data, lifetime):
        when = now()
        if len(self.items) >= 512:
            self.items = {k: v for k, v in self.items.items() if v[0] > when}
        require(len(self.items) < 512 or key in self.items, RETRY, 429)
        self.items[key] = (when + lifetime, data)

    def get(self, key):
        current = self.items.get(key)
        if current and current[0] > now():
            return current[1]
        self.discard(key)
        return None

    def discard(self, key):
        self.items.pop(key, None)


class Transient:
    def __init__(self):
        self.flows = ShortLived()
        self.codes = ShortLived()
        self.limits = ShortLived()

    def allow(self, key, count, seconds=300):
        attempts = [t for t in (self.limits.get(key) or []) if now() - t < seconds]
        if len(attempts) >= count:
            return False
        attempts.append(now())
        self.limits.put(key, attempts, seconds)
        return True


def fingerprint(cfg, *items):
    raw = json.dumps(items, ensure_ascii=False, separators=(',', ':')).encode()
    return hmac.new(cfg.data['secret'].encode(), raw, hashlib.sha256).hexdigest()


def verified_user(app, address):
    if address and '@' in address:
        return next((u for u in app.cfg.data['users']
                     if u.get('auth') and u.get('verifiedEmail') == address), None)
    return None


def current(h, app):
    # Recheck at mutation time: another request may have revoked the session.
    token = auth.token_user(app.cfg, h.cookie())
    rec = app.user_rec(token[0]) if token else None
    require(rec and rec.get('auth') and token[1] == rec.get('epoch', 1),
            'Сеанс завершён. Войди ещё раз.', 401)
    return rec


def bump(rec):
    rec['epoch'] = int(rec.get('epoch', 1)) + 1


@contextlib.contextmanager
def change(cfg, rec):
    """One atomic write. The caller holds cfg.lock."""
    original = copy.deepcopy(rec)
    try:
        yield
        cfg.save()
    except Exception:
        rec.clear()
        rec.update(original)
        raise


def verify_factor(cfg, rec, code):
    # An incorrect code should not cause a full config rewrite on the recorder.
    updated = copy.deepcopy(rec.get('mfa'))
    if not mfa.verify(updated, code):
        return False
    with change(cfg, rec):
        rec['mfa'] = updated
    return True


def confirm(h, app, data):
    """Require the local password and configured second factor for security changes."""
    rec = current(h, app)
    key = 'account:' + rec['name'].casefold()
    require(not app.throttle(h.ip()) and not app.throttle(key), RETRY, 429)
    pw = data.get('password')
    if isinstance(pw, str) and auth.check_password(pw, rec['auth']):
        if not rec.get('mfa'):
            return rec
        if not data.get('code'):
            return None
        if verify_factor(app.cfg, rec, data.get('code')):
            return rec
    app.fails.setdefault(h.ip(), []).append(time.time())
    app.fails.setdefault(key, []).append(time.time())
    raise Rejection(403, 'Проверь текущий пароль Viora и код подтверждения.')


def log(app, message, rec):
    journal = getattr(app, 'journal', None)
    if journal is not None:
        journal.add('user', message + ' · ' + rec['name'], level='info')
