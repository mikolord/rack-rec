"""Offline test of the Unix socket, local inference path and Frigate lifecycle."""
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import ai_worker, alarms, analytics, events, ff, store
from srvtest import TestServer


class Worker:
    def __init__(self, data):
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.settimeout(.1)
        self.requests = []
        self.end = False
        path = Path(data) / 'ai-worker'
        path.mkdir(mode=0o700)
        self.socket.bind(str(path / 'infer.sock'))
        self.socket.listen(4)
        self.thread = threading.Thread(target=self.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.end = True
        self.thread.join(1)
        self.socket.close()

    def run(self):
        while not self.end:
            try:
                conn, _ = self.socket.accept()
            except socket.timeout:
                continue
            with conn, conn.makefile('rb') as stream:
                conn.settimeout(4)
                cmd = stream.read(1)
                self.requests.append(cmd)
                if cmd == b'P':
                    response = {'ready': True, 'protocol': 1}
                elif cmd == b'B':
                    response = {'medianMs': 42, 'p95Ms': 47.8, 'samples': 16}
                elif cmd == b'F':
                    raw = stream.read(ai_worker.SIZE)
                    assert len(raw) == ai_worker.SIZE
                    response = {'scores': {'cat': .934, 'dog': .9, 'person': .2, 'truck': .91, 'na': 2}}
                else:
                    continue
                conn.sendall(json.dumps(response).encode() + b'\n')


def check(label, result):
    assert result, label
    print('ok', label)


def app_for(data):
    app = SimpleNamespace(cfg=store.Store(data))
    app.cfg.cameras.append(dict(id='a01', name='Garden', enabled=True, record='off'))
    app.alarms = a = alarms.Alarms.__new__(alarms.Alarms)
    a.app, a.events = app, events.Events(Path(data) / 'events')
    a.notifier, a.hook = Mock(), Mock()
    app.analytics = analytics.Bridge(app)
    return app


def test_local():
    with tempfile.TemporaryDirectory() as data, Worker(data) as worker:
        app = app_for(data)
        bridge, a = app.analytics, app.alarms
        evt = a.events.add('motion', 'a01', 'Movement', {'source': 'video'})
        bridge.submit('a01', evt['id'], b'jpeg')
        check('disabled: no frames or motion watcher', not bridge.pending and not a.motion_cfg(app.cfg.cameras[0]))
        cfg = analytics.config(dict(enabled=True, source='local', localCameras=['a01']), {}, {'a01'})
        bridge.store(cfg)
        check('motion watcher only during local mode', a.motion_cfg(app.cfg.cameras[0])['source']=='video' and
              app.cfg.cameras[0]['record']=='off')
        check('sensitive fallback only for unconfigured movement', a.motion_cfg(app.cfg.cameras[0])['sens']==8 and
              a.motion_cfg(dict(app.cfg.cameras[0], record='motion'))['sens']==5 and
              a.motion_cfg(dict(app.cfg.cameras[0], motion={'source':'camera'}))=={'source':'camera'} and
              a.motion_cfg(dict(app.cfg.cameras[0], motion={'source':'video','sens':2}))['sens']==2)
        check('actual socket probe', ai_worker.check(app, 16)['estimated']==3 and worker.requests==[b'B'])
        bridge.submit('a01', evt['id'], None)
        bridge.submit('other', evt['id'], b'wrong')
        check('unselected camera and empty snapshots ignored', not bridge.pending and bridge.status['noImage']==1)
        if ff.FFMPEG:
            jpeg = subprocess.check_output([ff.FFMPEG, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=640x360',
                                            '-frames:v', '1', '-threads', '1', '-c:v', 'mjpeg', '-f', 'image2pipe', 'pipe:1'])
            for _ in range(2):
                bridge.submit('a01', evt['id'], jpeg)
                bridge.poll()
            row = a.events.get(evt['id'])
            check('exact frame sent, class filtering, confidence and original source',
                  row['data']==dict(source='video', objects=['animal'], openvino={'animal': .934}) and
                  worker.requests[-2:]==[b'F',b'F'])
            check('one notification and hook per class', a.notifier.event.call_count==1 and a.hook.call_count==1)
            bridge.submit('a01', evt['id'], jpeg)
        bridge.store(dict(cfg, enabled=False))
        check('disabled clears queued frames and releases automatic motion', not bridge.pending and not a.motion_cfg(app.cfg.cameras[0]))


def test_remote():
    with tempfile.TemporaryDirectory() as data:
        app = app_for(data)
        bridge, a = app.analytics, app.alarms
        bridge.store(analytics.config(dict(enabled=True, url='http://127.0.0.1:5000', mapping={'a01':'yard'}), {}, {'a01'}))
        start = time.time() + .01
        row = dict(id='34.986-track', label='person', start_time=start, end_time=None,
                   data={'top_score': .93}, camera='yard')
        with patch.object(analytics, 'get', return_value=[row]):
            bridge.poll()
            bridge.poll()
        check('immediate event notification while object is present', len(a.events.query())==1 and a.hook.call_count==1)
        with patch.object(analytics.time, 'time', return_value=start+400), patch.object(
                analytics, 'get', side_effect=[[], dict(row, end_time=start+387)]) as client:
            bridge.poll()
        check('long event updated after five-minute window, no second alarm', a.events.query()[0]['end']==start+387 and
              not bridge.active and client.call_count==2 and a.hook.call_count==1)
        check('huge or non-finite statistics ignored', analytics.metric(10**400)==analytics.metric(float('nan'))==0)


def test_api():
    with TestServer() as server:
        cid = server.call('POST', '/api/cameras', {'name': 'Gate', 'url': 'demo://test'})[1]['camera']['id']
        opts = dict(enabled=True, source='local', localCameras=[cid])
        check('cannot enable a missing worker', server.call('PUT', '/api/frigate', opts)[0]==400)
        with Worker(server.data_dir) as worker:
            check('local worker is discoverable', server.call('GET', '/api/frigate')[1]['localAvailable'])
            report = server.call('POST', '/api/frigate/check', dict(opts, count=16))[1]
            check('combined verdict for 16 cameras', 'мало запаса' in report['verdict'])
            check('hardware probe never enables event processing',
                  report['detector']['estimated']==3 and worker.requests==[b'B'] and
                  not server.call('GET', '/api/frigate')[1]['settings']['enabled'])
            check('cannot enable without a selected camera', server.call('PUT','/api/frigate',dict(opts, localCameras=[]))[0]==400)
            check('invalid sensitivity rejected',server.call('PUT','/api/frigate',dict(opts,sensitivity=11))[0]==400)
            check('local toggle saves', server.call('PUT', '/api/frigate', opts)[0]==200)
            if ff.available():
                for _ in range(80):
                    status = server.call('GET', '/api/frigate')[1]['status']
                    if status.get('processed', 0):
                        break
                    time.sleep(.25)
                check('automatically detects motion from demo with default local sensitivity',
                      status.get('processed',0)>0 and b'F' in worker.requests)
                evt = server.call('GET','/api/events?kinds=motion')[1]['events'][0]
                check('server event contains class and score',evt['data']['openvino']['animal']==.934 and evt['snap'])
            check('local toggle stops',not server.call('PUT','/api/frigate',{'enabled':False})[1]['settings']['enabled'])


if __name__ == '__main__':
    test_remote()
    if hasattr(socket, 'AF_UNIX'):
        test_local()
        test_api()
    else:
        print('SKIP Unix socket not available')
