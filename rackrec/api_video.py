"""Real camera video settings (ONVIF Media): codec, resolution, frame rate, bitrate, key-frame interval of every stream profile.
GET  /api/cameras/<id>/video  -> {profiles: [{token, name, codec, width, height, fps, bitrate, gop, options, role}]}
PUT  /api/cameras/<id>/video  {token, width, height, fps, bitrate, codec, gop} -> applied on the camera itself, then the stream is re-read."""
import threading
from . import camconfig, ext, ff, onvif


def _creds(app, cam):
    host = app.host(cam)
    if not host:
        raise ValueError('У камеры нет адреса')
    return host, cam.get('user') or '', cam.get('password') or ''


def _role(profiles):
    """tag the biggest profile «main» and the smallest «sub» (the same rule Rack Rec used when it connected the camera)"""
    area = lambda p: (p['width'] or 0) * (p['height'] or 0)
    order = sorted(profiles, key=area, reverse=True)
    for p in profiles:
        p['role'] = ''
    if order:
        order[0]['role'] = 'main'
    if len(order) > 1:
        order[-1]['role'] = 'sub'


@ext.route('GET', r'cameras/([0-9a-f]{8})/video')
def video_get(h, app, m):
    cam = app.cfg.camera(m.group(1))
    if not cam:
        return h.err(404, 'Камера не найдена')
    if cam['url'].startswith('demo://'):
        return h.send(200, {'ok': True, 'demo': True, 'profiles': []})
    try:
        host, user, pw = _creds(app, cam)
        profiles = camconfig.get(host, user, pw)
    except (onvif.OnvifError, ValueError) as e:
        return h.send(200, {'ok': False, 'error': str(e)})
    _role(profiles)
    return h.send(200, {'ok': True, 'profiles': profiles}, headers={'Cache-Control': 'no-store'})


@ext.route('PUT', r'cameras/([0-9a-f]{8})/video')
def video_put(h, app, m):
    cam = app.cfg.camera(m.group(1))
    if not cam:
        return h.err(404, 'Камера не найдена')
    d = h.body()
    token = str(d.get('token') or '')
    if not token:
        return h.err(400, 'Не указан профиль')
    args = {}
    for k in ('width', 'height', 'fps', 'bitrate', 'gop'):
        if d.get(k) is not None:
            if isinstance(d[k], bool) or not isinstance(d[k], (int, float)):
                return h.err(400, 'Неверное значение: ' + k)
            args[k] = int(d[k])
    if d.get('codec'):
        args['codec'] = str(d['codec'])[:10]
    try:
        host, user, pw = _creds(app, cam)
        camconfig.set(host, user, pw, token, **args)
    except (onvif.OnvifError, ValueError) as e:
        return h.send(200, {'ok': False, 'error': str(e)})

    def reread():
        """the camera restarts its streams: wait a little, read the new numbers, restart the recorder"""
        import time
        time.sleep(4)
        for key, url_key in (('', 'url'), ('sub_', 'sub')):
            if not cam.get(url_key):
                continue
            probe_cam = dict(cam, url=cam[url_key])
            try:
                info = ff.probe(probe_cam)
            except ff.FFError:
                continue
            with app.cfg.lock:
                if key == '':
                    cam.update({k: info[k] for k in ('codec', 'width', 'height', 'fps', 'audio') if k in info})
                else:
                    cam['sub_codec'] = info['codec']
                app.cfg.save()
        app.changed()
    threading.Thread(target=reread, daemon=True).start()
    return h.send(200, {'ok': True})
