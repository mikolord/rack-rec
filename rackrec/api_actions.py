"""Rules of action: create, change, run and watch them (Surveillance Station: ActionRule).

    GET    /api/actions/rules         -> the rules, the cameras and the known triggers/actions
    POST   /api/actions/rules         -> add a rule
    PUT    /api/actions/rules/<id>    -> change a rule
    DELETE /api/actions/rules/<id>    -> delete a rule
    POST   /api/actions/rules/<id>/test -> run the rule now
    GET    /api/actions/log           -> the last runs of the rules
"""
import secrets
import time

from . import actions, ext


def _cam_ids(app):
    return [str(c.get('id') or '') for c in app.cfg.cameras]


def _public(rule):
    """the rule as the browser sees it"""
    out = dict(rule)
    out['cooldown'] = int(rule.get('cooldown') or 0)
    return out


@ext.route('GET', r'actions/rules')
def rules_get(h, app, m):
    cams = [{'id': str(c.get('id') or ''), 'name': str(c.get('name') or '')} for c in app.cfg.cameras]
    return h.send(200, {'rules': [_public(r) for r in app.actions.rules()], 'cameras': cams,
                         'triggers': list(actions.TRIGGERS), 'types': list(actions.ACTIONS),
                         'objects': list(actions.OBJECTS), 'channels': list(actions.CHANNELS)})


@ext.route('POST', r'actions/rules')
def rules_add(h, app, m):
    rule, err = actions.rule_fields(h.body(), _cam_ids(app))
    if err:
        return h.send(200, {'ok': False, 'error': err})
    rule['id'] = secrets.token_hex(6)
    with app.cfg.lock:
        rows = app.cfg.data['settings'].setdefault('actionRules', [])
        if len(rows) >= 50:
            return h.send(200, {'ok': False, 'error': 'Слишком много правил'})
        rows.append(rule)
        app.cfg.save()
    return h.send(200, {'ok': True, 'rule': _public(rule)})


@ext.route('PUT', r'actions/rules/([0-9a-f]{12})')
def rules_put(h, app, m):
    old = app.actions.rule(m.group(1))
    if not old:
        return h.err(404, 'Правило не найдено')
    rule, err = actions.rule_fields(h.body(), _cam_ids(app))
    if err:
        return h.send(200, {'ok': False, 'error': err})
    rule['id'] = old['id']
    with app.cfg.lock:
        rows = app.cfg.data['settings'].setdefault('actionRules', [])
        for i, row in enumerate(rows):
            if row.get('id') == old['id']:
                rows[i] = rule
                break
        app.cfg.save()
    return h.send(200, {'ok': True, 'rule': _public(rule)})


@ext.route('DELETE', r'actions/rules/([0-9a-f]{12})')
def rules_del(h, app, m):
    with app.cfg.lock:
        rows = app.cfg.data['settings'].setdefault('actionRules', [])
        before = len(rows)
        rows[:] = [r for r in rows if r.get('id') != m.group(1)]
        if len(rows) == before:
            return h.err(404, 'Правило не найдено')
        app.cfg.save()
    return h.send(200, {'ok': True})


@ext.route('POST', r'actions/rules/([0-9a-f]{12})/test')
def rules_test(h, app, m):
    rule = app.actions.rule(m.group(1))
    if not rule:
        return h.err(404, 'Правило не найдено')
    d = h.body()
    if not isinstance(d, dict):
        d = {}
    cid = str(d.get('cam') or '')
    if not cid:
        cid = _cam_ids(app)[0] if _cam_ids(app) else ''
    kind = str(d.get('kind') or rule.get('trigger') or 'motion')
    if kind not in actions.TRIGGERS:
        kind = rule.get('trigger') or 'motion'
    app.actions.run(rule, kind, cid, 'Проверка правила: ' + str(rule.get('name') or ''))
    return h.send(200, {'ok': True, 'text': 'Правило выполнено'})


@ext.route('GET', r'actions/log')
def log_get(h, app, m):
    return h.send(200, {'runs': app.actions.log_rows()}, headers={'Cache-Control': 'no-store'})


@ext.on_start
def start(app):
    app.actions = actions.Actions(app, log=lambda s: print(s, flush=True))
