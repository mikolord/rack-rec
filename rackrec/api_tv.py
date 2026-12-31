"""One-time pairing for an existing viewer. No administrator session is transferred."""
import re
import secrets
import time

from . import ext, identity

TTL = 120


@ext.route('POST', r'tv/code')
def issue(h, app, m):
    data = h.body()
    if h.confirm(data, 'привязка телевизора'):
        return
    name = data.get('name')
    if not isinstance(name, str):
        return h.err(400, 'Выберите зрителя')
    with app.auth_lock, app.cfg.lock:
        rec = app.user_rec(name)
        if not rec or rec.get('role') != 'viewer' or not rec.get('auth'):
            return h.err(400, 'Для телевизора нужна учётная запись зрителя')
        if rec.get('mfa'):
            return h.err(400, 'У зрителя включён второй фактор. Используйте обычный вход на телевизоре')
        code = f'{secrets.randbelow(100_000_000):08d}'
        app.tv_pending = dict(code=code, rec=rec, epoch=rec.get('epoch', 1), tries=5,
                              deadline=time.monotonic() + TTL, owner=h.viewer_key())
    return h.send(200, {'code': code, 'expiresIn': TTL}, headers={'Cache-Control': 'no-store'})


@ext.route('DELETE', r'tv/code')
def cancel(h, app, m):
    with app.auth_lock:
        grant = getattr(app, 'tv_pending', None)
        if grant and grant['owner'] == h.viewer_key():
            app.tv_pending = None
    h.send(200, {'ok': True})


@ext.route('POST', r'tv/pair', public=True)
def pair(h, app, m):
    value = h.body().get('code')
    if not isinstance(value, str) or not re.fullmatch('[0-9]{8}', value):
        return h.err(400, 'Введите восемь цифр')
    key = 'tv:' + h.ip()
    with app.auth_lock, app.cfg.lock:
        if app.throttle(key):
            return h.err(429, 'Слишком много попыток. Повторите через пять минут')
        grant = getattr(app, 'tv_pending', None)
        rec = None
        if grant and grant['deadline'] > time.monotonic():
            grant['tries'] -= 1
            if secrets.compare_digest(grant['code'], value):
                user = grant['rec']
                if (app.user_rec(user['name']) is user and user.get('role') == 'viewer'
                        and not user.get('mfa') and user.get('epoch', 1) == grant['epoch']):
                    rec = user
                app.tv_pending = None
            if grant['tries'] <= 0:
                app.tv_pending = None
        else:
            app.tv_pending = None
        if not rec:
            app.fails.setdefault(key, []).append(time.time())
            return h.err(401, 'Код неверен или истёк. Создайте новый код на сервере')
        app.fails.pop(key, None)
        headers = identity.clear_flow(h, app, h.session_headers(rec))
    if getattr(app, 'journal', None):
        app.journal.add('user', 'Подключение Android TV · ' + rec['name'], level='info')
    return h.send(200, {'ok': True}, headers=headers)
