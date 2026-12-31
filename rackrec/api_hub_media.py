"""Authenticated media proxy. Rebuild routes, JSON and response headers on the Hub."""
import json
import re
from urllib.parse import urlsplit

from . import api_nvr as nvr, ext, hub_media as media
from .identity import Rejection

BASE = r'hub/sites/([a-f0-9]{16})/'
CID = r'([a-f0-9]{8})'
CAM = BASE + 'cameras/' + CID
ARCHIVE = BASE + 'archive/' + CID
NVR = ARCHIVE + '/nvr'
CLIP = NVR + '/(' + media.NVR_JOB + ')'
NO_STORE = {'Cache-Control': 'no-store'}


def _time(value):
    if type(value) not in (int, float) or not 0 <= value < 253402300800:
        raise ValueError
    return value


def _events(rows):
    if type(rows) is not list or len(rows) > 1000:
        raise ValueError
    return [dict(t=_time(row['t']), kind=row['kind'], label=media.LABELS[row['kind']]) for row in rows]


def _archive(data, day, base):
    start, end = _time(data['start']), _time(data['end'])
    if data['day'] != day or not 20 * 3600 <= end - start <= 28 * 3600:
        raise ValueError
    rows = data['segments']
    if type(rows) is not list or len(rows) > 86400:
        raise ValueError
    segments = []
    for row in rows:
        name = row['name']
        a, b = _time(row['start']), _time(row['end'])
        if not re.fullmatch(media.MP4, name) or not start <= a < end or b <= a:
            raise ValueError
        segments.append(dict(start=a, end=b, url=f'{base}/{day}/{name}'))
    return dict(day=day, start=start, end=end, segments=segments, events=_events(data['events']))


def _video(h, request, args, op='recording'):
    header = h.headers.get('Range', '').strip()
    if header and not re.fullmatch(r'bytes=(?:[0-9]{1,19}-[0-9]{0,19}|-[0-9]{1,19})', header):
        return h.err(416, 'Неверный диапазон')
    status, meta, body = request(op, dict(args, range=header))
    if status not in (200, 206, 416):
        return h.err(status, 'Запись недоступна')
    size = meta['total']
    if type(size) is not int or not 0 <= size < 2**63:
        raise ValueError
    span = media.bounds(header, size)
    headers = {**NO_STORE, 'Accept-Ranges': 'bytes'}
    if op == 'nvr_video':
        if not 0 < size <= nvr.MAX_BYTES:
            raise ValueError
        if urlsplit(h.path).query == 'download=1':
            headers['Content-Disposition'] = 'attachment; filename="nvr-clip.mp4"'
    if span is None:
        headers['Content-Range'] = f'bytes */{size}'
        return h.send(416, b'', 'video/mp4', headers)
    start, end = span
    if status != (206 if header or end + 1 < size else 200):
        raise ValueError
    if type(meta['start']) is not int or meta['start'] != start or len(body) != end - start + 1:
        raise ValueError
    if header:
        headers['Content-Range'] = f'bytes {start}-{end}/{size}'
        return h.send(206, body, 'video/mp4', headers)
    if end + 1 == size:
        return h.send(200, body, 'video/mp4', headers)
    # A browser without Range still gets a single response. Every subsequent
    # block requires another authenticated request and the same file length.
    h.send_response(200)
    h.send_header('Content-Type', 'video/mp4')
    h.send_header('Content-Length', str(size))
    h.send_header('X-Content-Type-Options', 'nosniff')
    for key, value in headers.items():
        h.send_header(key, value)
    h.end_headers()
    try:
        h.wfile.write(body)
        while end + 1 < size:
            start = end + 1
            status, meta, body = request(op, dict(args, range=f'bytes={start}-'))
            end = min(start + media.BLOCK, size) - 1
            if status != 206 or meta != dict(start=start, total=size) or len(body) != end - start + 1:
                h.close_connection = True
                break
            h.wfile.write(body)
    except Exception:
        # Headers have already been sent. A truncated response must close.
        h.close_connection = True


@ext.route('GET', NVR, role='viewer')
@ext.route('POST', NVR, role='viewer')
@ext.route('GET', CLIP, role='viewer')
@ext.route('DELETE', CLIP, role='viewer')
@ext.route('GET', CLIP + '/video', role='viewer')
@ext.route('GET', CAM + r'/snapshot\.jpg', role='viewer')
@ext.route('POST', CAM + r'/live(?:/stop)?', role='viewer')
@ext.route('GET', CAM + r'/live/(main|sub)/(index\.m3u8|' + media.TS + ')', role='viewer')
@ext.route('GET', ARCHIVE + r'(?:/days|/(' + media.DAY + ')/(' + media.MP4 + '))?', role='viewer')
@ext.route('GET', BASE + 'events/' + CID, role='viewer')
def media_route(h, app, m):
    site, cid = m.group(1, 2)
    root = f'/api/hub/sites/{site}'
    cam = f'{root}/cameras/{cid}'
    path = '/api/' + m.group(0)

    def request(op, args):
        status, meta, body = app.hub.request(h, site, op, cid, args)
        if type(status) is not int or type(meta) is not dict or type(body) is not bytes or len(body) > media.MAX_BODY:
            raise ValueError
        if status not in (200, 206, 400, 403, 404, 409, 413, 416, 429, 502, 503, 504):
            raise ValueError
        return status, meta, body

    try:
        if '/nvr' in path:
            return _nvr(h, request, m)
        if path.endswith('/live'):
            args = h.body()
            if set(args) != {'quality'} or args['quality'] not in ('main', 'sub'):
                return h.err(400, 'Неверное качество')
            op = 'live'
        elif path.endswith('/stop'):
            op, args = 'stop', {}
        elif path.endswith('/snapshot.jpg'):
            op, args = 'snapshot', {}
        elif '/live/' in path:
            quality, name = m.group(3, 4)
            op, args = 'playlist', {'quality': quality}
            if name != 'index.m3u8':
                op, args = 'segment', dict(args, name=name)
        elif '/events/' in path:
            op, args = 'events', {}
        elif path.endswith('/days'):
            op, args = 'days', {}
        elif m.group(3):
            media.valid_day(m.group(3))
            return _video(h, request, dict(day=m.group(3), name=m.group(4)))
        else:
            query = urlsplit(h.path).query
            if not re.fullmatch('day=' + media.DAY, query):
                return h.err(400, 'Укажите дату')
            op, args = 'archive', {'day': query[4:]}
            try:
                media.valid_day(args['day'])
            except ValueError:
                return h.err(400, 'Неверная дата')
        status, meta, body = request(op, args)
        if status != 200:
            return h.err(status if status >= 400 else 502, 'Медиа недоступны')
        if op == 'snapshot':
            if not body.startswith(b'\xff\xd8') or not body.endswith(b'\xff\xd9'):
                raise ValueError
            return h.send(200, body, 'image/jpeg', NO_STORE)
        if op == 'playlist':
            return h.send(200, media.playlist(body), 'application/vnd.apple.mpegurl', NO_STORE)
        if op == 'segment':
            if not body or len(body) % 188 or any(body[i] != 0x47 for i in range(0, len(body), 188)):
                raise ValueError
            return h.send(200, body, 'video/mp2t', NO_STORE)
        if op == 'live':
            quality = meta['quality']
            if quality not in ('main', 'sub'):
                raise ValueError
            result = dict(ok=True, quality=quality, url=f'{cam}/live/{quality}/index.m3u8')
        elif op == 'stop':
            result = {'ok': True}
        else:
            data = json.loads(body)
            if op == 'days':
                if type(data['days']) is not list or len(data['days']) > 10000:
                    raise ValueError
                result = {'days': [media.valid_day(day).isoformat() for day in data['days']]}
            elif op == 'events':
                result = {'events': _events(data['events'])}
            else:
                result = _archive(data, args['day'], path)
        return h.send(200, result, headers=NO_STORE)
    except Rejection as exc:
        return h.err(exc.status, str(exc))
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return h.err(502, 'Некорректный ответ объекта')


def _nvr(h, request, match):
    query = urlsplit(h.path).query
    if match[0].endswith('/video'):
        if query not in ('', 'download=1'):
            return h.err(400, 'Неверный запрос записи')
        return _video(h, request, {'job': match[3]}, 'nvr_video')
    if query:
        return h.err(400, 'Неверный запрос записи')
    if h.command == 'POST':
        op, args = 'nvr_start', h.body()
        try:
            media.clip_times(args)
        except (ValueError, TypeError):
            return h.err(400, 'Укажи корректный отрезок от 1 до 60 секунд')
    elif match.lastindex == 3:
        op = 'nvr_stop' if h.command == 'DELETE' else 'nvr_status'
        args = {'job': match[3]}
    else:
        op, args = 'nvr_cap', {}
    status, _, body = request(op, args)
    if status != 200:
        message = 'Регистратор занят. Попробуй позже' if status == 429 else 'Архив регистратора недоступен'
        return h.err(status if status >= 400 else 502, message)
    if len(body) > 2048:
        raise ValueError
    data = json.loads(body)
    if not isinstance(data, dict):
        raise ValueError
    if op == 'nvr_cap':
        family = data['family']
        if (family not in (None, 'dahua', 'hikvision') or data['supported'] is not (family is not None)
                or type(data['maxSeconds']) is not int or data['maxSeconds'] != nvr.MAX_SECONDS):
            raise ValueError
        result = nvr.capabilities(family)
    elif op == 'nvr_status':
        if data['state'] not in ('working', 'ready', 'error'):
            raise ValueError
        result = nvr.clip_status(data['state'])
    else:
        if data['ok'] is not True:
            raise ValueError
        result = {'ok': True}
        if op == 'nvr_start':
            if not re.fullmatch(media.NVR_JOB, data['job']):
                raise ValueError
            result['job'] = data['job']
    return h.send(200, result, headers=NO_STORE)
