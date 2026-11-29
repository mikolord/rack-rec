"""Обход пресетов, авто-поворот и пресеты по расписанию (Surveillance Station: PTZ patrol).

GET    /api/patrol            -> the routes, the running ones and the cameras with their presets
POST   /api/patrol            -> add a route
PUT    /api/patrol/<id>       -> change a route
DELETE /api/patrol/<id>       -> delete a route
POST   /api/patrol/<id>/start -> start the route
POST   /api/patrol/<id>/stop  -> stop the route
GET    /api/patrol/plan       -> the schedule of the presets
PUT    /api/patrol/plan       -> replace the schedule
"""
import secrets

from . import ext, patrol as patrol_mod


def _cam_ids(app):
    return [str(c.get('id') or '') for c in app.cfg.cameras]


def _public(app, route):
    out = dict(route)
    out['id'] = str(route.get('id') or '')
    out['camName'] = str((app.cfg.camera(out.get('cam') or '') or {}).get('name') or '')
    out['running'] = out['id'] in app.patrol.running()
    out['scheduledNow'] = patrol_mod.route_due(route)
    out['modeText'] = patrol_mod.MODE_TEXT.get(out.get('mode') or 'cycle', 'По кругу')
    return out


@ext.route('GET', r'patrol')
def patrol_get(h, app, m):
    cams = []
    for c in app.cfg.cameras:
        cid = str(c.get('id') or '')
        info = (app.ptz_cache.get(cid) or (0, {}))[1]
        cams.append({'id': cid, 'name': str(c.get('name') or ''),
                     'ptz': bool(info.get('ptz')),
                     'presets': info.get('presets') or []})
    return h.send(200, {'routes': [_public(app, r) for r in app.patrol.routes()],
                         'cameras': cams,
                         'modes': [{'id': m, 'text': patrol_mod.MODE_TEXT.get(m, m)} for m in patrol_mod.MODES]},
                  headers={'Cache-Control': 'no-store'})


@ext.route('POST', r'patrol')
def patrol_add(h, app, m):
    route, err = patrol_mod.route_fields(h.body(), _cam_ids(app))
    if err:
        return h.send(200, {'ok': False, 'error': err})
    route['id'] = secrets.token_hex(6)
    with app.cfg.lock:
        rows = app.cfg.data['settings'].setdefault('ptzPatrol', [])
        if len(rows) >= 20:
            return h.send(200, {'ok': False, 'error': 'Слишком много маршрутов'})
        rows.append(route)
        app.cfg.save()
    if route.get('enabled', True):
        app.patrol.start(route['id'])
    return h.send(200, {'ok': True, 'route': _public(app, route)})


@ext.route('PUT', r'patrol/([0-9a-f]{12})')
def patrol_put(h, app, m):
    old = app.patrol.route(m.group(1))
    if not old:
        return h.err(404, 'Маршрут не найден')
    route, err = patrol_mod.route_fields(h.body(), _cam_ids(app))
    if err:
        return h.send(200, {'ok': False, 'error': err})
    route['id'] = old['id']
    with app.cfg.lock:
        rows = app.cfg.data['settings'].setdefault('ptzPatrol', [])
        for i, row in enumerate(rows):
            if row.get('id') == old['id']:
                rows[i] = route
                break
        app.cfg.save()
    app.patrol.stop(old['id'])
    if route.get('enabled', True):
        app.patrol.start(route['id'])
    return h.send(200, {'ok': True, 'route': _public(app, route)})


@ext.route('DELETE', r'patrol/([0-9a-f]{12})')
def patrol_del(h, app, m):
    app.patrol.stop(m.group(1))
    with app.cfg.lock:
        rows = app.cfg.data['settings'].setdefault('ptzPatrol', [])
        before = len(rows)
        rows[:] = [r for r in rows if r.get('id') != m.group(1)]
        if len(rows) == before:
            return h.err(404, 'Маршрут не найден')
        app.cfg.save()
    return h.send(200, {'ok': True})


@ext.route('POST', r'patrol/([0-9a-f]{12})/start')
def patrol_start(h, app, m):
    route = app.patrol.route(m.group(1))
    if not route:
        return h.err(404, 'Маршрут не найден')
    with app.cfg.lock:
        route['enabled'] = True
        app.cfg.save()
    if not app.patrol.start(m.group(1)):
        return h.send(200, {'ok': False, 'error': 'Не удалось запустить маршрут'})
    return h.send(200, {'ok': True, 'route': _public(app, route)})


@ext.route('POST', r'patrol/([0-9a-f]{12})/stop')
def patrol_stop(h, app, m):
    route = app.patrol.route(m.group(1))
    if not route:
        return h.err(404, 'Маршрут не найден')
    app.patrol.stop(m.group(1))
    with app.cfg.lock:
        route['enabled'] = False
        app.cfg.save()
    return h.send(200, {'ok': True, 'route': _public(app, route)})


@ext.route('GET', r'patrol/plan')
def plan_get(h, app, m):
    rows = app.patrol.plan()
    for row in rows:
        row['camName'] = str((app.cfg.camera(str(row.get('cam') or '')) or {}).get('name') or '')
    return h.send(200, {'plan': rows, 'cameras': [{'id': str(c.get('id') or ''), 'name': str(c.get('name') or '')}
                                                  for c in app.cfg.cameras]},
                  headers={'Cache-Control': 'no-store'})


@ext.route('PUT', r'patrol/plan')
def plan_put(h, app, m):
    body = h.body()
    items = body.get('plan') if isinstance(body, dict) else None
    if not isinstance(items, list):
        return h.send(200, {'ok': False, 'error': 'Нужен список правил'})
    cams = _cam_ids(app)
    out = []
    for item in items[:40]:
        row, err = patrol_mod.plan_fields(item, cams)
        if err:
            return h.send(200, {'ok': False, 'error': err})
        out.append(row)
    with app.cfg.lock:
        app.cfg.data['settings']['ptzPresetPlan'] = out
        app.cfg.save()
    return h.send(200, {'ok': True, 'plan': out})


@ext.on_start
def start(app):
    app.patrol = patrol_mod.Patrol(app, log=lambda s: print(s, flush=True))
    for route in app.patrol.routes():
        if route.get('enabled', True):
            app.patrol.start(str(route.get('id') or ''))
