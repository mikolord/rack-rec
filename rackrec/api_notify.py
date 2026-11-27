"""Каналы уведомлений: почта (SMTP) и webhook (HTTP POST), проверка связи, журнал доставок, правила.

    GET  /api/notify/settings   → настройки каналов без паролей
    PUT  /api/notify/settings   → сохранить настройки каналов
    POST /api/notify/test       → проверить канал
    GET  /api/notify/log        → последние доставки
    GET  /api/notify/rules      → правила: событие × канал, камеры, тихие часы
    PUT  /api/notify/rules      → сохранить правила
"""
import re

from . import ext, notify

CHANNELS = ('telegram', 'email', 'webhook')
KINDS = ('motion', 'offline', 'system', 'object', 'alarm')


def email_fields(d, old):
    """-> (settings, error). An empty password keeps the saved one."""
    if not isinstance(d, dict):
        return None, 'Неверные настройки почты'
    host = str(d.get('host') or '').strip()[:120]
    if host and not re.fullmatch(r'[A-Za-z0-9._-]{1,120}', host):
        return None, 'Почтовый сервер: только имя или адрес без пробелов'
    port = d.get('port', old.get('port', 587))
    try:
        port = int(port or 587)
    except (TypeError, ValueError):
        return None, 'Порт почты: число'
    if not 1 <= port <= 65535:
        return None, 'Порт почты: от 1 до 65535'
    raw = d.get('to', old.get('to') or [])
    if isinstance(raw, str):
        raw = re.split(r'[,\s;]+', raw)
    to = [str(t).strip() for t in raw if str(t).strip()][:10]
    if any(not re.fullmatch(r'[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,}', t) for t in to):
        return None, 'Почта получателя: вида name@example.com'
    password = str(d.get('password') or '') or old.get('password', '')
    sender = str(d.get('sender') or '').strip()[:120]
    if sender and not re.fullmatch(r'[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,}', sender):
        return None, 'Почта отправителя: вида rackrec@example.com'
    return {'enabled': bool(d.get('enabled', old.get('enabled', False))), 'host': host, 'port': port,
            'user': str(d.get('user') or old.get('user') or '')[:120], 'password': password[:120],
            'sender': sender, 'to': to, 'secure': bool(d.get('secure', old.get('secure', False))),
            'starttls': bool(d.get('starttls', old.get('starttls', True)))}, None


def webhook_fields(d, old):
    """-> (settings, error). Header values are kept, but never given back to the browser."""
    if not isinstance(d, dict):
        return None, 'Неверные настройки webhook'
    url = str(d.get('url') or '').strip()[:500]
    if url and not re.match(r'^https?://[^\s/?#]+', url):
        return None, 'Webhook: полный адрес http:// или https://'
    headers = {}
    raw = d.get('headers')
    if isinstance(raw, str):
        headers = {}
        for line in raw.splitlines():
            if ':' not in line:
                continue
            key, value = line.split(':', 1)
            key, value = key.strip()[:64], value.strip()[:512]
            if key and value and not re.search(r'[\r\n]', key + value):
                headers[key] = value
    elif isinstance(raw, dict):
        for key, value in raw.items():
            key, value = str(key).strip()[:64], str(value).strip()[:512]
            if key and value and not re.search(r'[\r\n]', key + value):
                headers[key] = value
    if not headers:
        headers = dict(old.get('headers') or {})          # an empty field keeps the saved headers
    return {'enabled': bool(d.get('enabled', old.get('enabled', False))), 'url': url, 'headers': headers}, None


def email_public(em):
    return {'enabled': bool(em.get('enabled')), 'host': em.get('host', ''), 'port': em.get('port', 587),
            'user': em.get('user', ''), 'sender': em.get('sender', ''), 'to': list(em.get('to') or []),
            'hasPassword': bool(em.get('password')), 'secure': bool(em.get('secure')),
            'starttls': bool(em.get('starttls', True))}


def webhook_public(wh):
    return {'enabled': bool(wh.get('enabled')), 'url': wh.get('url', ''),
            'headers': list((wh.get('headers') or {}).keys())}


@ext.route('GET', r'notify/settings')
def settings_get(h, app, m):
    s = app.cfg.data['settings']
    return h.send(200, {'email': email_public(s.get('email') or {}), 'webhook': webhook_public(s.get('webhook') or {})})


@ext.route('PUT', r'notify/settings')
def settings_put(h, app, m):
    d = h.body()
    with app.cfg.lock:
        s = app.cfg.data['settings']
        if 'email' in d:
            value, err = email_fields(d['email'], s.get('email') or {})
            if err:
                return h.send(200, {'ok': False, 'error': err})
            s['email'] = value
        if 'webhook' in d:
            value, err = webhook_fields(d['webhook'], s.get('webhook') or {})
            if err:
                return h.send(200, {'ok': False, 'error': err})
            s['webhook'] = value
        app.cfg.save()
    return h.send(200, {'ok': True, 'settings': {'email': email_public(app.cfg.data['settings'].get('email') or {}),
                                                'webhook': webhook_public(app.cfg.data['settings'].get('webhook') or {})}})


@ext.route('POST', r'notify/test')
def test(h, app, m):
    d = h.body()
    channel = str(d.get('channel') or '')
    s = app.cfg.data['settings']
    if channel == 'telegram':
        spec = dict(s.get('telegram') or {})
        if d.get('token'):
            spec['token'] = str(d['token'])[:100]
        if d.get('chats'):
            spec['chats'] = d['chats']
    elif channel == 'email':
        spec, err = email_fields(d.get('email') or {}, s.get('email') or {})
        if err:
            return h.send(200, {'ok': False, 'error': err})
    elif channel == 'webhook':
        spec, err = webhook_fields(d.get('webhook') or {}, s.get('webhook') or {})
        if err:
            return h.send(200, {'ok': False, 'error': err})
    else:
        return h.send(200, {'ok': False, 'error': 'Канал: telegram | email | webhook'})
    sender = notify.transport(channel, spec, log=print)
    if sender is None:
        return h.send(200, {'ok': False, 'error': 'Канал не настроен'})
    ok, message = sender.test()
    return h.send(200, {'ok': ok, 'text': message})


@ext.route('GET', r'notify/log')
def log_get(h, app, m):
    notifier = getattr(app.alarms, 'notifier', None)
    return h.send(200, {'deliveries': notifier.recent() if notifier else []})


def rules_fields(d):
    """-> (rules, error). A channel may have its own events, quiet hours and cameras."""
    if not isinstance(d, dict):
        return None, 'Неверные правила уведомлений'
    out = {}
    for channel, raw in d.items():
        if channel not in CHANNELS:
            continue
        if not isinstance(raw, dict):
            return None, 'Правило канала: некорректное'
        rule = {}
        events = raw.get('events')
        if events is not None:
            if not isinstance(events, dict):
                return None, 'События канала: набор галочек'
            rule['events'] = {k: bool(v) for k, v in events.items() if k in KINDS}
        quiet = raw.get('quiet')
        if quiet is not None:
            if not isinstance(quiet, list):
                return None, 'Тихие часы канала: список промежутков'
            hours = []
            for item in quiet[:4]:
                if not isinstance(item, (list, tuple)) or len(item) != 2:
                    return None, 'Тихие часы канала: время как «с» и «до»'
                try:
                    start, end = float(item[0]), float(item[1])
                except (TypeError, ValueError):
                    return None, 'Тихие часы канала: время как «с» и «до»'
                if not (0 <= start <= 24 and 0 <= end <= 24):
                    return None, 'Тихие часы канала: от 0 до 24'
                hours.append([start, end])
            rule['quiet'] = hours
        cams = raw.get('cameras')
        if cams is not None:
            if not isinstance(cams, list):
                return None, 'Камеры канала: список'
            rule['cameras'] = [str(c)[:64] for c in cams][:64]
        out[channel] = rule
    return out, None


@ext.route('GET', r'notify/rules')
def rules_get(h, app, m):
    settings = app.cfg.data['settings']
    rules = (settings.get('notify') or {}).get('rules') or {}
    cams = [{'id': str(c.get('id') or ''), 'name': str(c.get('name') or '')} for c in app.cfg.cameras]
    return h.send(200, {'rules': rules, 'cameras': cams})


@ext.route('PUT', r'notify/rules')
def rules_put(h, app, m):
    d = h.body()
    rules, err = rules_fields(d.get('rules') if isinstance(d, dict) else None)
    if err:
        return h.send(200, {'ok': False, 'error': err})
    with app.cfg.lock:
        settings = app.cfg.data['settings']
        section = settings.get('notify')
        if not isinstance(section, dict):
            section = {}
            settings['notify'] = section
        section['rules'] = rules
        app.cfg.save()
    return h.send(200, {'ok': True, 'rules': rules})
