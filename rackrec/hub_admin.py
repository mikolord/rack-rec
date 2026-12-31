"""Small recorder-owned allowlist for Hub administration. No raw config crosses the wire."""
import copy
import hashlib
import json
import re
import secrets

from . import ai_managed, ai_worker
from .alarms import DEFAULT_NOTIFY
from .hub import DENIED, STALE
from .identity import require

LIMITS = {'keepDays': (1, 365), 'eventDays': (1, 365), 'sensitivity': (1, 10)}
FLAGS = {'notifyMotion': 'motion', 'notifyObject': 'object'}


def validate(changes):
    require(type(changes) is dict and changes and changes.keys() <= LIMITS.keys() | FLAGS.keys(),
            'Выбери доступные настройки объекта.')
    for key, value in changes.items():
        if key in FLAGS:
            require(type(value) is bool, 'Проверь настройки уведомлений.')
        else:
            low, high = LIMITS[key]
            require(type(value) is int and low <= value <= high, 'Значение вне допустимого диапазона.')


def snapshot(connector):
    from .server import VERSION
    app = connector.hub.app
    data = app.cfg.data
    settings = data['settings']
    notify = {**DEFAULT_NOTIFY, **(settings.get('notify') or {})}
    ai = data.get('frigate') or {}
    fields = dict(keepDays=settings.get('keepDays', 14), eventDays=settings.get('eventDays', 30),
                  notifyMotion=bool(notify['motion']), notifyObject=bool(notify['object']),
                  sensitivity=ai.get('sensitivity', 8))
    channels = {key: bool((settings.get(key) or {}).get('enabled')) for key in ('telegram', 'email', 'webhook')}
    revision = hashlib.sha256(json.dumps([connector.run_id, data.get('hubAdminRevision'), fields],
                                         sort_keys=True).encode()).hexdigest()
    return dict(revision=revision, settings=fields, channels=channels, analyticsEnabled=bool(ai.get('enabled')),
                version=VERSION, total=len(app.cfg.cameras), disk=app.disk())


def execute(connector, op, args):
    hub = connector.hub
    with hub.cfg.lock:
        require(connector.active() and connector.permitted(None, op), DENIED, 403)
        result = snapshot(connector)
        if op == 'admin_read':
            require(args == {}, DENIED, 403)
            return result
        require(op == 'admin_write' and type(args) is dict and set(args) == {'revision', 'settings'}, DENIED, 403)
        require(args['revision'] == result['revision'], STALE, 409)
        changes = args['settings']
        validate(changes)
        data = hub.cfg.data
        settings = copy.deepcopy(data['settings'])
        updates = {'settings': settings, 'hubAdminRevision': secrets.token_hex(16)}
        for key, value in changes.items():
            if key in FLAGS:
                settings.setdefault('notify', {})[FLAGS[key]] = value
            elif key == 'sensitivity':
                if value != result['settings'][key]:
                    ai = data.get('frigate')
                    if not ai:
                        # Preserve the same auto-selected backend as analytics.Bridge.public.
                        source = ('managed' if ai_managed.installed(hub.app) else
                                  'local' if ai_worker.installed(hub.app) else 'remote')
                        ai = dict(source=source)
                    updates['frigate'] = dict(ai, sensitivity=value)
            else:
                require(value >= result['settings'][key], 'Сокращение срока доступно на объекте.')
                settings[key] = value
        previous = {key: data[key] for key in updates if key in data}
        try:
            data.update(updates)
            hub.cfg.save()
        except Exception:
            for key in updates:
                data.pop(key, None)
            data.update(previous)
            raise
        journal = getattr(hub.app, 'journal', None)
        if journal:
            journal.add('user', 'Viora Hub · изменены настройки объекта · ' + ', '.join(sorted(changes)), level='info')
        return snapshot(connector)


def checked_result(payload):
    """Treat even an enrolled recorder's response as untrusted input."""
    require(len(payload) <= 4096, DENIED, 502)
    row = json.loads(payload)
    valid = (type(row) is dict and set(row) == {'revision', 'settings', 'channels', 'analyticsEnabled',
                                               'version', 'total', 'disk'}
             and isinstance(row['revision'], str) and re.fullmatch('[a-f0-9]{64}', row['revision'])
             and isinstance(row['version'], str) and re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,6}){2}', row['version'])
             and type(row['total']) is int and 0 <= row['total'] <= 100000
             and type(row['analyticsEnabled']) is bool and type(row['channels']) is dict
             and set(row['channels']) == {'telegram', 'email', 'webhook'}
             and all(type(v) is bool for v in row['channels'].values())
             and type(row['settings']) is dict and set(row['settings']) == LIMITS.keys() | FLAGS.keys())
    require(valid, DENIED, 502)
    disk = row['disk']
    require(disk is None or (type(disk) is dict and set(disk) == {'total', 'free'}
                             and all(type(v) is int for v in disk.values())
                             and 0 <= disk['free'] <= disk['total'] < 2**64), DENIED, 502)
    validate(row['settings'])
    return row
