"""Upload of finished recordings to an FTP / FTPS server (rackrec/uploader.py).
GET  /api/upload        -> {conf (no password), status}
PUT  /api/upload        {enabled, proto, host, port, user, password?, dir, keep_local_hours, cams}
POST /api/upload/test   same fields (an empty password = the saved one) -> {ok, text}
POST /api/upload/now    check for new files right away"""
import os
from . import ext, uploader

UP = {}


def _conf(app):
    return app.cfg.data.get('upload') or {}


@ext.on_start
def start(app):
    up = uploader.Uploader(app.recorder, os.path.dirname(app.snapdir), lambda: _conf(app), lambda: app.cfg.cameras, log=print)
    UP['up'] = up
    up.start()


@ext.route('GET', r'upload')
def get(h, app, m):
    up = UP.get('up')
    return h.send(200, {'conf': uploader.public(_conf(app)), 'status': up.info() if up else {'state': 'off'}}, headers={'Cache-Control': 'no-store'})


@ext.route('PUT', r'upload')
def put(h, app, m):
    with app.cfg.lock:
        conf, err = uploader.clean_conf(h.body(), _conf(app))
        if err:
            return h.err(400, err)
        app.cfg.data['upload'] = conf
        app.cfg.save()
    if UP.get('up'):
        UP['up'].poke()
    return h.send(200, {'ok': True, 'conf': uploader.public(conf)})


@ext.route('POST', r'upload/test')
def test(h, app, m):
    conf, err = uploader.clean_conf(dict(h.body(), enabled=False), _conf(app))
    if err:
        return h.send(200, {'ok': False, 'text': err})
    ok, text = uploader.test(conf)
    return h.send(200, {'ok': ok, 'text': text})


@ext.route('POST', r'upload/now')
def now(h, app, m):
    if UP.get('up'):
        UP['up'].poke()
    return h.send(200, {'ok': True})
