"""Hub management, outbound enrollment and authenticated long polling."""
import functools
import re

from . import ext, hub_connector, identity
from .hub import Hub, JOB, SITE, DENIED, STALE
from .identity import Rejection, ok, require

_active = None


@ext.on_start
def start(app):
    global _active
    hub = Hub(app)
    app.hub = _active = hub
    with app.cfg.lock:
        hub_connector.start(hub)


@ext.on_stop
def stop():
    if _active:
        _active.stop()


def guarded(fn):
    @functools.wraps(fn)
    def run(h, app, m):
        try:
            return fn(h, app, m)
        except Rejection as e:
            if e.status == 401 and m[0].startswith('hub/agent/'):
                return h.send(401, dict(error='Подключение отозвано.', agent='revoked'), headers=identity.NO_STORE)
            return h.err(e.status, str(e))
        except (ValueError, RecursionError, UnicodeError):
            return h.err(400, 'Не удалось прочитать данные Hub.')
    return run


@ext.route('GET', r'hub/config')
@guarded
def config(h, app, m):
    return ok(h, app.hub.config(h))


@ext.route('GET', r'hub/sites/(' + SITE + ')', role='viewer')
@guarded
def detail(h, app, m):
    with app.cfg.lock:
        result = app.hub.site(identity.current(h, app), m[1], detail=True)
    return ok(h, result)


_AUDIT = dict(configure='Изменены настройки Viora Hub', invite='Создан код подключения объекта',
              update='Изменены настройки доступа к объекту', remove='Объект или код отключён',
              scope='Изменены разрешения объекта для Hub',
              connect='Объект подключён к Viora Hub', disconnect='Объект отключён от Viora Hub')


@ext.route('POST', r'hub/config')
@guarded
def configure(h, app, m):
    origin = identity.request_origin(h)
    require(origin and h.headers.get_all('Origin', []) == [origin] and h.headers.get_content_type() == 'application/json',
            'Открой Viora по HTTPS или с этого компьютера через localhost.', 403)
    body = h.body()
    hub = app.hub
    action, sid = body.get('action'), body.get('id')
    require(isinstance(action, str) and action in _AUDIT, 'Выбери действие Hub.')
    if action in ('update', 'remove'):
        require(isinstance(sid, str) and re.fullmatch(SITE, sid), 'Выбери объект.')
    result = None
    with app.auth_lock, app.cfg.lock:
        require(body.get('revision', '') == hub.revision, STALE, 409)
        user = identity.confirm(h, app, body)
        if not user:
            return ok(h, identity.FACTOR)
        require(user['role'] == 'admin', DENIED, 403)
        if action == 'configure':
            hub.configure(body)
        elif action == 'invite':
            result = hub.invite(user, body.get('name'))
        elif action == 'remove':
            hub.remove(sid)
        elif action == 'update':
            hub.update(sid, body)
        elif action == 'scope':
            hub_connector.scope(hub, body)
        elif action == 'disconnect':
            hub_connector.disconnect(hub)
    if action == 'connect':
        hub_connector.connect(hub, h, body, user['name'])
    identity.log(app, _AUDIT[action], user)
    return ok(h, result)


def machine_request(h, app):
    require(identity.configured(app.cfg, h) and identity.https_request(h)
            and 'Origin' not in h.headers and 'Cookie' not in h.headers,
            'Нужен защищённый адрес этого Hub.', 403)


@ext.route('POST', r'hub/agent/enroll', public=True)
@guarded
def enroll(h, app, m):
    with app.auth_lock, app.cfg.lock:
        machine_request(h, app)
        require(h.headers.get_content_type() == 'application/json', 'Нужны данные объекта.')
        require(app.identity.allow(('hub-enroll', h.ip()), 24, 60), identity.RETRY, 429)
        result = app.hub.enroll(h.body())
    return ok(h, result)


@ext.route('POST', r'hub/agent/(poll|leave|result/(' + JOB + '))', public=True)
@guarded
def transport(h, app, m):
    machine_request(h, app)
    hub = app.hub
    if m[1] == 'poll':
        require(h.headers.get_content_type() == 'application/json', 'Нужен список камер.')
        return ok(h, hub.poll(h, h.body()))
    if m[1] == 'leave':
        with app.cfg.lock:
            hub.remove(hub.authorize_agent(h, handshake=True))
    else:
        require(h.headers.get_content_type() == 'application/octet-stream', 'Нужен блок видео.')
        hub.result(h, m[2])
    return ok(h)
