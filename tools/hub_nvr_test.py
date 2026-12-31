"""Hub NVR routes with a local temporary clip. No device or network access."""
from pathlib import Path
import json
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import api_nvr as nvr, ext, hub_media as media
from hub_media_test import Handler, SITE, CID, ARCHIVE, VIEWER

BASE = ARCHIVE + '/nvr'
TIMES = {'from': '2026-01-03T03:04:05+03:00', 'to': '2026-01-03T03:05:05+03:00'}
CAM = dict(id=CID, url='rtsp://192.0.2.41/Streaming/Channels/201',
           nvr={'family': 'hikvision', 'channel': 2, 'host': '192.0.2.41'})
OTHER = '01010101'
DATA = bytes(range(256)) * 4300


def request(h, site, op, cid, args):
    assert site == SITE and cid == CID and op in media.NVR_OPS
    assert 'viewer' not in args
    result = media.execute(app, op, cid, dict(args, viewer=h.viewer))
    if op == 'nvr_video':
        assert len(result[2]) <= media.BLOCK
    return result


def call(method, path, body=None, header='', viewer=VIEWER):
    fn, m, role = ext.find(method, urlsplit(path).path[5:], False)
    assert fn and role == 'viewer'
    h = Handler(path, body, header)
    h.command = method
    h.viewer = viewer
    reply = fn(h, app, m)
    if reply is None:
        assert not h.close_connection
        return h.status, h.wfile.getvalue(), h.out
    return reply


def run():
    global app
    cameras = {CID: dict(CAM), OTHER: dict(CAM, id=OTHER)}
    cfg = SimpleNamespace(camera=cameras.get, lock=threading.RLock())
    app = SimpleNamespace(cfg=cfg, hub=SimpleNamespace(request=request))
    done = threading.Event()

    def synthetic(app, job, cam, start, end, duration):
        assert duration == nvr.MAX_SECONDS and cam == CAM
        Path(job['path']).write_bytes(DATA)
        with nvr._LOCK:
            job.update(state='ready', finished=time.monotonic())
        done.set()

    assert call('GET', BASE)[1] == dict(supported=True, family='hikvision', maxSeconds=60)
    cameras[CID] = dict(CAM, url='demo://test')
    assert call('GET', BASE)[1] == dict(supported=False, family=None, maxSeconds=60)
    assert call('POST', BASE, TIMES)[0] == 404
    cameras[CID] = dict(CAM)
    for wrong in [dict(TIMES, url='file:///'), dict(TIMES, viewer=VIEWER),
                  dict(TIMES, to='2026-01-03T03:05:06+03:00'), {}, {'from': [], 'to': []}]:
        assert call('POST', BASE, wrong)[0] == 400
    for args in [{}, {'viewer': None}, {'viewer': '../../'}, {'viewer': VIEWER, 'path': 'clip.mp4'}]:
        assert media.execute(app, 'nvr_cap', CID, args)[0] == 400
    with patch.object(nvr, '_work', synthetic):
        code, started, _ = call('POST', BASE, TIMES)
        assert code == 200 and started['ok'] is True and done.wait(3)
    key = started['job']
    path = BASE + '/' + key
    url = path + '/video'
    job = nvr._JOBS[key]
    assert call('GET', path)[1] == {'state': 'ready', 'error': None}
    assert call('GET', url)[1] == DATA
    for header, expected in [('bytes=-13', DATA[-13:]), ('bytes=12-20', DATA[12:21]),
                             ('bytes=0-', DATA[:media.BLOCK])]:
        status, data, headers = call('GET', url + '?download=1', header=header)
        assert status == 206 and data == expected
        assert headers['Content-Disposition'] == 'attachment; filename="nvr-clip.mp4"'
        assert headers['Content-Range'].endswith('/' + str(len(DATA)))
    assert call('GET', url, header='bytes=999999999-')[0] == 416
    assert call('GET', url + '?url=file:///')[0] == 400
    for method, target in [('GET', path), ('GET', url), ('DELETE', path)]:
        assert call(method, target, viewer='f' * 24)[0] == 404
    for op in ('nvr_status', 'nvr_stop', 'nvr_video'):
        args = dict(job=key, viewer=VIEWER)
        if op == 'nvr_video':
            args['range'] = ''
        assert media.execute(app, op, OTHER, args)[0] == 404
    job['owner'] = 123456
    assert call('GET', url)[0] == 404
    assert call('DELETE', path)[0] == 404
    job['owner'] = ('hub', VIEWER)
    cameras[CID] = dict(CAM, url='rtsp://192.0.2.41/Streaming/Channels/301',
                        nvr=dict(CAM['nvr'], channel=3))
    assert call('GET', url)[0] == 404
    cameras[CID] = dict(CAM)
    for response, target in [({'state': 'error', 'error': 'rtsp://private'}, path),
                             ({'family': 'dahua', 'maxSeconds': 60, 'supported': True, 'url': 'rtsp://private'}, BASE)]:
        app.hub.request = lambda *a: (200, {}, json.dumps(response).encode())
        status, result, _ = call('GET', target)
        assert status == 200 and 'private' not in str(result)
    app.hub.request = lambda *a: (200, {}, b'{"ok":true,"job":"../secret"}')
    assert call('POST', BASE, TIMES)[0] == 502
    app.hub.request = request
    assert call('DELETE', path)[1] == {'ok': True}
    assert not Path(job['path']).exists() and key not in nvr._JOBS
    assert call('GET', url)[0] == 404
    assert call('GET', path)[0] == 404


if __name__ == '__main__':
    try:
        run()
    finally:
        nvr.stop()
    print('Hub NVR OK')
