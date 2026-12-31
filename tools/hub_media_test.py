"""Loopback-free Hub media checks on isolated local demo data."""
from datetime import datetime
from http.server import ThreadingHTTPServer
from io import BytesIO
import threading
import urllib.request
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import api_hub_media, ext, ff, hub_media, live, recorder
from rackrec.identity import Rejection
from rackrec.server import Handler as HTTPHandler

CID = '11aabb22'
SITE = '1234567890abcdef'
ROOT = '/api/hub/sites/' + SITE
CAM = ROOT + '/cameras/' + CID
DAY = '2026-01-03'
ARCHIVE = ROOT + '/archive/' + CID
VIEWER = 'a' * 24


class Handler:
    def __init__(self, path, payload, header):
        self.path = path
        self.payload = payload
        self.headers = {'Range': header}
        self.wfile = BytesIO()
        self.out = {}
        self.close_connection = False

    def body(self):
        return self.payload

    def err(self, status, message):
        return self.send(status, {'error': message})

    def send(self, status, body, ctype=None, headers=None):
        return status, body, headers or {}

    def send_response(self, status):
        self.status = status

    def send_header(self, key, value):
        self.out[key] = value

    def end_headers(self):
        pass


def call(path, payload=None, header=''):
    method = 'POST' if payload is not None else 'GET'
    fn, m, role = ext.find(method, urlsplit(path).path[5:], False)
    assert fn and role == 'viewer', path
    h = Handler(path, payload, header)
    result = fn(h, app, m)
    if result is None:
        assert not h.close_connection
        return h.status, h.wfile.getvalue(), h.out
    return result


def request(h, site, op, cid, args):
    assert site == SITE and cid == CID
    if op in ('live', 'stop', 'playlist', 'segment'):
        args = dict(args, viewer=VIEWER)
    return hub_media.execute(app, op, cid, args)


def http_playback(url, raw=None):
    class Local(HTTPHandler):
        def do_GET(self):
            fn, match, _ = ext.find('GET', urlsplit(self.path).path[5:], False)
            if not fn:
                return self.err(404, 'Нет записи')
            fn(self, app, match)

    with ThreadingHTTPServer(('127.0.0.1', 0), Local) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            src = f'http://127.0.0.1:{server.server_port}' + url
            if raw is not None:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(urllib.request.Request(src, headers={'Range': 'bytes=0-31'}), timeout=5) as response:
                    assert response.status == 206 and response.read() == raw[:32]
                    assert response.headers['Content-Type'] == 'video/mp4'
            subprocess.run([ff.FFMPEG, '-loglevel', 'error', '-nostdin', '-i', src, '-frames:v', '1',
                            '-f', 'null', '-'], check=True, timeout=15)
        finally:
            server.shutdown()
            thread.join()


def check(root):
    global app
    cam = dict(id=CID, name='Вход', url='demo://test', user='secret', password='hidden')
    cfg = SimpleNamespace(cameras=[cam], camera=lambda key: cam if key == CID else None)
    ev = dict(t=1767400000, kind='motion', text='rtsp://secret', data={'objects': ['human'], 'source': 'secret'})
    app = SimpleNamespace(cfg=cfg, recorder=recorder.Recorder(root / 'rec', lambda: []),
                          alarms=SimpleNamespace(events=SimpleNamespace(query=lambda *a, **k: [ev])),
                          status={}, hub=SimpleNamespace(request=request), live=live.Live(root / 'live'),
                          snapshot=lambda cam, preview: ff.snapshot(cam))
    assert set(hub_media.catalog(app)[0]) == {'id', 'name', 'online', 'recording', 'hasSub', 'hasAudio'}
    assert 'secret' not in str(hub_media.catalog(app))
    assert call(ROOT + '/events/' + CID)[1]['events'] == [dict(t=ev['t'], kind='human', label='Человек')]
    for op, args in [('unknown', {}), ('snapshot', {'url': 'file:///etc/hosts'}),
                     ('segment', dict(quality='main', name='../secret.ts')),
                     ('recording', dict(day=DAY, name='../secret.mp4', range='')),
                     ('archive', {'day': '2026-02-29'}), ('live', {'quality': []})]:
        assert hub_media.execute(app, op, CID, args)[0] == 400
    assert hub_media.execute(app, 'snapshot', '../bad', {})[0] == 400
    assert call(ARCHIVE + '?day=2026-02-29')[0] == 400
    folder = app.recorder.root / CID / DAY
    folder.mkdir(parents=True)
    file = folder / '12-00-00.mp4'
    if ff.available():
        subprocess.run([ff.FFMPEG, '-loglevel', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=160x90:rate=10',
                        '-t', '1', '-c:v', 'libx264', '-movflags', '+faststart', str(file)], check=True)
    else:
        file.write_bytes(b'0' * 4096)
    os.utime(file, (file.stat().st_atime, datetime.fromisoformat(DAY + 'T12:00:01').timestamp()))
    assert call(ARCHIVE + '/days')[1] == {'days': [DAY]}
    segment = call(ARCHIVE + '?day=' + DAY)[1]['segments'][0]
    assert set(segment) == {'start', 'end', 'url'}
    url = segment['url']
    assert url == ARCHIVE + '/' + DAY + '/' + file.name
    assert call(url)[1] == file.read_bytes()
    if ff.available():
        http_playback(url, file.read_bytes())
    with file.open('ab') as stream:
        stream.write(os.urandom(hub_media.BLOCK * 2))
    raw = file.read_bytes()
    assert call(url)[1] == raw
    for header, expected in [('bytes=0-', raw[:hub_media.BLOCK]), ('bytes=-7', raw[-7:]),
                             ('bytes=2-8', raw[2:9]), ('bytes=7-99999999', raw[7:7 + hub_media.BLOCK])]:
        status, body, headers = call(url, header=header)
        assert status == 206 and body == expected and headers['Content-Range'].endswith('/' + str(len(raw)))
    for header in ['bytes=9-1', 'bytes=-0', 'bytes=99999999-', 'bytes=1-2,3-4']:
        assert call(url, header=header)[0] == 416
    link = folder / '12-00-01.mp4'
    link.symlink_to(file)
    assert call(url.replace(file.name, link.name))[0] == 404
    def remove_after_first_block(*args):
        reply = request(*args)
        file.unlink()
        app.hub.request = request
        return reply
    app.hub.request = remove_after_first_block
    h = Handler(url, None, '')
    fn, m, _ = ext.find('GET', url[5:], False)
    fn(h, app, m)
    assert h.close_connection and len(h.wfile.getvalue()) == hub_media.BLOCK
    assert call(url)[0] == 404
    for bad in [b'#EXTM3U\n#EXTINF:2,\nhttps://evil/', b'#EXTM3U\n#EXT-X-KEY:URI="secret"',
                b'#EXTM3U\n#EXTINF:2,\n../seg12345.ts', b'#EXTM3U\n#EXTINF:2,\nseg12345.ts?x']:
        app.hub.request = lambda *a: (200, {}, bad)
        assert call(CAM + '/live/main/index.m3u8')[0] == 502
    app.hub.request = lambda *a: (200, {}, json.dumps({'events': [dict(t=1, kind='human', label='rtsp://secret')]}).encode())
    assert 'secret' not in str(call(ROOT + '/events/' + CID))
    app.hub.request = lambda *a: (200, {}, b'x' * (hub_media.MAX_BODY + 1))
    assert call(CAM + '/snapshot.jpg')[0] == 502
    def forbidden(*args):
        raise Rejection(403, 'Нет доступа')
    app.hub.request = forbidden
    assert call(url)[0] == 403
    app.hub.request = request
    if ff.available():
        try:
            assert call(CAM + '/snapshot.jpg')[1].startswith(b'\xff\xd8')
            status, info, _ = call(CAM + '/live', {'quality': 'sub'})
            assert status == 200 and info['quality'] == 'main', info
            url = info['url']
            status, body, _ = call(url)
            assert status == 200, body
            name = next(line for line in body.decode().splitlines() if re.fullmatch(hub_media.TS, line))
            assert call(url.replace('index.m3u8', name))[1][0] == 0x47
            http_playback(url)
            app.live.touch(CID, 'local')
            assert call(CAM + '/live/stop', {})[0] == 200
            assert app.live.running(CID)
            app.live.stop_camera(CID, 'local')
            assert not app.live.running(CID)
        finally:
            app.live.stop_all()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
    print('Hub media OK, FFmpeg:', ff.available())
