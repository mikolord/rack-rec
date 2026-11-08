"""What the camera can do, asked from the camera itself over ONVIF (nothing is changed on it).
GET /api/cameras/<id>/caps[?refresh=1] -> {ok, device: {manufacturer, model, firmware}, features: [{id, label, ok, detail}],
                                           codecs: ['h264', ...], topics: [...], error}
The answer is cached for 10 minutes: asking takes several round trips and cameras dislike many sessions."""
import threading, time
import xml.etree.ElementTree as ET
from . import camconfig, ext, onvif, onvif_events

TTL = 600
_cache, _lock = {}, threading.Lock()

# what a camera's event topics mean (matched on the lower-cased topic path)
EVENT_KINDS = [
    ('motion', 'Движение', ('motion',)),
    ('human', 'Человек', ('human', 'people', 'person', 'pedestrian')),
    ('vehicle', 'Машина', ('vehicle', 'car', 'motor')),
    ('animal', 'Животное', ('animal', 'pet')),
    ('face', 'Лицо', ('face',)),
    ('line', 'Пересечение линии', ('linedetector', 'linecross', 'tripwire', 'crossline')),
    ('zone', 'Вторжение в зону', ('fielddetector', 'intrusion', 'regionentr', 'regionexit', 'areaintrusion')),
    ('tamper', 'Закрыли или повернули камеру', ('tamper', 'globalscenechange', 'imagetoo')),
    ('audio', 'Громкий звук', ('audio', 'sound', 'loudness')),
    ('input', 'Тревожный вход', ('digitalinput', 'alarminput', 'io/')),
]


def _leaf_topics(body):
    """every full topic path in the camera's TopicSet"""
    found = []

    def walk(node, path):
        name = onvif.tag(node)
        here = path + [name]
        if any(k.endswith('}topic') and v.lower() == 'true' for k, v in node.attrib.items()):
            found.append('/'.join(here))
        for child in node:
            if onvif.tag(child) not in ('MessageDescription', 'Source', 'Data', 'Key'):
                walk(child, here)
    for ts in body.iter():
        if onvif.tag(ts) == 'TopicSet':
            for child in ts:
                walk(child, [])
            break
    return found


def _has(root, name):
    """a service block (Analytics, PTZ …) with an address inside"""
    for e in root.iter():
        if onvif.tag(e) == name and any(onvif.tag(x) == 'XAddr' and x.text for x in e.iter()):
            return True
    return False


def ask(ip, user, pw):
    port = onvif.find_port(ip, onvif.PORTS)
    if not port:
        raise onvif.OnvifError('Камера не отвечает по ONVIF')
    c = onvif.Onvif(ip, port, user, pw)
    c.sync_clock()
    out = {'device': {}, 'features': [], 'codecs': [], 'topics': []}
    try:
        out['device'] = c.info()
    except onvif.OnvifError:
        pass
    caps = c.call('<tds:GetCapabilities><tds:Category>All</tds:Category></tds:GetCapabilities>')
    audio = False
    try:
        prof = c.call('<trt:GetProfiles/>', c.media_url())
        audio = any(onvif.tag(e) == 'AudioEncoderConfiguration' for e in prof.iter())
    except onvif.OnvifError:
        pass
    topics = []
    ev = None
    try:
        ev = onvif_events._endpoint(c)
        if ev:
            body = onvif_events._call(c, ev, 'GetEventProperties')
            topics = _leaf_topics(body) or []
    except (onvif.OnvifError, OSError, ValueError):
        pass
    try:
        out['codecs'] = sorted({k for p in camconfig.get(ip, user, pw) for k in (p.get('options') or {}).get('codecs', [])})
    except onvif.OnvifError:
        pass
    out['topics'] = topics
    low = [t.lower() for t in topics]
    F = out['features']
    F.append({'id': 'ptz', 'label': 'Поворот и приближение (PTZ)', 'ok': _has(caps, 'PTZ'), 'detail': ''})
    F.append({'id': 'audio', 'label': 'Звук с камеры', 'ok': audio, 'detail': ''})
    F.append({'id': 'events', 'label': 'События от самой камеры', 'ok': bool(ev), 'detail': '' if ev else 'Сервис событий недоступен: движение определит Rack Rec по видео.'})
    for fid, label, keys in EVENT_KINDS:
        hit = [t for t, l in zip(topics, low) if any(k in l for k in keys)]
        if hit or fid == 'motion':
            F.append({'id': 'ev_' + fid, 'label': label, 'ok': bool(hit), 'detail': hit[0].split('/', 1)[-1][:70] if hit else ''})
        elif ev:
            F.append({'id': 'ev_' + fid, 'label': label, 'ok': False, 'detail': ''})
    F.append({'id': 'analytics', 'label': 'Встроенная аналитика', 'ok': _has(caps, 'Analytics'), 'detail': ''})
    F.append({'id': 'imaging', 'label': 'Настройки изображения (яркость, день/ночь)', 'ok': _has(caps, 'Imaging'), 'detail': ''})
    F.append({'id': 'io', 'label': 'Тревожные входы и выходы', 'ok': _has(caps, 'DeviceIO'), 'detail': ''})
    F.append({'id': 'rec', 'label': 'Запись на карту памяти или в камере', 'ok': _has(caps, 'Recording') or _has(caps, 'Replay') or _has(caps, 'Search'), 'detail': ''})
    return out


def _demo():
    yes = lambda i, l, d='': {'id': i, 'label': l, 'ok': True, 'detail': d}
    return {'device': {'manufacturer': 'Rack Rec', 'model': 'Демо-камера', 'firmware': ''}, 'codecs': ['h264'], 'topics': [],
            'features': [yes('events', 'События от самой камеры'), yes('ev_motion', 'Движение'), yes('audio', 'Звук с камеры')],
            'demo': True}


@ext.route('GET', r'cameras/([0-9a-f]{8})/caps')
def caps(h, app, m):
    cid = m.group(1)
    cam = app.cfg.camera(cid)
    if not cam:
        return h.err(404, 'Камера не найдена')
    if cam['url'].startswith('demo://'):
        return h.send(200, dict(_demo(), ok=True))
    refresh = 'refresh=1' in (h.path.split('?', 1)[1] if '?' in h.path else '')
    with _lock:
        hit = _cache.get(cid)
    if hit and not refresh and time.time() - hit[0] < TTL:
        return h.send(200, hit[1], headers={'Cache-Control': 'no-store'})
    host = app.host(cam)
    if not host:
        return h.send(200, {'ok': False, 'error': 'У камеры нет адреса'})
    try:
        res = dict(ask(host, cam.get('user') or '', cam.get('password') or ''), ok=True)
    except (onvif.OnvifError, OSError, ValueError, ET.ParseError) as e:
        return h.send(200, {'ok': False, 'error': str(e)[:200] or 'Не удалось спросить камеру'})
    with _lock:
        _cache[cid] = (time.time(), res)
    return h.send(200, res, headers={'Cache-Control': 'no-store'})
