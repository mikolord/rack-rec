"""Recorder grouping and credentials, isolated from real cameras and networks."""
import copy
import http.cookiejar
import json
import re
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import api_channels, api_recorders, ff, recorders
from rackrec.store import Store
from srvtest import TestServer

HOST = '198.51.100.10'


def camera(cid, port=554, channel=1, enabled=True):
    return {'id': cid, 'name': 'Канал ' + str(channel), 'url': f'rtsp://{HOST}:{port}/main{channel}',
            'sub': f'rtsp://{HOST}:{port}/sub{channel}', 'user': 'old-login', 'password': 'old-secret',
            'enabled': enabled, 'record': 'off', 'nvr': {'host': HOST, 'family': 'manual', 'ordinal': channel}}


class Handler:
    def __init__(self, data, confirmed=True):
        self.data = data
        self.confirmed = confirmed
        self.confirm_calls = []
    def body(self):
        return self.data
    def send(self, code, body):
        return code, body
    def err(self, code, text):
        return code, {'error': text}
    def confirm(self, data, action):
        self.confirm_calls.append((data, action))
        return not self.confirmed
    def viewer_key(self):
        return 'test-session'


class RecorderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Store(self.tmp.name)
        self.a = camera('aaaaaaaa', 554, 1, False)
        self.b = camera('bbbbbbbb', 554, 2, True)
        self.c = camera('cccccccc', 8554, 1, True)
        self.local = {'id': 'dddddddd', 'name': 'Прямая', 'url': 'demo://test', 'record': 'off', 'enabled': False}
        self.cfg.data['cameras'] = [self.a, self.b, self.c, self.local]
        self.cfg.data['users'] = [{'name': 'admin', 'auth': {'hash': 'unchanged-account-hash'}}]
        self.cfg.save()
        self.app = SimpleNamespace(cfg=self.cfg, live=SimpleNamespace(stop_camera=Mock()), status={}, ptz_cache={}, changed=Mock())
        self.rid = recorders.identity(self.cfg, self.a)
        self.other = recorders.identity(self.cfg, self.c)

    def tearDown(self):
        self.tmp.cleanup()

    def update(self, rid, body, confirmed=True):
        h = Handler(body, confirmed)
        m = re.fullmatch(r'(local|nvr-[0-9a-f]{16})', rid)
        return api_recorders.update(h, self.app, m), h

    def test_isolation_ports_and_local(self):
        self.assertEqual(self.rid, recorders.identity(self.cfg, self.b))
        self.assertNotEqual(self.rid, self.other)
        self.assertEqual(recorders.identity(self.cfg, self.local), 'local')
        self.assertEqual(len(recorders.list_for(self.cfg, self.cfg.cameras)), 3)
        self.assertEqual(recorders.identity(self.cfg, dict(self.a, url='rtsp://203.0.113.8/changed')), 'local')

    def test_rename_and_import_channel_keep_title(self):
        result, _ = self.update(self.rid, {'name': 'Север'})
        self.assertEqual(result[0], 200)
        token = 'isolated-test-token'
        api_channels._PREVIEWS[token] = {'owner': 'test-session', 'expires': time.time()+30, 'host': HOST,
            'mode': 'manual', 'user': 'channel-user', 'password': 'channel-pass',
            'rows': [{'ch': 3, 'name': 'Новый', 'main': f'rtsp://{HOST}:554/main3',
                      'sub': f'rtsp://{HOST}:554/sub3', 'source': ''}]}
        result = api_channels.import_channels(Handler({'preview': token, 'channels': [3], 'recorderName': 'Другое'}), self.app, None)
        self.assertEqual(result[0], 200)
        self.assertEqual(self.cfg.cameras[-1]['nvr']['name'], 'Север')
        self.assertEqual(recorders.identity(self.cfg, self.cfg.cameras[-1]), self.rid)
        saved = Store(self.tmp.name)
        self.assertEqual(saved.cameras[-1]['nvr']['name'], 'Север')
        self.assertEqual(self.c['nvr'].get('name'), None)

    def test_credentials_probe_only_one_primary_and_change_one_recorder(self):
        before_other = copy.deepcopy(self.c)
        before_account = copy.deepcopy(self.cfg.data['users'])
        body = {'name': 'Север', 'access': {'login': 'new-login', 'secret': 'new-secret'}}
        with patch.object(ff, 'probe', return_value={}) as probe:
            result, handler = self.update(self.rid, body)
        self.assertEqual(result[0], 200)
        self.assertEqual(probe.call_count, 1)
        tested = probe.call_args.args[0]
        self.assertEqual(tested['id'], self.b['id'])
        self.assertEqual(tested['url'], self.b['url'])
        self.assertEqual(tested['password'], 'new-secret')
        self.assertEqual((self.a['password'], self.b['password']), ('new-secret', 'new-secret'))
        self.assertEqual(self.c, before_other)
        self.assertEqual(self.cfg.data['users'], before_account)
        self.assertEqual(Store(self.tmp.name).data['users'], before_account)
        self.assertEqual(len(handler.confirm_calls), 1)

    def test_probe_uses_primary_not_substream(self):
        response = SimpleNamespace(returncode=0, stdout=json.dumps({'streams': [{'codec_type': 'video',
            'codec_name': 'h264', 'width': 640, 'height': 360, 'avg_frame_rate': '25/1'}]}).encode(), stderr=b'')
        with patch.object(ff, 'available', return_value=True), patch.object(ff, '_run', return_value=response) as runner:
            ff.probe(self.b)
        self.assertEqual(runner.call_count, 1)
        args = runner.call_args.args[0]
        self.assertTrue(any('/main2' in str(value) for value in args))
        self.assertFalse(any('/sub2' in str(value) for value in args))

    def test_concurrent_camera_change_aborts(self):
        body = {'name': 'Север', 'access': {'login': 'new-login', 'secret': 'new-secret'}}
        def changed(_cam):
            self.b['name'] = 'Изменили во время проверки'
            return {}
        with patch.object(ff, 'probe', side_effect=changed):
            result, _ = self.update(self.rid, body)
        self.assertEqual(result[0], 409)
        self.assertEqual(self.b['password'], 'old-secret')
        self.assertNotIn('name', self.b['nvr'])

    def test_invalid_credentials_do_not_probe(self):
        for access in ({'login': '', 'secret': 'x'}, {'login': 'u', 'secret': ''},
                       {'login': 'u\nother', 'secret': 'x'}, {'login': 'u', 'secret': 'x' * 121}):
            with self.subTest(access=access), patch.object(ff, 'probe') as probe:
                with self.assertRaises(ValueError):
                    self.update(self.rid, {'name': 'Север', 'access': access})
                probe.assert_not_called()

    def test_failed_probe_and_save_roll_back(self):
        before = copy.deepcopy(self.cfg.data)
        body = {'name': 'Север', 'access': {'login': 'new-login', 'secret': 'new-secret'}}
        with patch.object(ff, 'probe', side_effect=ff.FFError('no access')) as probe:
            result, _ = self.update(self.rid, body)
        self.assertEqual(result[0], 400)
        self.assertEqual(probe.call_count, 1)
        self.assertEqual(self.cfg.data, before)
        with patch.object(ff, 'probe', return_value={}), patch.object(self.cfg, 'save', side_effect=OSError('disk error')):
            with self.assertRaises(OSError):
                self.update(self.rid, body)
        self.assertEqual(self.cfg.data, before)
        self.assertEqual(Store(self.tmp.name).data, before)

    def test_reject_substitution_and_disabled_group(self):
        self.a['sub'] = 'rtsp://203.0.113.4:554/evil'
        before = copy.deepcopy(self.cfg.data)
        body = {'name': 'Север', 'access': {'login': 'new-login', 'secret': 'new-secret'}}
        with patch.object(ff, 'probe') as probe:
            result, _ = self.update(self.rid, body)
        self.assertEqual(result[0], 400)
        probe.assert_not_called()
        self.assertEqual(self.cfg.data, before)
        self.a['sub'] = f'rtsp://{HOST}:8554/other-port'
        with patch.object(ff, 'probe') as probe:
            result, _ = self.update(self.rid, body)
        self.assertEqual(result[0], 400)
        probe.assert_not_called()
        self.a['sub'] = ''
        self.b['enabled'] = False
        with patch.object(ff, 'probe') as probe:
            result, _ = self.update(self.rid, body)
        self.assertEqual(result[0], 409)
        probe.assert_not_called()

    def test_local_group_rename_and_no_shared_credentials(self):
        result, _ = self.update('local', {'name': 'Местный'})
        self.assertEqual(result[0], 200)
        self.assertEqual(Store(self.tmp.name).data['settings']['localRecorderName'], 'Местный')
        result, _ = self.update('local', {'name': 'Местный', 'access': {'login': 'u', 'secret': 'p'}})
        self.assertEqual(result[0], 400)


class StateTests(unittest.TestCase):
    def test_viewer_visibility_and_dual_auth_over_http(self):
        cams = [camera('aaaaaaaa', 554, 1, False), camera('bbbbbbbb', 554, 2, False),
                camera('cccccccc', 8554, 1, False),
                {'id': 'dddddddd', 'name': 'Прямая', 'url': 'demo://test', 'record': 'off', 'enabled': False}]
        config = {'secret': 'only-test-secret', 'epoch': 1, 'users': [], 'cameras': cams, 'settings': {}}
        with TestServer(config=config) as server:
            self.assertEqual(server.call('POST', '/api/setup', {'password': 'test-admin-pass'})[0], 200)
            status, state = server.call('GET', '/api/state')
            self.assertEqual(status, 200)
            rows = {c['id']: c for c in state['cameras']}
            self.assertEqual(set(rows), {c['id'] for c in cams})
            self.assertEqual(rows['aaaaaaaa']['recorderId'], rows['bbbbbbbb']['recorderId'])
            self.assertNotEqual(rows['aaaaaaaa']['recorderId'], rows['cccccccc']['recorderId'])
            self.assertEqual(rows['dddddddd']['recorderId'], 'local')
            rid = rows['aaaaaaaa']['recorderId']
            self.assertEqual(server.call('POST', '/api/users', {'name': 'viewer', 'role': 'viewer',
                'password': 'test-viewer-pass', 'perms': {'aaaaaaaa': ['view'], 'dddddddd': ['view']}})[0], 200)
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            def call(method, path, body=None):
                request = urllib.request.Request(server.base + path, method=method,
                    data=json.dumps(body).encode() if body is not None else None,
                    headers={'Content-Type': 'application/json'} if body is not None else {})
                try:
                    response = opener.open(request, timeout=10)
                except urllib.error.HTTPError as error:
                    response = error
                return response.status, json.loads(response.read().decode() or '{}')
            self.assertEqual(call('POST', '/api/login', {'name': 'viewer', 'password': 'test-viewer-pass'})[0], 200)
            code, view = call('GET', '/api/state')
            self.assertEqual(code, 200)
            self.assertEqual({c['id'] for c in view['cameras']}, {'aaaaaaaa', 'dddddddd'})
            self.assertEqual({r['id'] for r in view['recorders']}, {rid, 'local'})
            serialized = json.dumps(view, ensure_ascii=False)
            for secret in (HOST, 'old-login', 'old-secret', '8554', rows['cccccccc']['recorderId']):
                self.assertNotIn(secret, serialized)
            self.assertTrue(next(c for c in view['cameras'] if c['id'] == 'aaaaaaaa')['hasSub'])
            self.assertEqual(call('PUT', '/api/recorders/' + rid, {'name': 'Запрещено'})[0], 403)
            self.assertEqual(server.call('PUT', '/api/settings', {'dualAuth': True})[0], 200)
            body = {'name': 'Проверка', 'access': {'login': 'new-login', 'secret': 'new-secret'}}
            code, response = server.call('PUT', '/api/recorders/' + rid, body)
            self.assertEqual(code, 403)
            self.assertTrue(response.get('needPassword'))
            self.assertEqual(server.call('PUT', '/api/recorders/' + rid, body,
                                         headers={'X-RR-Confirm': 'wrong'})[0], 403)
            self.assertEqual(server.call('PUT', '/api/recorders/' + rid, body,
                                         headers={'X-RR-Confirm': 'test-admin-pass'})[0], 409)


if __name__ == '__main__':
    unittest.main()
