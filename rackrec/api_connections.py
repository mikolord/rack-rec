"""Optional outbound Rack Live health reporting and a preconfigured Viora URL."""
import copy
import re
import time

from . import analytics, ext, racklive

_pushers = []


def summary_state(app):
    from .server import VERSION
    with app.cfg.lock:
        cams = [dict(id=c['id'], name=c['name'], enabled=c.get('enabled', True),
                     online=app.status.get(c['id'], {}).get('online'),
                     rec=app.recorder.status().get(c['id'], {})) for c in app.cfg.cameras]
        return dict(version=VERSION, name=app.cfg.data['settings'].get('name') or 'Viora',
                    cameras=cams, health=getattr(app, 'sys', {}).get('health', {}),
                    disk=app.disk(), uptime=int(time.time()-app.started))


@ext.on_start
def start(app):
    app.rack_agent = racklive.Pusher(lambda: {'racklive': app.cfg.data.get('rackAgent', {})},
                                     lambda: summary_state(app), log=app._log)
    _pushers.append(app.rack_agent)
    app.rack_agent.start()


@ext.on_stop
def stop():
    for agent in _pushers:
        agent.stop()


def parse(data, old):
    url = analytics.endpoint(data.get('url', ''))
    token = data.get('token', old.get('token', '') if old.get('url') == url else '')
    if not isinstance(token, str) or not re.fullmatch('[!-~]{0,4096}', token):
        raise ValueError('Проверьте токен агента')
    enabled = data.get('enabled', False)
    if type(enabled) is not bool or (enabled and not (url and token)):
        raise ValueError('Нужны адрес и токен агента Rack Live')
    public = analytics.endpoint(data.get('publicUrl', ''))
    if public and not public.startswith('https://'):
        raise ValueError('Для внешних ссылок нужен адрес Viora с HTTPS')
    return dict(enabled=enabled, url=url, token=token, publicUrl=public)


@ext.route('GET', r'connections')
def read(h, app, m):
    cfg = app.cfg.data.get('rackAgent', {})
    return h.send(200, dict(enabled=bool(cfg.get('enabled')), hasToken=bool(cfg.get('token')),
                            url=cfg.get('url', ''), publicUrl=cfg.get('publicUrl', '')),
                  headers={'Cache-Control': 'no-store'})


@ext.route('PUT', r'connections')
def save(h, app, m):
    data = h.body()
    if h.confirm(data, 'настройки внешнего доступа'):
        return
    with app.cfg.lock:
        old = app.cfg.data.get('rackAgent', {})
        app.cfg.data['rackAgent'] = parse(data, old)
        try:
            app.cfg.save()
        except Exception:
            app.cfg.data['rackAgent'] = old
            raise
    return read(h, app, m)


@ext.route('POST', r'connections/test')
def test(h, app, m):
    data = h.body()
    if h.confirm(data, 'отправить сводку в Rack Live'):
        return
    cfg = parse(dict(data, enabled=True), app.cfg.data.get('rackAgent', {}))
    ok, message = racklive.Pusher(lambda: {'racklive': cfg}, lambda: summary_state(app)).test()
    h.send(200, dict(ok=ok, message=message))
