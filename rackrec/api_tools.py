"""Surveillance-Station-like tools built from tested modules: timelapse, smart search, archive check, bookmarks,
settings backup, camera clock, daily report.
POST   /api/cameras/<id>/timelapse {day, every, fps}  -> {job}        GET /api/timelapse/<job> -> state; GET /api/timelapse/file/<name>.mp4
POST   /api/cameras/<id>/search {from, to, region, sens} -> {job}     GET/DELETE /api/search/<job>
POST   /api/archive/check {cam, day, deep} -> {checked, bad, empty}   POST /api/archive/repair {file}
GET/POST /api/bookmarks, DELETE /api/bookmarks/<id>                  (viewer: own cameras)
GET    /api/backup[?pw=1] -> file   POST /api/backup/preview, /api/backup/restore[?replace=1]  (raw JSON body)
GET    /api/cameras/<id>/time   POST /api/cameras/<id>/time {op: ntp|now, server}
GET    /api/report?day=YYYY-MM-DD"""
import os, re, secrets, time, urllib.parse
from . import backup, camtime, ext, fsck, onvif, report, smartsearch, timelapse

_TL, _SS = {}, {}


def _q(h):
    return urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query)


def _tl(app):
    if 'x' not in _TL:
        _TL['x'] = timelapse.Timelapse(app.recorder, os.path.join(os.path.dirname(app.snapdir), 'timelapse'))
    return _TL['x']


def _ss(app):
    if 'x' not in _SS:
        _SS['x'] = smartsearch.SmartSearch(app.recorder)
    return _SS['x']


def _cam(h, app, cid, action='view'):
    cam = app.cfg.camera(cid)
    return cam if cam and h.may(cid, action) else None


# ---- timelapse
@ext.route('POST', r'cameras/([0-9a-f]{8})/timelapse', role='viewer')
def tl_start(h, app, m):
    if not _cam(h, app, m.group(1), 'archive'):
        return h.err(404, 'Камера не найдена')
    b = h.body()
    try:
        job = _tl(app).start(m.group(1), b.get('day'), b.get('every', 60), b.get('fps', 25))
    except ValueError as e:
        return h.send(200, {'ok': False, 'error': str(e)})
    return h.send(200, {'ok': True, 'job': job})


@ext.route('GET', r'timelapse/([0-9a-f]{12})', role='viewer')
def tl_status(h, app, m):
    try:
        st = _tl(app).status(m.group(1))
    except ValueError as e:
        return h.err(404, str(e))
    if st.get('file'):
        st['url'] = '/api/timelapse/file/' + os.path.basename(st['file'])
    return h.send(200, st, headers={'Cache-Control': 'no-store'})


@ext.route('GET', r'timelapse/file/([0-9a-f]{12}\.mp4)', role='viewer')
def tl_file(h, app, m):
    p = _tl(app).path(m.group(1))
    if not p or not os.path.isfile(p):
        return h.err(404, 'Файл не найден')
    return h.send_file(p, 'video/mp4', 'timelapse-' + m.group(1))


# ---- smart search
@ext.route('POST', r'cameras/([0-9a-f]{8})/search', role='viewer')
def ss_start(h, app, m):
    if not _cam(h, app, m.group(1), 'archive'):
        return h.err(404, 'Камера не найдена')
    b = h.body()
    try:
        job = _ss(app).start(m.group(1), b.get('from'), b.get('to'), b.get('region'), int(b.get('sens', 5)))
    except (ValueError, TypeError) as e:
        return h.send(200, {'ok': False, 'error': str(e)})
    return h.send(200, {'ok': True, 'job': job})


@ext.route('GET', r'search/([0-9a-f]{12})', role='viewer')
def ss_status(h, app, m):
    try:
        return h.send(200, _ss(app).status(m.group(1)), headers={'Cache-Control': 'no-store'})
    except ValueError as e:
        return h.err(404, str(e))


@ext.route('DELETE', r'search/([0-9a-f]{12})', role='viewer')
def ss_cancel(h, app, m):
    try:
        _ss(app).cancel(m.group(1))
    except ValueError as e:
        return h.err(404, str(e))
    return h.send(200, {'ok': True})


# ---- archive integrity
@ext.route('POST', r'archive/check')
def arch_check(h, app, m):
    b = h.body()
    try:
        r = fsck.check(app.recorder, b.get('cam') or None, b.get('day') or None, bool(b.get('deep')))
    except ValueError as e:
        return h.send(200, {'ok': False, 'error': str(e)})
    return h.send(200, dict(r, ok=True))


@ext.route('POST', r'archive/repair')
def arch_repair(h, app, m):
    ok = fsck.repair(app.recorder, h.body().get('file'))
    return h.send(200, {'ok': ok, 'text': 'Файл восстановлен' if ok else 'Не удалось восстановить файл'})


# ---- bookmarks (Surveillance Station «закладки»)
def _bm(app):
    return app.cfg.data.setdefault('bookmarks', [])


@ext.route('GET', r'bookmarks', role='viewer')
def bm_list(h, app, m):
    cam = (_q(h).get('cam') or [None])[0]
    rows = [b for b in _bm(app) if h.may(b['cam'], 'archive') and (not cam or b['cam'] == cam)]
    return h.send(200, {'bookmarks': sorted(rows, key=lambda b: -b['t'])}, headers={'Cache-Control': 'no-store'})


@ext.route('POST', r'bookmarks', role='viewer')
def bm_add(h, app, m):
    b = h.body()
    cid, t, text = str(b.get('cam') or ''), b.get('t'), str(b.get('text') or '').strip()[:120]
    if not _cam(h, app, cid, 'manage'):
        return h.err(404, 'Камера не найдена')
    if not isinstance(t, (int, float)) or not 0 < t < 4e9:
        return h.err(400, 'Неверное время')
    with app.cfg.lock:
        rows = _bm(app)
        if len(rows) >= 2000:
            return h.err(400, 'Слишком много закладок')
        u = h.current_user() or {}
        row = {'id': secrets.token_hex(6), 'cam': cid, 't': int(t), 'text': text or 'Закладка', 'by': u.get('name', ''), 'made': int(time.time())}
        rows.append(row)
        app.cfg.save()
    return h.send(200, {'ok': True, 'bookmark': row})


@ext.route('DELETE', r'bookmarks/([0-9a-f]{12})', role='viewer')
def bm_del(h, app, m):
    with app.cfg.lock:
        rows = _bm(app)
        row = next((b for b in rows if b['id'] == m.group(1)), None)
        if not row or not h.may(row['cam'], 'manage'):
            return h.err(404, 'Закладка не найдена')
        rows.remove(row)
        app.cfg.save()
    return h.send(200, {'ok': True})


# ---- settings backup
def _raw(h, limit=10 * 1024 * 1024):
    n = int(h.headers.get('Content-Length') or 0)
    if n <= 0 or n > limit:
        raise ValueError('Файл пустой или слишком большой')
    return h.rfile.read(n)


@ext.route('GET', r'backup')
def bk_get(h, app, m):
    pw = (_q(h).get('pw') or ['0'])[0] == '1'
    data = backup.export(app.cfg, with_passwords=pw)
    name = 'rackrec-backup-%s.json' % time.strftime('%Y-%m-%d')
    return h.send(200, data, 'application/json; charset=utf-8',
                  {'Content-Disposition': 'attachment; filename="%s"' % name, 'Cache-Control': 'no-store'})


@ext.route('POST', r'backup/preview')
def bk_preview(h, app, m):
    try:
        return h.send(200, dict(backup.preview(_raw(h)), ok=True))
    except ValueError:
        return h.send(200, {'ok': False, 'error': 'Это не файл настроек Rack Rec'})


@ext.route('POST', r'backup/restore')
def bk_restore(h, app, m):
    replace = (_q(h).get('replace') or ['0'])[0] == '1'
    raw = _raw(h)
    # a dangerous action: the owner may ask for the password once more
    need = h.confirm({}, 'восстановление настроек')
    if need:
        return
    try:
        r = backup.restore(app.cfg, raw, replace=replace)
    except ValueError:
        return h.send(200, {'ok': False, 'error': 'Это не файл настроек Rack Rec'})
    app.changed()
    return h.send(200, dict(r, ok=True))


# ---- camera clock
def _host(app, cam):
    host = app.host(cam)
    if not host:
        raise ValueError('У камеры нет адреса')
    return host, cam.get('user') or '', cam.get('password') or ''


@ext.route('GET', r'cameras/([0-9a-f]{8})/time')
def ct_get(h, app, m):
    cam = app.cfg.camera(m.group(1))
    if not cam:
        return h.err(404, 'Камера не найдена')
    if cam['url'].startswith('demo://'):
        return h.send(200, {'ok': True, 'demo': True, 'drift': 0, 'ntp': True, 'tz': 'MSK-3', 'camera': int(time.time())})
    try:
        return h.send(200, dict(camtime.check(*_host(app, cam)), ok=True), headers={'Cache-Control': 'no-store'})
    except (onvif.OnvifError, ValueError, OSError) as e:
        return h.send(200, {'ok': False, 'error': str(e)})


@ext.route('POST', r'cameras/([0-9a-f]{8})/time')
def ct_set(h, app, m):
    cam = app.cfg.camera(m.group(1))
    if not cam:
        return h.err(404, 'Камера не найдена')
    b = h.body()
    try:
        host = _host(app, cam)
        if b.get('op') == 'ntp':
            camtime.set_ntp(*host, server=str(b.get('server') or 'pool.ntp.org'))
        else:
            camtime.set_now(*host, tz=str(b.get('tz') or 'MSK-3'))
    except (onvif.OnvifError, ValueError, OSError) as e:
        return h.send(200, {'ok': False, 'error': str(e)})
    return h.send(200, {'ok': True, 'text': 'Время камеры настроено'})


# ---- daily report
@ext.route('GET', r'report')
def rp_get(h, app, m):
    day = (_q(h).get('day') or [time.strftime('%Y-%m-%d')])[0]
    if not re.fullmatch(r'\d{4}-\d\d-\d\d', day):
        return h.err(400, 'Неверный день')
    fc = (getattr(app, 'sys', None) or {}).get('forecast')
    try:
        r = report.daily(day, app.cfg.cameras, app.alarms.events, app.recorder, fc)
    except ValueError as e:
        return h.send(200, {'ok': False, 'error': str(e)})
    return h.send(200, dict(r, ok=True), headers={'Cache-Control': 'no-store'})
