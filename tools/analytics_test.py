"""Frigate-shaped HTTP fixtures. No production cameras or notification recipients."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import sys
import threading
import time
import urllib.parse
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import analytics
from srvtest import TestServer

STATS = {'cameras': {'gate': {'camera_fps': 5, 'process_fps': 5, 'skipped_fps': 0}},
         'detectors': {'ov': {'inference_speed': 46.02}}}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == '/api/stats':
            value = STATS
        elif path == '/api/events':
            self.server.polls += 1
            if not self.server.rows:
                now = time.time()
                first = dict(id='1023.003-evt', label='person', start_time=now, end_time=now+.01, zones=['yard'],
                             data={'top_score': .93}, has_snapshot=True, camera='gate')
                self.server.rows = [first, first, dict(first, id='other', camera='unmapped'),
                                    dict(first, id='low', data={'top_score': .35}),
                                    dict(first, id='pet', label='dog'), dict(first, id='outside', zones=['road']),
                                    dict(first, id='bad', false_positive=True), dict(first, id='../../invalid')]
            value = self.server.rows
        elif path == '/api/events/1023.003-evt/snapshot.jpg':
            value = b'\xff\xd8sample\xff\xd9'
        else:
            self.send_error(404)
            return
        data = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.send_response(200)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def fixture():
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.polls, server.rows = 0, []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def check(label, condition):
    assert condition, label
    print('ok', label)


def run():
    for url in ('file:///dev/null', 'http://example.org', 'http://127.0.0.1/x', 'https://x@localhost', 'http://169.254.169.254'):
        try:
            analytics.endpoint(url)
            raise AssertionError('unsafe endpoint')
        except ValueError:
            pass
    check('local addresses only for plain HTTP', bool(analytics.endpoint('http://127.0.0.1:5000')))
    check('detector estimate', analytics.measure(STATS, 1)['grade'].endswith('справляется'))
    check('avoid overpromising', 'Малый' in analytics.measure(STATS, 16)['grade'])
    check('missing telemetry', 'Недостаточно' in analytics.measure(dict(STATS, detectors={}), 1)['grade'])
    check('dropped frames', 'потери' in analytics.measure(dict(STATS, cameras={'gate':dict(STATS['cameras']['gate'], skipped_fps=2)}), 1)['grade'])
    cfg = dict(analytics.DEFAULT, url='https://localhost', token=secrets.token_urlsafe(24))
    check('no token forwarding after address change', not analytics.config({'url': 'https://example.org'}, cfg, set())['token'])
    server = fixture()
    try:
        with TestServer() as s:
            def call(method, route, body=None, code=200, **kw):
                status, result = s.call(method, '/api/'+route, body, **kw)
                assert status == code, (route, status, code)
                return result
            call('GET', 'frigate', code=401, anon=True)
            check('default off', not call('GET', 'frigate')['settings']['enabled'])
            cam = call('POST', 'cameras', {'name': 'Gate', 'url': 'demo://test'})['camera']['id']
            call('PUT', 'live/limit', {'limit': 26}, code=400)
            call('PUT', 'live/limit', {'limit': 16, 'preferCopy': 'false'}, code=400)
            call('PUT', 'live/limit', {'limit': 16, 'preferCopy': False})
            check('manual stream preference saved', not call('GET', 'state')['settings']['preferCopy'])
            check('stream budget', call('GET', 'state')['liveLimit']==16)
            url = 'http://127.0.0.1:%s' % server.server_port
            draft = dict(enabled=True, url=url, mapping={cam:'gate'}, labels=['person'], zones=['yard'])
            call('PUT', 'frigate', dict(draft, mapping={cam:'unknown'}), code=400)
            call('PUT', 'frigate', dict(draft, token=secrets.token_urlsafe(16)), code=400)
            result = call('POST', 'frigate/check', dict(draft, count=3))
            check('result based on actual camera count', 'остальные каналы' in result['verdict'])
            check('live stats and CPU measurement', result['remote']['active']==1 and result['local']['count']==3)
            if s.ffmpeg:
                check('real H264 decode benchmark', result['local']['decodeFps'] > 0)
            check('testing keeps integration disabled', not call('GET', 'frigate')['settings']['enabled'] and not server.polls)
            persisted = call('PUT', 'frigate', draft)
            check('configuration saved', persisted['settings']['enabled'] and 'token' not in persisted['settings'])
            for _ in range(90):
                if server.polls >= 2:
                    break
                time.sleep(.1)
            rows = [e for e in call('GET', 'events')['events'] if (e.get('data') or {}).get('source')=='frigate']
            check('zone, class, score, mapping and deduplication', len(rows)==1 and server.polls>=2)
            ev = rows[0]
            check('event timestamp and label', ev['data']['objects']==['human'] and ev['cam']==cam and ev['end']>=ev['t'])
            check('snapshot', call('GET', 'events/'+ev['id']+'/snap.jpg', raw=True).startswith(b'\xff\xd8'))
            call('PUT', 'frigate', {'enabled':False})
            check('disabled and config retained', call('GET', 'frigate')['settings']['mapping']=={cam:'gate'})
            pw = secrets.token_urlsafe(20)
            call('POST', 'users', {'name':'visitor','password':pw,'role':'viewer','perms':{}})
            call('POST', 'logout', {})
            call('POST', 'login', {'name':'visitor','password':pw})
            call('GET','frigate',code=403)
            call('POST','frigate/check',{},code=403)
            call('PUT','live/limit',{'limit':25},code=403)
            check('viewer cannot see hidden event or settings', not call('GET','events')['events'] and 'frigate' not in call('GET','state')['settings'])
    finally:
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    run()
