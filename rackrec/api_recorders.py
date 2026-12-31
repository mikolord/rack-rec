"""Private recorder names and per-recorder Viora connection settings."""
import copy
import re

from . import ext, ff, recorders


def members(cfg, rid):
    return [c for c in cfg.cameras if recorders.identity(cfg, c) == rid]


def access_fields(access):
    if not isinstance(access, dict):
        raise ValueError('Проверь данные подключения')
    user, password = access.get('login'), access.get('secret')
    for value, maximum in ((user, 80), (password, 120)):
        if not isinstance(value, str) or len(value) > maximum or re.search(r'[\x00-\x1f\x7f]', value):
            raise ValueError('Проверь логин и пароль регистратора')
    if not user.strip() or not password:
        raise ValueError('Введи логин и пароль регистратора')
    return {'user': user.strip(), 'password': password}


@ext.route('PUT', r'recorders/(local|nvr-[0-9a-f]{16})')
def update(h, app, match):
    rid = match.group(1)
    data = h.body()
    if not isinstance(data, dict):
        return h.err(400, 'Проверь параметры регистратора')
    title = recorders.name(data.get('name'))
    creds = {}
    if 'access' in data:
        if rid == 'local':
            return h.err(400, 'У прямых камер свой логин и пароль для каждого подключения')
        if h.confirm(None, 'подключение к регистратору'):
            return
        creds = access_fields(data['access'])
    with app.cfg.lock:
        before = copy.deepcopy(members(app.cfg, rid))
    if not before:
        return h.err(404, 'Регистратор не найден')
    if creds:
        if not all(recorders.safe_access(c) for c in before):
            return h.err(400, 'Один из дополнительных потоков ведёт на другой адрес. Проверь настройки его камеры')
        test = next((c for c in before if c.get('enabled', True)), None)
        if not test:
            return h.err(409, 'Для проверки подключения включи хотя бы один канал')
        try:
            ff.probe(dict(test, **creds))
        except (ff.FFError, ValueError):
            return h.err(400, 'Не удалось открыть первый активный канал. Проверь доступность, логин и пароль. Изменения не сохранены')
    with app.cfg.lock:
        current = members(app.cfg, rid)
        if before != current:
            return h.err(409, 'Каналы изменились. Обнови список и попробуй снова')
        for other in recorders.list_for(app.cfg, app.cfg.cameras):
            if other['id'] != rid and other['name'].casefold() == title.casefold():
                return h.err(409, 'Это название уже занято другим регистратором')
        settings = app.cfg.data['settings']
        saved = settings.get('localRecorderName')
        try:
            if rid == 'local':
                settings['localRecorderName'] = title
            else:
                for cam in current:
                    cam['nvr']['name'] = title
                    cam.update(creds)
            app.cfg.save()
        except Exception:
            if saved is None:
                settings.pop('localRecorderName', None)
            else:
                settings['localRecorderName'] = saved
            for cam, old in zip(current, before):
                cam.clear()
                cam.update(old)
            raise
    if creds:
        for c in before:
            app.live.stop_camera(c['id'])
            app.status.pop(c['id'], None)
            app.ptz_cache.pop(c['id'], None)
        app.changed()
    return h.send(200, {'ok': True, 'count': len(before), 'tested': bool(creds)})
