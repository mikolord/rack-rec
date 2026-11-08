"""Camera video settings API (rackrec/api_video.py) with a fake camera layer, and the maker name taken from ONVIF.    python tools/video_test.py"""
import os, sys, threading, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rackrec import api_video, brands, camconfig, ff, onvif  # noqa: E402

fails = []
_real_sleep = time.sleep
time.sleep = lambda s: _real_sleep(0.01)       # the re-read waits 4 s for the camera; not in a test


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


# --- maker names: an ONVIF «Tiandy Tech» camera that answers the Hikvision way must not become «Hikvision»
check('Tiandy Tech -> Tiandy', brands.clean('Tiandy Tech') == 'Tiandy', brands.clean('Tiandy Tech'))
check('Hikvision', brands.clean('HIKVISION') == 'Hikvision')
check('Dahua', brands.clean('Dahua') == 'Dahua')
check('unknown maker keeps its name, suffix removed', brands.clean('Ivideon Technology Co., Ltd.') == 'Ivideon', brands.clean('Ivideon Technology Co., Ltd.'))
check('empty', brands.clean('') == '')


# --- the routes
class Cfg:
    def __init__(self, cams):
        self.cams, self.lock, self.saved = cams, threading.RLock(), 0

    def camera(self, cid):
        return next((c for c in self.cams if c['id'] == cid), None)

    def save(self):
        self.saved += 1


class App:
    def __init__(self, cams):
        self.cfg, self.changes = Cfg(cams), 0

    def host(self, c):
        return '192.0.2.10'

    def changed(self):
        self.changes += 1


class H:
    def __init__(self, body=None):
        self._b, self.out = body or {}, None

    def body(self):
        return self._b

    def send(self, code, data=None, **kw):
        self.out = (code, data)

    def err(self, code, text):
        self.out = (code, {'error': text})


PROFILES = [
    {'token': 'p0', 'name': 'main', 'codec': 'h264', 'width': 1920, 'height': 1080, 'fps': 15, 'bitrate': 2048, 'gop': 30, 'options': {'codecs': ['h264', 'h265'], 'resolutions': [[1920, 1080]], 'fps': [1, 25], 'bitrate': [32, 8192]}},
    {'token': 'p1', 'name': 'sub', 'codec': 'h264', 'width': 640, 'height': 360, 'fps': 10, 'bitrate': 512, 'gop': 20, 'options': {'codecs': ['h264'], 'resolutions': [[640, 360]], 'fps': [1, 25], 'bitrate': [32, 2048]}},
]
calls = []
camconfig.get = lambda ip, u, p: [dict(x) for x in PROFILES]


def fake_set(ip, u, p, token, **kw):
    calls.append((ip, u, token, kw))
    if kw.get('fps') == 99:
        raise ValueError('Камера так не умеет: частота кадров')


camconfig.set = fake_set
ff.probe = lambda cam: {'codec': 'hevc', 'width': 2560, 'height': 1440, 'fps': 20, 'audio': None}
app = App([{'id': 'aaaaaaaa', 'url': 'rtsp://192.0.2.10/s0', 'sub': 'rtsp://192.0.2.10/s1', 'user': 'admin', 'password': 'x'},
           {'id': 'bbbbbbbb', 'url': 'demo://test'}])

h = H()
api_video.video_get(h, app, type('M', (), {'group': lambda self, i: 'aaaaaaaa'})())
check('GET: profiles with roles', h.out[0] == 200 and h.out[1]['ok'] and [p['role'] for p in h.out[1]['profiles']] == ['main', 'sub'], str(h.out))
h = H()
api_video.video_get(h, app, type('M', (), {'group': lambda self, i: 'bbbbbbbb'})())
check('GET: demo camera has none', h.out[1].get('demo') is True)
h = H()
api_video.video_get(h, app, type('M', (), {'group': lambda self, i: 'cccccccc'})())
check('GET: unknown camera 404', h.out[0] == 404)

h = H({'token': 'p0', 'width': 2560, 'height': 1440, 'fps': 20, 'bitrate': 4096, 'codec': 'h265'})
api_video.video_put(h, app, type('M', (), {'group': lambda self, i: 'aaaaaaaa'})())
check('PUT: passed to the camera', h.out[1].get('ok') and calls and calls[-1][2] == 'p0' and calls[-1][3] == {'width': 2560, 'height': 1440, 'fps': 20, 'bitrate': 4096, 'codec': 'h265'}, str(calls))
h = H({'token': 'p0', 'fps': 99})
api_video.video_put(h, app, type('M', (), {'group': lambda self, i: 'aaaaaaaa'})())
check('PUT: refusal text reaches the user', h.out[1].get('ok') is False and 'частота' in h.out[1]['error'], str(h.out))
h = H({'fps': 5})
api_video.video_put(h, app, type('M', (), {'group': lambda self, i: 'aaaaaaaa'})())
check('PUT: no profile -> 400', h.out[0] == 400)
h = H({'token': 'p0', 'fps': True})
api_video.video_put(h, app, type('M', (), {'group': lambda self, i: 'aaaaaaaa'})())
check('PUT: junk value -> 400', h.out[0] == 400)

for _ in range(100):
    if app.changes:
        break
    _real_sleep(0.05)
cam = app.cfg.cams[0]
check('after PUT the stream is re-read and the recorder told', app.changes >= 1 and cam.get('width') == 2560 and cam.get('sub_codec') == 'hevc', str(cam))

print('FAIL: %d' % len(fails) if fails else 'ВСЁ OK')
sys.exit(1 if fails else 0)
