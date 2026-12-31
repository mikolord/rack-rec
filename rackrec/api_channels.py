"""Explicit, administrator-only NVR channel preview and import."""
import ipaddress
import re
import secrets
import threading
import time
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from . import channels, ext, ff, onvif, recorders

_PREVIEWS = {}
_LOCK = threading.Lock()
_TTL = 300
_TEMPLATES = {'dahua': '', 'hikvision': '', 'tiandy': 'Tiandy', 'xmeye': 'Xiongmai (XMEye)'}


def _address(value):
    try:
        return str(ipaddress.ip_address(str(value).strip()))
    except ValueError:
        raise ValueError('Укажи IP-адрес регистратора') from None


def _clean_url(url, host):
    clean, _, _ = ff.normalize(url)
    parsed = urlsplit(clean)
    if parsed.scheme not in ('rtsp', 'rtsps') or parsed.hostname != host or parsed.fragment:
        raise ValueError('Некорректный адрес канала')
    if any(re.search(r'pass|user|auth|token|secret|key', key, re.I) for key, _ in parse_qsl(parsed.query, keep_blank_values=True)):
        raise ValueError('Секреты в адресе потока недопустимы')
    return clean


def _manual_path(value, required):
    value = str(value or '')
    if not value and not required:
        return ''
    if not value.startswith('/') or value.count('{ch}') != 1 or re.search(r'[\s\x00-\x1f#{}]', value.replace('{ch}', '')):
        raise ValueError('Путь должен начинаться с / и содержать один {ch}')
    return value


def _rows(data):
    host = _address(data.get('host'))
    mode = data.get('mode')
    user = str(data.get('user') or '')[:80]
    password = str(data.get('password') or '')[:120]
    if mode == 'onvif':
        rows = channels.channels(host, user, password)
    elif isinstance(mode, str) and (mode in _TEMPLATES or mode == 'manual'):
        port = data.get('rtspPort', 554)
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError('Проверь порт RTSP')
        count = data.get('count')
        if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 64:
            raise ValueError('Число каналов: от 1 до 64')
        if mode == 'manual':
            main = _manual_path(data.get('path'), True)
            sub = _manual_path(data.get('subPath'), False)
            bracketed = '[' + host + ']' if ':' in host else host
            rows = [{'ch': n, 'main': 'rtsp://' + bracketed + main.replace('{ch}', str(n)),
                     'sub': 'rtsp://' + bracketed + sub.replace('{ch}', str(n)) if sub else ''} for n in range(1, count + 1)]
        else:
            rows = channels.guess(host, _TEMPLATES[mode], mode, count)
        if port != 554:
            for row in rows:
                for field in ('main', 'sub'):
                    if row.get(field):
                        parsed = urlsplit(row[field])
                        row[field] = urlunsplit(parsed._replace(netloc=parsed.netloc + ':' + str(port)))
    else:
        raise ValueError('Выбери способ получения каналов')
    if not isinstance(rows, list) or len(rows) > 256:
        raise ValueError('Некорректный список каналов')
    result = []
    seen_ch, seen_urls, seen_sources = set(), set(), set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('Некорректный канал')
        ch = row.get('ch')
        if isinstance(ch, bool) or not isinstance(ch, int) or not 1 <= ch <= 256 or ch in seen_ch:
            raise ValueError('Повторяющийся или неверный номер канала')
        main = _clean_url(row.get('main', ''), host)
        sub = _clean_url(row['sub'], host) if row.get('sub') else ''
        source = str(row.get('source') or '')[:200]
        if main in seen_urls or (sub and (sub in seen_urls or sub == main)) or (source and source in seen_sources):
            raise ValueError('Каналы содержат повторяющиеся потоки')
        name = re.sub(r'[\x00-\x1f\x7f]', '', str(row.get('name') or f'Канал {ch}')).strip()[:60] or f'Канал {ch}'
        result.append({'ch': ch, 'name': name, 'main': main, 'sub': sub, 'source': source})
        seen_ch.add(ch)
        seen_urls.add(main)
        if sub:
            seen_urls.add(sub)
        if source:
            seen_sources.add(source)
    return host, mode, user, password, result


@ext.route('POST', r'nvr/channels/preview')
def preview(h, app, match):
    try:
        host, mode, user, password, rows = _rows(h.body())
    except (ValueError, onvif.OnvifError):
        return h.err(400, 'Не удалось получить каналы. Проверь адрес, способ и параметры регистратора.')
    token = secrets.token_urlsafe(24)
    now = time.time()
    with _LOCK:
        for key in list(_PREVIEWS):
            if _PREVIEWS[key]['expires'] <= now:
                del _PREVIEWS[key]
        # Bound both credential lifetime and the number of cleanup timers.
        if len(_PREVIEWS) >= 32:
            return h.err(429, 'Слишком много списков каналов. Подожди несколько минут')
        _PREVIEWS[token] = {'owner': h.viewer_key(), 'expires': now + _TTL, 'host': host, 'mode': mode,
                            'user': user, 'password': password, 'rows': rows}
    def expire():
        with _LOCK:
            _PREVIEWS.pop(token, None)
    timer = threading.Timer(_TTL, expire)
    timer.daemon = True
    timer.start()
    return h.send(200, {'ok': True, 'preview': token, 'channels': [{'ch': r['ch'], 'name': r['name']} for r in rows]})


@ext.route('POST', r'nvr/channels/import')
def import_channels(h, app, match):
    data = h.body()
    title = recorders.name(data.get('recorderName', ''), optional=True)
    token = str(data.get('preview') or '')
    chosen = data.get('channels')
    if not isinstance(chosen, list) or not chosen or len(chosen) > 64 or any(isinstance(x, bool) or not isinstance(x, int) for x in chosen) or len(set(chosen)) != len(chosen):
        return h.err(400, 'Выбери каналы для добавления')
    with _LOCK:
        preview_data = _PREVIEWS.pop(token, None)
    if not preview_data or preview_data['expires'] <= time.time() or preview_data['owner'] != h.viewer_key():
        return h.err(400, 'Список устарел. Получи каналы заново')
    rows = {r['ch']: r for r in preview_data['rows']}
    if any(ch not in rows for ch in chosen):
        return h.err(400, 'В списке есть неизвестный канал')
    from .server import camera_fields
    new = []
    try:
        for ch in chosen:
            row = rows[ch]
            cam = camera_fields({'name': row['name'], 'url': row['main'], 'sub': row['sub'],
                                 'user': preview_data['user'], 'password': preview_data['password'], 'record': 'off'}, None)
            cam.update(id=secrets.token_hex(4), created=int(time.time()),
                       nvr={'host': preview_data['host'], 'channel': ch if preview_data['mode'] in _TEMPLATES else None,
                            'ordinal': ch, 'family': preview_data['mode'], 'source': row['source'] or None})
            new.append(cam)
    except ValueError:
        return h.err(400, 'Некорректные данные канала')
    with app.cfg.lock:
        urls = {c['url'] for c in app.cfg.cameras}
        if len(app.cfg.cameras) + len(new) > 64:
            return h.err(400, 'Слишком много камер: максимум 64')
        def identity(cam):
            info = cam.get('nvr') or {}
            if info.get('source'):
                return (recorders.endpoint(cam), 'source', info['source'])
            if info.get('channel') is not None:
                return (recorders.endpoint(cam), info.get('family'), info['channel'])
            return None
        identities = {identity(c) for c in app.cfg.cameras} - {None}
        if any(c['url'] in urls or identity(c) in identities for c in new):
            return h.err(409, 'Один из каналов уже добавлен')
        before = len(app.cfg.cameras)
        recorders.set_import_name(app.cfg.cameras, new, title)
        app.cfg.cameras.extend(new)
        try:
            app.cfg.save()
        except Exception:
            del app.cfg.cameras[before:]
            raise
    app.changed()
    return h.send(200, {'ok': True, 'count': len(new)})
