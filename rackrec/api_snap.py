"""Still pictures taken by hand: full size from the camera's main stream, kept on the server and offered for download.
POST   /api/cameras/<id>/snapshot            -> {ok, name, url, size}   (any user who may see the camera)
GET    /api/cameras/<id>/snapshots           -> {snaps: [{name, t, size, url}]}   newest first
GET    /api/snapshots/<id>/<name>[?dl=1]     -> the JPEG (dl=1: as a download)
DELETE /api/snapshots/<id>/<name>            -> admin only"""
import os, re, time
from . import ext, ff

KEEP = 300                                        # pictures per camera; the oldest go first
NAME = r'\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d(?:_\d)?\.jpg'


def _dir(app, cid, make=False):
    d = os.path.join(os.path.dirname(app.snapdir), 'snapshots', cid)
    if make:
        os.makedirs(d, exist_ok=True)
    return d


def _list(app, cid):
    d = _dir(app, cid)
    out = []
    try:
        names = os.listdir(d)
    except OSError:
        return out
    for n in names:
        if re.fullmatch(NAME, n):
            try:
                st = os.stat(os.path.join(d, n))
            except OSError:
                continue
            out.append({'name': n, 't': int(st.st_mtime), 'size': st.st_size, 'url': '/api/snapshots/%s/%s' % (cid, n)})
    out.sort(key=lambda x: x['name'], reverse=True)
    return out


@ext.route('POST', r'cameras/([0-9a-f]{8})/snapshot', role='viewer')
def snap_take(h, app, m):
    cid = m.group(1)
    cam = app.cfg.camera(cid)
    if not cam or not h.may(cid, 'manage'):
        return h.err(404, 'Камера не найдена')
    if not cam.get('enabled', True):
        return h.err(409, 'Камера выключена')
    try:
        jpg = ff.snapshot(cam, 0)                 # the main stream at its real size
    except ff.FFError as e:
        return h.err(502, str(e))
    d = _dir(app, cid, True)
    base = time.strftime('%Y-%m-%d_%H-%M-%S')
    name, i = base + '.jpg', 0
    while os.path.exists(os.path.join(d, name)):
        i += 1
        name = '%s_%d.jpg' % (base, i)
    with open(os.path.join(d, name), 'wb') as f:
        f.write(jpg)
    for old in _list(app, cid)[KEEP:]:
        try:
            os.remove(os.path.join(d, old['name']))
        except OSError:
            pass
    return h.send(200, {'ok': True, 'name': name, 'url': '/api/snapshots/%s/%s' % (cid, name), 'size': len(jpg)}, headers={'Cache-Control': 'no-store'})


@ext.route('GET', r'cameras/([0-9a-f]{8})/snapshots', role='viewer')
def snap_list(h, app, m):
    cid = m.group(1)
    if not app.cfg.camera(cid) or not h.may(cid):
        return h.err(404, 'Камера не найдена')
    return h.send(200, {'snaps': _list(app, cid)}, headers={'Cache-Control': 'no-store'})


@ext.route('GET', r'snapshots/([0-9a-f]{8})/(' + NAME + ')', role='viewer')
def snap_get(h, app, m):
    cid, name = m.group(1), m.group(2)
    full = os.path.join(_dir(app, cid), name)
    if not app.cfg.camera(cid) or not h.may(cid) or not os.path.isfile(full):
        return h.err(404, 'Снимок не найден')
    dl = 'dl=1' in (h.path.split('?', 1)[1] if '?' in getattr(h, 'path', '') else '')
    nice = 'cam-%s_%s' % (cid, name)               # ASCII only: HTTP headers cannot carry Cyrillic names
    return h.send_file(full, 'image/jpeg', nice if dl else None)


@ext.route('DELETE', r'snapshots/([0-9a-f]{8})/(' + NAME + ')')
def snap_del(h, app, m):
    try:
        os.remove(os.path.join(_dir(app, m.group(1)), m.group(2)))
    except OSError:
        return h.err(404, 'Снимок не найден')
    return h.send(200, {'ok': True})
