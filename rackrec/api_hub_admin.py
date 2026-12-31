"""Authenticated site overview and typed edits. Credentials stay on the Hub."""

from . import ext, hub_admin, identity
from .api_hub import guarded
from .hub import DENIED, SITE, STALE
from .identity import ok, require

PATH = r'hub/sites/(' + SITE + ')/admin'


def dispatch(h, app, sid, op, args, actor=None, confirmed=None):
    status, _, payload = app.hub.request(h, sid, op, None, args, confirmed=confirmed)
    if status == 409:
        raise identity.Rejection(409, STALE)
    require(status == 200, 'Объект отклонил запрос. Проверь разрешения и срок хранения.',
            status if status in (400, 403, 410, 429, 503, 504) else 502)
    try:
        result = hub_admin.checked_result(payload)
    except (ValueError, RecursionError, identity.Rejection):
        raise identity.Rejection(502, 'Объект вернул неверные данные.') from None
    if actor:
        identity.log(app, 'Изменены настройки объекта Viora Hub · ' + sid, actor)
    return ok(h, result)


@ext.route('GET', PATH)
@guarded
def overview(h, app, m):
    require(identity.request_origin(h), DENIED, 403)
    return dispatch(h, app, m[1], 'admin_read', {})


@ext.route('POST', PATH)
@guarded
def save(h, app, m):
    origin = identity.request_origin(h)
    require(origin and h.headers.get_all('Origin', []) == [origin]
            and h.headers.get_content_type() == 'application/json', DENIED, 403)
    body = h.body()
    require(body.keys() <= {'password', 'code', 'revision', 'settings'}, DENIED)
    hub_admin.validate(body.get('settings'))
    revision = body.get('revision')
    require(type(revision) is str and len(revision) == 64, STALE, 409)
    with app.auth_lock, app.cfg.lock:
        confirmed = app.hub.access(h, m[1], 'admin_write', None)
        actor = identity.confirm(h, app, body)
        if not actor:
            return ok(h, identity.FACTOR)
        require(actor['role'] == 'admin', DENIED, 403)
    return dispatch(h, app, m[1], 'admin_write', dict(revision=revision, settings=body['settings']), actor, confirmed)
