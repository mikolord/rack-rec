"""Lights / night mode of a camera and the guard (Claude).
GET  /api/cameras/<id>/light                     -> {ok, ircut: {mode, modes}|None, aux: [{cmd, name, state}], relays: [{token}]}
POST /api/cameras/<id>/light  {op: ircut, mode} | {op: aux, cmd} | {op: relay, token, on} | {op: light, on}   (anyone who may see it)
GET  /api/guard                                   -> {mode: off|home|away}
POST /api/guard  {mode}                           -> any logged-in user arms / disarms («Снято» / «Дома» / «Ушёл»)
The camera's own light setting (cam.light: mode off|always|motion|night, on/off command) is applied here: on motion the light
goes on and goes off `hold` seconds after the motion ends; «night» = only from 20:00 till 07:00."""
import threading, time
from datetime import datetime
from . import ext, light, onvif

DEMO = {'ircut': {'mode': 'AUTO', 'modes': ['AUTO', 'ON', 'OFF']},
        'aux': [{'cmd': 'tt:Light|On', 'name': 'Подсветка', 'state': 'on'}, {'cmd': 'tt:Light|Off', 'name': 'Подсветка', 'state': 'off'},
                {'cmd': 'tt:IRLamp|On', 'name': 'ИК-подсветка', 'state': 'on'}, {'cmd': 'tt:IRLamp|Off', 'name': 'ИК-подсветка', 'state': 'off'}],
        'relays': []}
_cache, _lock = {}, threading.Lock()
_timers = {}


def _creds(app, cam):
    host = app.host(cam)
    if not host:
        raise ValueError('У камеры нет адреса')
    return host, cam.get('user') or '', cam.get('password') or ''


def _cam(h, app, cid, action='view'):
    cam = app.cfg.camera(cid)
    return cam if cam and h.may(cid, action) else None


@ext.route('GET', r'cameras/([0-9a-f]{8})/light', role='viewer')
def light_get(h, app, m):
    cam = _cam(h, app, m.group(1))
    if not cam:
        return h.err(404, 'Камера не найдена')
    if cam['url'].startswith('demo://'):
        return h.send(200, dict(DEMO, ok=True, demo=True))
    with _lock:
        hit = _cache.get(cam['id'])
    if hit and time.time() - hit[0] < 60 and 'refresh=1' not in h.path:
        return h.send(200, dict(hit[1], ok=True))
    try:
        st = light.state(*_creds(app, cam))
    except (onvif.OnvifError, ValueError) as e:
        return h.send(200, {'ok': False, 'error': str(e)})
    with _lock:
        _cache[cam['id']] = (time.time(), st)
    return h.send(200, dict(st, ok=True), headers={'Cache-Control': 'no-store'})


def switch(app, cam, on):
    """the camera's configured light: on / off"""
    lt = cam.get('light') or {}
    if cam['url'].startswith('demo://'):
        return
    if lt.get('kind') == 'relay' and lt.get('token'):
        light.relay(*_creds(app, cam), lt['token'], on)
    elif lt.get('on' if on else 'off'):
        light.aux(*_creds(app, cam), lt['on' if on else 'off'])
    else:
        raise ValueError('Свет у камеры не настроен')


@ext.route('POST', r'cameras/([0-9a-f]{8})/light', role='viewer')
def light_post(h, app, m):
    cam = _cam(h, app, m.group(1), 'manage')
    if not cam:
        return h.err(404, 'Камера не найдена')
    d = h.body()
    op = d.get('op')
    if op not in ('ircut', 'aux', 'relay', 'light'):
        return h.err(400, 'Неизвестная команда')
    try:
        if cam['url'].startswith('demo://'):
            pass
        elif op == 'ircut':
            light.set_ircut(*_creds(app, cam), str(d.get('mode') or '').upper())
        elif op == 'aux':
            light.aux(*_creds(app, cam), str(d.get('cmd') or ''))
        elif op == 'relay':
            light.relay(*_creds(app, cam), str(d.get('token') or ''), bool(d.get('on')))
        elif op == 'light':
            switch(app, cam, bool(d.get('on')))
        else:
            return h.err(400, 'Неизвестная команда')
    except (onvif.OnvifError, ValueError) as e:
        return h.send(200, {'ok': False, 'error': str(e)})
    with _lock:
        _cache.pop(cam['id'], None)
    return h.send(200, {'ok': True})


# ---- automatic light on motion
def _night(now=None):
    hr = (now or datetime.now()).hour
    return hr >= 20 or hr < 7


def _on_motion(app, cid, phase):
    cam = app.cfg.camera(cid)
    lt = (cam or {}).get('light') or {}
    mode = lt.get('mode')
    if phase not in ('start', 'end') or mode not in ('motion', 'night'):
        return
    with _lock:
        t = _timers.pop(cid, None)
    if t:
        t.cancel()
    if phase == 'start':
        if mode == 'night' and not _night():
            return
        switch(app, cam, True)
    else:
        def off():
            with _lock:
                _timers.pop(cid, None)
            c = app.cfg.camera(cid)
            if c:
                try:
                    switch(app, c, False)
                except Exception:
                    pass
        t = threading.Timer(int(lt.get('hold') or 30), off)
        t.daemon = True
        with _lock:
            _timers[cid] = t
        t.start()


def _always(app):
    """«всегда»: keep the light on (some cameras switch it off by themselves after a while)"""
    while True:
        for cam in list(app.cfg.cameras):
            if (cam.get('light') or {}).get('mode') == 'always' and cam.get('enabled', True):
                try:
                    switch(app, cam, True)
                except Exception:
                    pass
        time.sleep(600)


@ext.on_start
def start(app):
    app.alarms.listeners.append(lambda cid, phase: _on_motion(app, cid, phase))
    threading.Thread(target=_always, args=(app,), daemon=True).start()


# ---- guard
GUARD_TEXT = {'off': 'Охрана снята', 'home': 'Охрана «Дома»: следят камеры периметра', 'away': 'Охрана «Ушёл»: следят все охранные камеры'}


@ext.route('GET', r'guard', role='viewer')
def guard_get(h, app, m):
    return h.send(200, {'mode': app.alarms.arm_mode()}, headers={'Cache-Control': 'no-store'})


@ext.route('POST', r'guard', role='viewer')
def guard_post(h, app, m):
    mode = h.body().get('mode')
    if mode not in GUARD_TEXT:
        return h.err(400, 'Режим: off | home | away')
    with app.cfg.lock:
        app.cfg.data['settings']['arm'] = mode
        app.cfg.save()
    u = h.current_user() or {}
    text = GUARD_TEXT[mode] + (' (' + u.get('name') + ')' if u.get('name') else '')
    try:
        app.alarms.events.add('system', '', text)
    except Exception:
        pass
    app.alarms.hook('system', '', text)
    app.changed()
    return h.send(200, {'ok': True, 'mode': mode, 'text': GUARD_TEXT[mode]})
