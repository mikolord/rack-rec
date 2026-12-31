"""Networkless private Frigate fixtures. Only synthetic events and demo sources."""
import base64
import json
import os
from pathlib import Path
import secrets
import socket
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from rackrec import ai_managed, analytics, events, store
from rackrec.alarms import Alarms
from srvtest import TestServer

JPEG = b'\xff\xd8example\xff\xd9'
ONE, TWO = 'a1b2c3d4', 'b2c3d4e5'
ZONE = dict(name='Вход', pts=[[.1, .1], [.9, .1], [.5, .9]], on=True)


class Controller:
    """Small socket peer for the HTTP and PWA tests. Never connects to a feed."""
    def __init__(self, base):
        self.folder = Path(base) / 'ai-frigate'
        self.folder.mkdir(mode=0o700)
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.bind(str(self.folder / 'control.sock'))
        self.socket.listen(3)
        self.socket.settimeout(.1)
        self.calls, self.rules, self.events = [], [], []
        self.end = threading.Event()
        self.thread = threading.Thread(target=self.worker, daemon=True)
        self.fps = 5

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.end.set()
        self.thread.join(3)
        self.socket.close()

    def reply(self, body):
        self.calls.append(body)
        op = body['op']
        if op == 'hello':
            return dict(protocol=1, maxCameras=16)
        if op == 'sync':
            self.rules = body['cameras']
            cams = {'cam_' + rule['id']: dict(camera_fps=self.fps, process_fps=self.fps, skipped_fps=0)
                    for rule in self.rules}
            return dict(phase='running' if cams else 'off', generation=1,
                        stats=dict(cameras=cams, detectors={'ov': {'inference_speed': 39}}))
        if body['generation'] != 1:
            raise ValueError()
        if op == 'events':
            return list(self.events)
        if op == 'snapshot':
            return base64.b64encode(JPEG).decode('ascii')
        if op == 'ack':
            self.events = [ev for ev in self.events if ev['id'] not in body['ids']]
            return True
        raise ValueError()

    def worker(self):
        while not self.end.is_set():
            try:
                client, _ = self.socket.accept()
            except socket.timeout:
                continue
            with client:
                client.settimeout(4)
                try:
                    with client.makefile('rb') as f:
                        answer = self.reply(json.loads(f.readline(200_000)))
                    raw = json.dumps(dict(result=answer)).encode()
                except Exception:
                    raw = b'{"error":true}'
                try:
                    client.sendall(raw + b'\n')
                except OSError:
                    pass


def options(cid, **changes):
    data = dict(enabled=True, source='managed', fps=5, labels=['person'], minScore=70,
                videoCameras=[cid], rules={cid: dict(zones=[ZONE], stream='sub', labels=['cat'], minScore=76)})
    return {**data, **changes}


class ManagedTest(unittest.TestCase):
    def test_validate(self):
        for bad in [dict(fps=4), dict(fps=True), dict(videoCameras=[]), dict(videoCameras=[TWO]),
                    dict(rules={TWO: {}}), dict(rules={ONE: {'stream': 'url'}}),
                    dict(rules={ONE: {'labels': ['unknown']}}), dict(rules={ONE: {'minScore': 101}}),
                    dict(rules={ONE: {'zones': [dict(ZONE, pts=[[0, 0], [1, 1], [.5, .5]])]}}),
                    dict(rules={ONE: {'zones': [dict(ZONE, pts=[[0, 0], [0, 1], [-1, 1]])]}}),
                    dict(rules={ONE: {'zones': [ZONE] * 5}})]:
            with self.assertRaises(ValueError):
                analytics.config(options(ONE, **bad), {}, {ONE})
        ids = ['%08x' % n for n in range(17)]
        with self.assertRaises(ValueError):
            analytics.config(options(ids[0], videoCameras=ids), {}, set(ids))
        self.assertEqual(len(analytics.config(options(ids[0], videoCameras=ids[:16]), {}, set(ids))['videoCameras']), 16)

    def test_import_and_cleanup(self):
        with tempfile.TemporaryDirectory() as root, Controller(root) as peer:
            cfg = store.Store(root)
            value = secrets.token_urlsafe(16)
            cfg.cameras.extend([dict(id=ONE, name='Demo', record='continuous', url='rtsp://192.0.2.5/primary',
                                     sub='rtsp://192.0.2.5/secondary', user='camera-test', password=value),
                                dict(id=TWO, name='Elsewhere', record='off', url='demo://test')])
            log = events.Events(Path(root) / 'events')
            alarm = SimpleNamespace(events=log, OBJECT_TEXT=Alarms.OBJECT_TEXT, hook=Mock(), notifier=Mock())
            app = SimpleNamespace(cfg=cfg, alarms=alarm)
            bridge = analytics.Bridge(app)
            self.addCleanup(bridge.managed.deactivate)
            self.assertEqual(bridge.public()['settings']['source'], 'managed')
            c = analytics.config(options(ONE), {}, {ONE, TWO})
            bridge.store(c)
            t = time.time() + .1
            base = dict(id='1700000000.1-aa', camera='cam_' + ONE, label='cat', data={'top_score': .91},
                        start_time=t, has_snapshot=False, end_time=None, zones=['area_0'])
            peer.events = [base, dict(base, id='1700000000.1-bb', zones=[]), dict(base, id='1700000000.1-cc', label='person'),
                           dict(base, id='1700000000.1-dd', data={'top_score': .6}),
                           dict(base, id='1700000000.1-ee', camera='cam_' + TWO)]
            peer.fps = 0
            bridge.poll()
            self.assertFalse(bridge.status['online'])
            self.assertEqual(bridge.status['phase'], 'waiting')
            self.assertTrue(bridge.managed.video[ONE].camera['url'].endswith('secondary'))
            self.assertEqual(len(log.query()), 1)
            ev = log.query()[0]
            self.assertEqual((ev['cam'], ev['retention'], ev['data']['zones']), (ONE, 'archive', ['Вход']))
            self.assertFalse(ev['snap'])
            self.assertEqual(bridge.active_event_ids(), {ev['id']})
            peer.fps = 5
            peer.events = [dict(e, end_time=t + .1, has_snapshot=True) for e in peer.events]
            bridge.poll()
            self.assertTrue(bridge.status['online'])
            self.assertEqual(bridge.status['streams'][ONE]['fps'], 5)
            self.assertEqual(Path(log.snapshot_path(ev['id'])).read_bytes(), JPEG)
            self.assertEqual(log.get(ev['id'])['end'], t + .1)
            self.assertFalse(peer.events)
            self.assertFalse(bridge.active_event_ids())
            self.assertEqual(alarm.hook.call_count, 1)
            req = json.dumps(peer.calls)
            for hidden in [value, 'rtsp://', 'camera-test', '192.0.2.5', 'Demo', 'Вход']:
                self.assertNotIn(hidden, req)
            self.assertEqual(set(peer.rules[0]), {'id', 'labels', 'minScore', 'zones', 'fps'})
            cfg.cameras[0]['enabled'] = False
            bridge.poll()
            self.assertFalse(bridge.managed.video)
            self.assertFalse(list(peer.folder.glob('video-*')))
            self.assertFalse(peer.rules)
            self.assertFalse(bridge.status['online'])
            bridge.managed.deactivate()

    def test_api_toggle_and_deletion(self):
        with TestServer() as server, Controller(server.data_dir) as peer:
            def call(method, route, body=None, code=200):
                actual, r = server.call(method, '/api/' + route, body)
                self.assertEqual(actual, code, route)
                return r
            cid = call('POST', 'cameras', {'name': 'Gate', 'url': 'demo://test'})['camera']['id']
            self.assertTrue(call('GET', 'frigate')['managedAvailable'])
            report = call('POST', 'frigate/check', {**options(cid), 'count': 1})
            self.assertTrue(report['module'])
            self.assertFalse(peer.rules)
            self.assertFalse(call('GET', 'frigate')['settings']['enabled'])
            call('PUT', 'frigate', options(cid))
            for _ in range(80):
                if peer.rules:
                    break
                time.sleep(.05)
            self.assertEqual(peer.rules[0]['id'], cid)
            call('DELETE', 'cameras/' + cid, {})
            cfg = call('GET', 'frigate')['settings']
            self.assertFalse(cfg['enabled'] or cfg['videoCameras'] or cfg['rules'])
            for _ in range(100):
                if not peer.rules:
                    break
                time.sleep(.05)
            self.assertFalse(peer.rules)
            self.assertFalse(list(peer.folder.glob('video-*')))

    def test_absence_and_bad_permissions(self):
        with tempfile.TemporaryDirectory() as root:
            a = SimpleNamespace(cfg=store.Store(root))
            self.assertFalse(ai_managed.installed(a))
            with Controller(root) as peer:
                self.assertTrue(ai_managed.installed(a))
                os.chmod(peer.folder, 0o755)
                self.assertFalse(ai_managed.installed(a))
                with self.assertRaises(ValueError):
                    ai_managed.ready(a)


if __name__ == '__main__':
    unittest.main()
