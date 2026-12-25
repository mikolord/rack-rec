"""One-use registration links and administrator-approved accounts."""
import copy
import hashlib
import secrets
import time

from . import ext, users


def _data(app):
    return app.cfg.data.setdefault('registrations', {'links': [], 'pending': []})


def _digest(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


@ext.route('POST', r'invitations')
def create(h, app, match):
    token = secrets.token_urlsafe(32)
    with app.cfg.lock:
        data = _data(app)
        data['links'] = [x for x in data['links'] if x['expires'] > time.time()]
        if len(data['links']) >= 50:
            return h.err(400, 'Слишком много активных ссылок')
        item = {'id': secrets.token_hex(8), 'hash': _digest(token), 'expires': int(time.time()) + 7 * 86400}
        data['links'].append(item)
        app.cfg.save()
    return h.send(200, {'ok': True, 'token': token, 'expires': item['expires']})


@ext.route('GET', r'invitations')
def listing(h, app, match):
    with app.cfg.lock:
        data = _data(app)
        links = [{'id': x['id'], 'expires': x['expires']} for x in data['links'] if x['expires'] > time.time()]
        pending = [{'id': x['id'], 'name': x['name'], 'created': x['created']} for x in data['pending']]
    return h.send(200, {'links': links, 'pending': pending})


@ext.route('DELETE', r'invitations/([0-9a-f]{16})')
def revoke(h, app, match):
    with app.cfg.lock:
        data = _data(app)
        data['links'] = [x for x in data['links'] if x['id'] != match.group(1)]
        app.cfg.save()
    return h.send(200, {'ok': True})


@ext.route('POST', r'invitations/register', public=True)
def register(h, app, match):
    d = h.body()
    token = d.get('token')
    if not isinstance(token, str) or not 32 <= len(token) <= 80 or not token.isascii():
        return h.err(400, 'Ссылка недействительна или истекла')
    key = 'registration:' + h.ip()
    with app.auth_lock:
        if app.throttle(key):
            return h.err(429, 'Слишком много попыток, попробуй позже')
        app.fails.setdefault(key, []).append(time.time())
    with app.cfg.lock:
        data = _data(app)
        link = next((x for x in data['links'] if x['expires'] > time.time() and secrets.compare_digest(x['hash'], _digest(token))), None)
        if not link:
            return h.err(400, 'Ссылка недействительна или истекла')
        try:
            name = users.Users._name(str(d.get('name') or '').strip())
            password = d.get('password')
            if not isinstance(password, str) or len(password) > 256:
                raise ValueError('Некорректный пароль')
            if app.users._find(name) or any(x['name'].casefold() == name.casefold() for x in data['pending']):
                raise ValueError('Такое имя уже занято')
            if len(data['pending']) >= 100:
                raise ValueError('Слишком много заявок')
            record = users.Users._password(password)
        except ValueError as e:
            return h.err(400, str(e))
        before = copy.deepcopy(data)
        data['links'].remove(link)
        data['pending'].append({'id': secrets.token_hex(8), 'name': name, 'auth': record, 'created': int(time.time())})
        try:
            app.cfg.save()
        except Exception:
            app.cfg.data['registrations'] = before
            raise
    return h.send(200, {'ok': True})


@ext.route('POST', r'invitations/pending/([0-9a-f]{16})')
def decide(h, app, match):
    d = h.body()
    action = d.get('action')
    if action not in ('approve', 'reject'):
        return h.err(400, 'Неизвестное действие')
    try:
        role = users.Users._role(d.get('role', 'viewer')) if action == 'approve' else None
        perms = users.Users._perms(h.perms_of(d)) if role == 'viewer' else None
        if role == 'viewer' and not any((perms or {}).values()):
            return h.err(400, 'Выбери хотя бы одно право')
    except ValueError as e:
        return h.err(400, str(e))
    with app.cfg.lock:
        data = _data(app)
        item = next((x for x in data['pending'] if x['id'] == match.group(1)), None)
        if not item:
            return h.err(404, 'Заявка не найдена')
        if action == 'approve' and app.users._find(item['name']):
            return h.err(409, 'Имя уже занято, отклони заявку')
        before_data = copy.deepcopy(data)
        before_users = copy.deepcopy(app.cfg.data['users'])
        if action == 'approve':
            rec = {'name': item['name'], 'auth': item['auth'], 'role': role, 'cams': None}
            if perms:
                rec['perms'] = perms
            app.cfg.data['users'].append(rec)
        data['pending'].remove(item)
        try:
            app.cfg.save()
        except Exception:
            app.cfg.data['registrations'] = before_data
            app.cfg.data['users'] = before_users
            raise
    return h.send(200, {'ok': True})
