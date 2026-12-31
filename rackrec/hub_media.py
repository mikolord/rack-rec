"""Media operations served by an enrolled recorder. No arbitrary paths or URLs."""
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import re
import stat

from . import api_nvr as nvr, ff

MAX_BODY = 12 * 1024 * 1024
NVR_JOB = r'[0-9a-f]{24}'
NVR_OPS = {'nvr_cap', 'nvr_start', 'nvr_status', 'nvr_stop', 'nvr_video'}
BLOCK = 512 * 1024
TS = r'seg[0-9]{5,16}\.ts'
MP4 = r'(?:[01][0-9]|2[0-3])-[0-5][0-9]-[0-5][0-9]\.mp4'
DAY = r'[0-9]{4}-[0-9]{2}-[0-9]{2}'
LABELS = {'human': 'Человек', 'vehicle': 'Машина', 'animal': 'Животное',
          'motion': 'Движение', 'offline': 'Нет связи', 'online': 'На связи'}


def catalog(app):
    rec = app.recorder.status()
    rows = []
    for cam in list(app.cfg.cameras):
        cid = cam.get('id')
        if not isinstance(cid, str) or not re.fullmatch('[a-f0-9]{8}', cid) or not cam.get('enabled', True):
            continue
        name = str(cam.get('name', ''))[:96]
        if re.search(r'://|@|(?:[0-9]{1,3}\.){3}[0-9]{1,3}', name):
            name = 'Камера'
        rows.append(dict(id=cid, name=name, online=True if ff.is_demo(cam) else app.status.get(cid, {}).get('online'),
                         recording=rec.get(cid, {}).get('state') == 'recording',
                         hasSub=bool(cam.get('sub')), hasAudio=bool(cam.get('audio'))))
        if len(rows) == 256:
            break
    return rows


def valid_day(day):
    if not isinstance(day, str) or not re.fullmatch(DAY, day):
        raise ValueError
    return date.fromisoformat(day)


def playlist(body):
    """Allow only the line grammar emitted by ff.live_cmd, including after restarts."""
    if len(body) > 16384:
        raise ValueError
    lines = body.decode('ascii').splitlines()
    if not lines or lines[0] != '#EXTM3U':
        raise ValueError
    pending = False
    count = 0
    for line in lines[1:]:
        if pending:
            if not re.fullmatch(TS, line):
                raise ValueError
            count += 1
            pending = False
        elif re.fullmatch(r'#EXTINF:[0-9]{1,3}(?:\.[0-9]{1,9})?,', line):
            pending = True
        elif not re.fullmatch(r'#EXT-X-(?:(?:VERSION|TARGETDURATION|MEDIA-SEQUENCE):[0-9]{1,16}|INDEPENDENT-SEGMENTS|DISCONTINUITY|ENDLIST)', line):
            raise ValueError
    if pending or not 1 <= count <= 12:
        raise ValueError
    return ('\n'.join(lines) + '\n').encode('ascii')


def bounds(header, size):
    match = re.fullmatch(r'bytes=([0-9]{0,19})-([0-9]{0,19})', header or 'bytes=0-')
    if not match or not any(match.groups()):
        return None
    left, right = match.groups()
    start = int(left) if left else max(0, size - int(right))
    end = min(size - 1, int(right)) if left and right else size - 1
    return (start, min(end, start + BLOCK - 1)) if start <= end else None


def _read(root, parts, limit, header=None):
    # Pin each directory while opening its child, including the camera directory.
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for index, part in enumerate(parts):
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            if index < len(parts) - 1:
                flags |= os.O_DIRECTORY
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            return 404, {}, b''
        size = info.st_size
        if header is None:
            if not 0 < size <= limit:
                return 502, {}, b''
            return 200, {}, os.pread(fd, size, 0)
        span = bounds(header, size)
        if not span:
            return 416, {'total': size}, b''
        start, end = span
        status = 206 if header or end + 1 < size else 200
        return status, dict(start=start, total=size), os.pread(fd, end - start + 1, start)
    finally:
        os.close(fd)


def _events(app, cid, start=None, end=None):
    rows = []
    for ev in app.alarms.events.query(start, end, cid, limit=1000):
        objects = (ev.get('data') or {}).get('objects') or []
        kind = next((obj for obj in objects if obj in LABELS), ev['kind'])
        if kind in LABELS:
            rows.append(dict(t=ev['t'], kind=kind, label=LABELS[kind]))
    return rows


def _json(data):
    body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
    return (200, {}, body) if len(body) <= MAX_BODY else (413, {}, b'')


def execute(app, op, cid, args):
    try:
        if not isinstance(op, str) or not isinstance(cid, str) or not re.fullmatch('[a-f0-9]{8}', cid) or type(args) is not dict:
            return 400, {}, b''
        cam = app.cfg.camera(cid)
        if not cam or not cam.get('enabled', True):
            return 404, {}, b''
        return _execute(app, cam, op, dict(args))
    except (ValueError, TypeError, KeyError, OverflowError):
        return 400, {}, b''
    except OSError:
        return 404, {}, b''
    except ff.FFError:
        return 502, {}, b''


def clip_times(data):
    if set(data) != {'from', 'to'} or any(not isinstance(v, str) or len(v) > 48 for v in data.values()):
        raise ValueError
    return nvr._times(data)


def _nvr(app, cam, op, args):
    viewer = args.pop('viewer')
    if not re.fullmatch('[a-f0-9]{24}', viewer):
        raise ValueError
    # Local viewers use integer keys. Remote viewers are session- and site-bound.
    owner = ('hub', viewer)
    binding = nvr._binding(cam)
    if op == 'nvr_cap' and not args:
        return _json(nvr.capabilities(binding[0] if binding else None))
    if not binding:
        return 404, {}, b''
    if op == 'nvr_start':
        times = clip_times(args)
        ident = nvr.start_clip(app, cam, binding, owner, *times)
        return _json(dict(ok=True, job=ident)) if ident else (429, {}, b'')
    expected = {'job', 'range'} if op == 'nvr_video' else {'job'}
    if set(args) != expected or not re.fullmatch(NVR_JOB, args['job']):
        raise ValueError
    job = nvr.find_clip(cam, args['job'], owner)
    if not job:
        return 404, {}, b''
    if op == 'nvr_status':
        return _json(nvr.clip_status(job['state']))
    if op == 'nvr_stop':
        nvr.cancel_clip(args['job'], job)
        return _json(dict(ok=True))
    if job['state'] != 'ready':
        return 404, {}, b''
    if not isinstance(args['range'], str) or len(args['range']) > 45:
        raise ValueError
    return _read(job['dir'].name, ['clip.mp4'], BLOCK, args['range'])


def _execute(app, cam, op, args):
    cid = cam['id']
    if op in NVR_OPS:
        return _nvr(app, cam, op, args)
    if op in ('live', 'stop', 'playlist', 'segment'):
        viewer = args.pop('viewer', 'hub')
        if viewer != 'hub' and not re.fullmatch('[a-f0-9]{16,64}', viewer):
            raise ValueError
        viewer = 'hub:' + viewer
        if op == 'stop' and not args:
            app.live.stop_camera(cid, viewer)
            return 200, {}, b''
        quality = args.pop('quality')
        if quality not in ('main', 'sub'):
            raise ValueError
        sub = quality == 'sub' and cam.get('sub') and not ff.is_demo(cam)
        key = cid + '-s' if sub else cid
        if op == 'live' and not args:
            src = dict(cam, id=key, url=cam['sub']) if sub else cam
            codec = cam.get('sub_codec' if sub else 'codec')
            if not codec and not ff.is_demo(cam):
                codec = ff.probe(src)['codec']
            app.live.start(src, codec or 'h264', viewer)
            return 200, {'quality': 'sub' if sub else 'main'}, b''
        if op == 'playlist' and not args:
            status, meta, body = _read(app.live.root, [key, 'index.m3u8'], 16384)
            if status == 200:
                body = playlist(body)
        elif op == 'segment' and set(args) == {'name'} and re.fullmatch(TS, args['name']):
            status, meta, body = _read(app.live.root, [key, args['name']], MAX_BODY)
        else:
            raise ValueError
        app.live.touch(key, viewer)
        return status, meta, body
    if op == 'snapshot' and not args:
        jpg = app.snapshot(cam, preview=True)
        return (200, {}, jpg) if jpg and len(jpg) <= MAX_BODY else (502, {}, b'')
    if op == 'days' and not args:
        return _json({'days': app.recorder.days(cid)[-10000:][::-1]})
    if op == 'events' and not args:
        return _json({'events': _events(app, cid)})
    if op == 'archive' and set(args) == {'day'}:
        day = args['day']
        local = valid_day(day)
        start = datetime.combine(local, datetime.min.time()).timestamp()
        end = datetime.combine(local + timedelta(days=1), datetime.min.time()).timestamp()
        segments = [dict(start=s['start'], end=s['end'], name=Path(s['file']).name)
                    for s in app.recorder.segments(cid, day) if s['end'] > s['start']]
        return _json(dict(day=day, start=start, end=end, segments=segments, events=_events(app, cid, start, end)))
    if op == 'recording' and set(args) == {'day', 'name', 'range'}:
        valid_day(args['day'])
        if not re.fullmatch(MP4, args['name']) or not isinstance(args['range'], str) or len(args['range']) > 45:
            raise ValueError
        return _read(app.recorder.root, [cid, args['day'], args['name']], BLOCK, args['range'])
    raise ValueError
