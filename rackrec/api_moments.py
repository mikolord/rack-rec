"""Frames from the archive for the «moments» timeline (Codex's thumbs.py, wired by Claude).
GET /api/archive/<id>/thumb?t=<unix>   -> a small JPEG of the recording at that minute (cached on disk, at most two decoders)"""
import os, re, threading
from . import ext, thumbs

_t = {}


@ext.on_start
def start(app):
    folder = os.path.join(os.path.dirname(app.snapdir), 'thumbs')
    _t['th'] = thumbs.Thumbs(app.recorder, folder, 240)

    def clean():
        import time
        while True:
            time.sleep(3600)
            try:
                _t['th'].cleanup(300 * 1024 * 1024)
            except Exception:
                pass
    threading.Thread(target=clean, daemon=True).start()


@ext.route('GET', r'archive/([0-9a-f]{8})/thumb', role='viewer')
def thumb(h, app, m):
    cid = m.group(1)
    if not app.cfg.camera(cid) or not h.may(cid, 'archive'):
        return h.err(404, 'Камера не найдена')
    q = re.search(r'[?&]t=(\d{9,11}(?:\.\d+)?)', h.path)
    th = _t.get('th')
    if not q or not th:
        return h.err(400, 'Нужно время t')
    jpg = th.at(cid, float(q.group(1)))
    if not jpg:
        return h.err(404, 'Нет записи в эту минуту')
    return h.send(200, jpg, 'image/jpeg', headers={'Cache-Control': 'private, max-age=86400'})
