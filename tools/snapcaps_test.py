"""Hand-made snapshots (rackrec/api_snap.py) and «what the camera can do» (rackrec/api_caps.py) with a fake camera layer.    python tools/snapcaps_test.py"""
import os, re, sys, tempfile, threading
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rackrec import api_caps, api_snap, ff, onvif  # noqa: E402

fails = []


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


class Cfg:
    def __init__(self, cams):
        self.cams, self.lock = cams, threading.RLock()

    def camera(self, cid):
        return next((c for c in self.cams if c['id'] == cid), None)


class App:
    def __init__(self, root, cams):
        self.snapdir = os.path.join(root, 'snaps')
        os.makedirs(self.snapdir)
        self.cfg = Cfg(cams)

    def host(self, c):
        return '192.0.2.10'


class H:
    def __init__(self, path='', may=True):
        self.path, self._may, self.out, self.files = path, may, None, []

    def may(self, cid, action='view'):
        return self._may

    def send(self, code, body=b'', ctype='application/json', headers=None):
        self.out = (code, body)

    def err(self, code, text):
        self.out = (code, {'error': text})

    def send_file(self, full, ctype, name=None):
        self.out = (200, open(full, 'rb').read())
        self.files.append((full, name))


tmp = tempfile.mkdtemp()
app = App(tmp, [{'id': 'aaaaaaaa', 'name': 'Двор', 'url': 'rtsp://u:p@192.0.2.10/s', 'user': 'u', 'password': 'p'},
                {'id': 'bbbbbbbb', 'name': 'Демо', 'url': 'demo://test'}])
asked = []
ff.snapshot = lambda cam, height=720: (asked.append(height), b'\xff\xd8JPEGDATA\xff\xd9')[1]


def route(fn, rx, path, method_h=None):
    m = re.fullmatch(rx, path)
    return fn(method_h, app, m)


# --- take a picture: full size, kept, listed, served
h = H()
route(api_snap.snap_take, r'cameras/([0-9a-f]{8})/snapshot', 'cameras/aaaaaaaa/snapshot', h)
check('snapshot taken', h.out[0] == 200 and h.out[1]['ok'], h.out)
check('asked for the real size (height 0)', asked == [0], asked)
name = h.out[1]['name']
check('name is a timestamp', re.fullmatch(api_snap.NAME, name) is not None, name)
h2 = H()
route(api_snap.snap_take, r'cameras/([0-9a-f]{8})/snapshot', 'cameras/aaaaaaaa/snapshot', h2)
check('two pictures in one second do not overwrite', h2.out[1]['name'] != name, (name, h2.out[1]['name']))
h = H()
route(api_snap.snap_list, r'cameras/([0-9a-f]{8})/snapshots', 'cameras/aaaaaaaa/snapshots', h)
check('list has both, newest first', len(h.out[1]['snaps']) == 2 and h.out[1]['snaps'][0]['name'] >= h.out[1]['snaps'][1]['name'])
h = H('/api/snapshots/aaaaaaaa/' + name + '?dl=1')
route(api_snap.snap_get, r'snapshots/([0-9a-f]{8})/(' + api_snap.NAME + ')', 'snapshots/aaaaaaaa/' + name, h)
check('file served', h.out[0] == 200 and h.out[1].startswith(b'\xff\xd8'))
check('download name is ASCII', h.files and h.files[0][1] and h.files[0][1].isascii() and h.files[0][1].startswith('cam-aaaaaaaa_'), h.files)
h = H('/api/snapshots/aaaaaaaa/' + name)
route(api_snap.snap_get, r'snapshots/([0-9a-f]{8})/(' + api_snap.NAME + ')', 'snapshots/aaaaaaaa/' + name, h)
check('no dl=1 -> shown, not downloaded', h.files and h.files[0][1] is None)
check('a path outside the folder does not match the route', re.fullmatch(r'snapshots/([0-9a-f]{8})/(' + api_snap.NAME + ')', 'snapshots/aaaaaaaa/../x.jpg') is None)
h = H(may=False)
route(api_snap.snap_take, r'cameras/([0-9a-f]{8})/snapshot', 'cameras/aaaaaaaa/snapshot', h)
check('no access -> 404', h.out[0] == 404)
ff.snapshot = lambda cam, height=720: (_ for _ in ()).throw(ff.FFError('Камера не отвечает'))
h = H()
route(api_snap.snap_take, r'cameras/([0-9a-f]{8})/snapshot', 'cameras/aaaaaaaa/snapshot', h)
check('camera error -> 502 with text', h.out[0] == 502 and 'не отвечает' in h.out[1]['error'])
h = H()
route(api_snap.snap_del, r'snapshots/([0-9a-f]{8})/(' + api_snap.NAME + ')', 'snapshots/aaaaaaaa/' + name, h)
check('delete', h.out[0] == 200 and not os.path.exists(os.path.join(tmp, 'snapshots', 'aaaaaaaa', name)))
h = H()
route(api_snap.snap_del, r'snapshots/([0-9a-f]{8})/(' + api_snap.NAME + ')', 'snapshots/aaaaaaaa/' + name, h)
check('delete again -> 404', h.out[0] == 404)

# --- topics of a camera's event service
XML = '''<r xmlns:tns1="urn:x" xmlns:wstop="http://docs.oasis-open.org/wsn/t-1"><TopicSet>
 <RuleEngine><CellMotionDetector><Motion wstop:topic="true"><MessageDescription><Source/></MessageDescription></Motion></CellMotionDetector>
  <HumanDetect><Human wstop:topic="true"/></HumanDetect></RuleEngine>
 <VideoSource><Tamper wstop:topic="true"/></VideoSource></TopicSet></r>'''
topics = api_caps._leaf_topics(ET.fromstring(XML))
check('three topics found', len(topics) == 3, topics)
check('paths are full', 'RuleEngine/CellMotionDetector/Motion' in topics, topics)

# --- caps(): what a camera says -> yes/no list
caps_xml = ET.fromstring('<c><Capabilities><PTZ><XAddr>http://x/ptz</XAddr></PTZ><Imaging><XAddr>http://x/i</XAddr></Imaging></Capabilities></c>')
check('service present', api_caps._has(caps_xml, 'PTZ') and not api_caps._has(caps_xml, 'Analytics'))


def fake_ask(ip, user, pw):
    return {'device': {'manufacturer': 'Tiandy'}, 'features': [{'id': 'ptz', 'label': 'PTZ', 'ok': False, 'detail': ''}], 'codecs': ['h264'], 'topics': []}


calls = []
api_caps.ask = lambda *a: (calls.append(a), fake_ask(*a))[1]
h = H('/api/cameras/aaaaaaaa/caps')
route(api_caps.caps, r'cameras/([0-9a-f]{8})/caps', 'cameras/aaaaaaaa/caps', h)
check('caps answered', h.out[0] == 200 and h.out[1]['ok'] and h.out[1]['codecs'] == ['h264'], h.out)
h = H('/api/cameras/aaaaaaaa/caps')
route(api_caps.caps, r'cameras/([0-9a-f]{8})/caps', 'cameras/aaaaaaaa/caps', h)
check('second ask comes from the cache', len(calls) == 1, len(calls))
h = H('/api/cameras/aaaaaaaa/caps?refresh=1')
route(api_caps.caps, r'cameras/([0-9a-f]{8})/caps', 'cameras/aaaaaaaa/caps', h)
check('refresh asks the camera again', len(calls) == 2)
check('login passed to the camera layer, not into the answer', calls[0][1:] == ('u', 'p') and 'p' not in str(h.out[1].get('device')))
h = H('/api/cameras/bbbbbbbb/caps')
route(api_caps.caps, r'cameras/([0-9a-f]{8})/caps', 'cameras/bbbbbbbb/caps', h)
check('demo camera', h.out[0] == 200 and h.out[1].get('demo'))
api_caps._cache.clear()
api_caps.ask = lambda *a: (_ for _ in ()).throw(onvif.OnvifError('Камера не пускает: неверный логин или пароль'))
h = H('/api/cameras/aaaaaaaa/caps')
route(api_caps.caps, r'cameras/([0-9a-f]{8})/caps', 'cameras/aaaaaaaa/caps', h)
check('ONVIF error comes back as text, not 500', h.out[0] == 200 and not h.out[1]['ok'] and 'логин' in h.out[1]['error'])

print('\nВСЁ OK' if not fails else '\nЕСТЬ ОШИБКИ: ' + ', '.join(fails))
sys.exit(1 if fails else 0)
