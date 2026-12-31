"""Bounded, permission-checked retrieval of a recorder's own archive.

Dahua HTTP API v3.37 section 4.1.2 and Hikvision ISAPI Streaming tracks
specify RTSP playback; model/firmware and recorder timezone must be verified.
"""
from datetime import datetime, timezone
import ipaddress
import os
import re
import secrets
import subprocess
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from . import ext, ff

MAX_SECONDS = 60
CLIP_ERROR = 'Не удалось получить запись. Проверь время и совместимость регистратора.'
MAX_BYTES = 32 * 1024 * 1024
MAX_JOBS = 3
TIMEOUT = 90
TTL = 300
_LOCK = threading.Lock()
_JOBS = {}
_STOP = threading.Event()


def _binding(cam):
    info = cam.get('nvr') or {}
    if not isinstance(info, dict):
        return None
    family, number = info.get('family'), info.get('channel')
    if family not in ('dahua', 'hikvision') or isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= 256:
        return None
    try:
        host = str(ipaddress.ip_address(info.get('host')))
        url = urlsplit(cam.get('url') or '')
        port = url.port
        if url.scheme not in ('rtsp', 'rtsps') or url.hostname != host or url.username or url.password or url.fragment:
            return None
        if family == 'dahua':
            query = parse_qs(url.query, keep_blank_values=True, strict_parsing=True)
            if url.path != '/cam/realmonitor' or query != {'channel': [str(number)], 'subtype': ['0']}:
                return None
        elif url.path != f'/Streaming/Channels/{number}01' or url.query:
            return None
        return family, number, host, port, url.scheme, cam['url']
    except (ValueError, TypeError):
        return None


def _times(data):
    try:
        start = datetime.fromisoformat(data['from'])
        end = datetime.fromisoformat(data['to'])
        if start.utcoffset() is None or end.utcoffset() is None:
            raise ValueError()
        duration = (end - start).total_seconds()
        if not 1 <= duration <= MAX_SECONDS or start.year < 2000 or end.year > 2100:
            raise ValueError()
        return start, end, duration
    except (ValueError, TypeError, KeyError, OverflowError):
        raise ValueError('Укажи корректный отрезок от 1 до 60 секунд') from None


def _playback(cam, binding, start, end):
    family, channel, host, port, scheme, _ = binding
    host = '[' + host + ']' if ':' in host else host
    netloc = host + (':' + str(port) if port else '')
    if family == 'dahua':
        path = '/cam/playback'
        fmt = '%Y_%m_%d_%H_%M_%S'
        query = {'channel': channel, 'subtype': 0, 'starttime': start.strftime(fmt), 'endtime': end.strftime(fmt)}
    else:
        path = f'/ISAPI/Streaming/tracks/{channel * 100 + 1}'
        fmt = '%Y%m%dT%H%M%SZ'
        query = {'starttime': start.astimezone(timezone.utc).strftime(fmt), 'endtime': end.astimezone(timezone.utc).strftime(fmt)}
    return {**cam, 'url': urlunsplit((scheme, netloc, path, urlencode(query), ''))}


def _remove(job):
    # The directory belongs to this job and is never derived from an HTTP parameter.
    job['dir'].cleanup()


def _reap():
    while not _STOP.wait(5):
        expired = []
        with _LOCK:
            for key, job in list(_JOBS.items()):
                if job['state'] != 'working' and time.monotonic() - job['finished'] > TTL:
                    expired.append(_JOBS.pop(key))
        for job in expired:
            _remove(job)


@ext.on_start
def start(app):
    _STOP.clear()
    threading.Thread(target=_reap, daemon=True).start()


@ext.on_stop
def stop():
    _STOP.set()
    with _LOCK:
        jobs = list(_JOBS.values())
        _JOBS.clear()
        for job in jobs:
            job['cancelled'] = True
            if job.get('proc') and job['proc'].poll() is None:
                job['proc'].kill()
    for job in jobs:
        if job.get('proc'):
            try:
                job['proc'].wait(timeout=3)
            except subprocess.TimeoutExpired:
                pass
        _remove(job)


def _work(app, job, cam, start, end, duration):
    try:
        source = _playback(cam, job['binding'], start, end)
        args = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-threads', '1',
                '-protocol_whitelist', 'rtsp,rtsps,rtp,srtp,tcp,udp,tls,crypto', '-rtsp_transport', cam.get('transport', 'tcp'),
                '-timeout', '10000000', '-i', ff.full_url(source), '-t', str(duration), '-map', '0:v:0', '-an',
                '-threads', '1', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p',
                '-maxrate', '3000k', '-bufsize', '2M',
                '-vf', 'scale=w=min(1280\\,iw):h=-2', '-fs', str(MAX_BYTES), '-movflags', '+faststart', '-y', job['path']]
        with app.cfg.lock:
            if _binding(app.cfg.camera(job['cid']) or {}) != job['binding']:
                raise ValueError('changed')
            with _LOCK:
                if job['cancelled']:
                    raise ValueError('cancelled')
                proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                job['proc'] = proc
        deadline = time.monotonic() + TIMEOUT
        while proc.poll() is None:
            try:
                size = os.path.getsize(job['path'])
            except OSError:
                size = 0
            if job['cancelled'] or _binding(app.cfg.camera(job['cid']) or {}) != job['binding'] or time.monotonic() >= deadline or size > MAX_BYTES:
                proc.kill()
                break
            time.sleep(.2)
        code = proc.wait(timeout=5)
        size = os.path.getsize(job['path']) if os.path.isfile(job['path']) else 0
        ok = not job['cancelled'] and code == 0 and 1024 < size < MAX_BYTES - 1024 * 1024
        if ok:
            # FFmpeg may exit cleanly when a recorder disconnects early.
            probe = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                                    '-show_entries', 'stream=duration', '-of', 'csv=p=0', job['path']],
                                   stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=5)
            actual = float(probe.stdout.strip())
            ok = duration - min(.5, duration / 4) <= actual <= duration + 1
    except (OSError, ValueError, subprocess.SubprocessError):
        ok = False
    with _LOCK:
        job['state'] = 'ready' if ok else 'error'
        job['finished'] = time.monotonic()
        job['proc'] = None
    if not ok:
        try:
            os.unlink(job['path'])
        except OSError:
            pass
    if job['cancelled'] or _binding(app.cfg.camera(job['cid']) or {}) != job['binding']:
        with _LOCK:
            for key, candidate in list(_JOBS.items()):
                if candidate is job:
                    _JOBS.pop(key)
                    break
        _remove(job)


def _camera(h, app, cid):
    cam = app.cfg.camera(cid)
    return cam if cam and h.may(cid, 'archive') else None


@ext.route('GET', r'archive/([0-9a-f]{8})/nvr', role='viewer')
def capability(h, app, m):
    cam = _camera(h, app, m.group(1))
    if not cam:
        return h.err(404, 'Камера не найдена')
    binding = _binding(cam)
    return h.send(200, capabilities(binding[0] if binding else None))


def capabilities(family):
    return {'supported': family is not None, 'family': family, 'maxSeconds': MAX_SECONDS}


@ext.route('POST', r'archive/([0-9a-f]{8})/nvr', role='viewer')
def create(h, app, m):
    cid = m.group(1)
    cam = _camera(h, app, cid)
    binding = _binding(cam) if cam else None
    if not binding:
        return h.err(404, 'Архив регистратора недоступен для этой камеры')
    try:
        begin, end, duration = _times(h.body())
    except ValueError as e:
        return h.err(400, str(e))
    ident = start_clip(app, cam, binding, h.viewer_key(), begin, end, duration)
    if not ident:
        return h.err(429, 'Регистратор занят. Попробуй позже')
    return h.send(200, {'ok': True, 'job': ident})


def start_clip(app, cam, binding, owner, begin, end, duration):
    cid = cam['id']
    with _LOCK:
        if len(_JOBS) >= MAX_JOBS or any(j['state'] == 'working' for j in _JOBS.values()):
            return None
        ident = secrets.token_hex(12)
        folder = tempfile.TemporaryDirectory(prefix='viora-nvr-')
        job = {'owner': owner, 'cid': cid, 'binding': binding, 'state': 'working', 'cancelled': False,
               'dir': folder, 'path': os.path.join(folder.name, 'clip.mp4'), 'proc': None}
        _JOBS[ident] = job
        thread = threading.Thread(target=_work, args=(app, job, dict(cam), begin, end, duration), daemon=True)
        try:
            thread.start()
        except RuntimeError:
            del _JOBS[ident]
            _remove(job)
            raise
    return ident


def _job(h, app, cid, ident):
    cam = _camera(h, app, cid)
    if not cam:
        return None
    return find_clip(cam, ident, h.viewer_key())


def find_clip(cam, ident, owner):
    binding = _binding(cam)
    with _LOCK:
        job = _JOBS.get(ident)
        if not job or job['owner'] != owner or job['cid'] != cam['id'] or binding != job['binding']:
            return None
        return job


@ext.route('GET', r'archive/([0-9a-f]{8})/nvr/([0-9a-f]{24})', role='viewer')
def status(h, app, m):
    job = _job(h, app, m.group(1), m.group(2))
    if not job:
        return h.err(404, 'Отрезок не найден')
    return h.send(200, clip_status(job['state']))


def clip_status(state):
    return {'state': state, 'error': CLIP_ERROR if state == 'error' else None}


@ext.route('GET', r'archive/([0-9a-f]{8})/nvr/([0-9a-f]{24})/video', role='viewer')
def video(h, app, m):
    job = _job(h, app, m.group(1), m.group(2))
    if not job or job['state'] != 'ready':
        return h.err(404, 'Отрезок не найден')
    try:
        fd = os.open(job['path'], os.O_RDONLY)
    except OSError:
        return h.err(404, 'Отрезок устарел')
    try:
        return h.send_file(job['path'], 'video/mp4', 'nvr-clip.mp4' if 'download=1' in h.path else None, memory_fd=fd)
    finally:
        os.close(fd)


@ext.route('DELETE', r'archive/([0-9a-f]{8})/nvr/([0-9a-f]{24})', role='viewer')
def delete(h, app, m):
    job = _job(h, app, m.group(1), m.group(2))
    if not job:
        return h.err(404, 'Отрезок не найден')
    cancel_clip(m.group(2), job)
    return h.send(200, {'ok': True})


def cancel_clip(ident, job):
    with _LOCK:
        if _JOBS.get(ident) is not job:
            return
        if job['state'] == 'working':
            job['cancelled'] = True
            if job.get('proc') and job['proc'].poll() is None:
                job['proc'].kill()
            return
        del _JOBS[ident]
    _remove(job)
