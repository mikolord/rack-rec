"""Administrator-only analytics, on-demand capacity checks and stream budget."""
import threading

from . import ai_managed, ai_worker, analytics, ext

_instances = []


@ext.on_start
def start(app):
    app.analytics = analytics.Bridge(app)
    _instances.append(app.analytics)
    threading.Thread(target=app.analytics.run, daemon=True, name='frigate-events').start()


@ext.on_stop
def stop():
    for bridge in _instances:
        bridge.stop.set()
        bridge.changed.set()


@ext.route('GET', r'frigate')
def read(h, app, m):
    h.send(200, app.analytics.public(), headers={'Cache-Control': 'no-store'})


def candidate(app, body):
    return analytics.config(body, app.analytics.read(), {c['id'] for c in app.cfg.cameras})


@ext.route('PUT', r'frigate')
def save(h, app, m):
    body = h.body()
    if h.confirm(body, 'изменение видеоаналитики'):
        return
    if body == {'enabled': False}:
        settings = dict(app.analytics.read(), enabled=False)
    else:
        settings = candidate(app, body)
    if settings['enabled'] and settings['source'] in ('local', 'managed'):
        managed = settings['source'] == 'managed'
        (ai_managed if managed else ai_worker).ready(app)
        available = {c['id'] for c in app.cfg.cameras if c.get('enabled', True)}
        if set(settings['videoCameras' if managed else 'localCameras']) - available:
            return h.err(400, 'Камера выключена. Обновите список камер')
    elif settings['enabled']:
        probe = analytics.measure(analytics.get(settings, 'stats'), len(settings['mapping']))
        if set(settings['mapping'].values()) - set(probe['names']):
            return h.err(400, 'Не все выбранные камеры есть в Frigate. Обновите список камер')
    app.analytics.store(settings)
    return read(h, app, m)


@ext.route('POST', r'frigate/check')
def check(h, app, m):
    body = h.body()
    count = body.get('count', 1)
    if type(count) is not int or not 1 <= count <= 64:
        return h.err(400, 'Выберите от 1 до 64 камер')
    if not app.analytics.testing.acquire(False):
        return h.err(409, 'Проверка уже выполняется')
    try:
        c = candidate(app, dict(body, enabled=False, mapping={}))
        managed = c['source'] == 'managed'
        target = c['fps'] if managed else 5
        result = dict(local=analytics.local_check(count, target), targetFps=target)
        if managed:
            try:
                ai_managed.ready(app)
                result['module'] = True
                status = app.analytics.public()['status']
                if status.get('streams'):
                    result['streams'] = status['streams']
                    result['active'] = status.get('active', 0)
                    result['grade'] = status.get('grade', '')
            except ValueError as e:
                result['module'] = False
                result['error'] = str(e)
        if ai_worker.installed(app):
            try:
                result['detector'] = ai_worker.check(app, count, target)
            except ValueError as e:
                result['detectorError'] = str(e)
        if c['url'] and c['source'] == 'remote':
            try:
                result['remote'] = analytics.measure(analytics.get(c, 'stats'), count)
            except ValueError as e:
                result['error'] = str(e)
        result['verdict'] = analytics.verdict(result, c['source'] == 'remote' and bool(c['url']), target)
        if managed and not result.get('module'):
            result['verdict'] = 'Встроенный Frigate сейчас недоступен'
        elif result.get('streams') and result.get('active', 0) < len(result['streams']):
            result['verdict'] = 'Нет видео с части выбранных камер. Проверь потоки перед оценкой нагрузки'
        return h.send(200, result, headers={'Cache-Control': 'no-store'})
    finally:
        app.analytics.testing.release()


@ext.route('PUT', r'live/limit')
def limit(h, app, m):
    body = h.body()
    n = body.get('limit')
    if 'preferCopy' in body and type(body['preferCopy']) is not bool:
        return h.err(400, 'Неизвестный режим выбора потока')
    if type(n) is not int or not 1 <= n <= 25:
        return h.err(400, 'Выберите от 1 до 25 потоков')
    with app.cfg.lock:
        settings = app.cfg.data['settings']
        old = dict(settings)
        settings['liveLimit'] = n
        settings['preferCopy'] = body.get('preferCopy', settings.get('preferCopy', True))
        try:
            app.cfg.save()
        except Exception:
            settings.clear()
            settings.update(old)
            raise
        app.live.limit = n
    h.send(200, {'liveLimit': n, 'preferCopy': settings['preferCopy']})
