"""Hermetic recorder archive tests: fake ffmpeg, synthetic addresses, temporary data."""
from datetime import datetime
import http.cookiejar
import json
import os
import secrets
from pathlib import Path
import sys
import tempfile
import time
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import api_nvr
from srvtest import TestServer


def user_call(opener, base, method, path, body=None):
    request = urllib.request.Request(base + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={'Content-Type': 'application/json'})
    try:
        with opener.open(request, timeout=5) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def main():
    start, end, duration = api_nvr._times({'from': '2026-01-02T03:04:05+03:00', 'to': '2026-01-02T03:04:35+03:00'})
    assert duration == 30
    cam = {'url': 'rtsp://192.0.2.41/Streaming/Channels/201', 'nvr': {'family': 'hikvision', 'host': '192.0.2.41', 'channel': 2}}
    binding = api_nvr._binding(cam)
    assert 'starttime=20260102T000405Z' in api_nvr._playback(cam, binding, start, end)['url']
    assert api_nvr._binding({**cam, 'url': 'rtsp://192.0.2.41/Streaming/Channels/301'}) is None
    assert api_nvr._binding({**cam, 'url': 'rtsp://192.0.2.42/Streaming/Channels/201'}) is None
    assert api_nvr._binding({**cam, 'nvr': []}) is None
    dahua = {'url': 'rtsp://192.0.2.41/cam/realmonitor?channel=2&subtype=0',
             'nvr': {'family': 'dahua', 'host': '192.0.2.41', 'channel': 2}}
    assert 'starttime=2026_01_02_03_04_05' in api_nvr._playback(dahua, api_nvr._binding(dahua), start, end)['url']
    for payload in [{'from': '2026-01-02T03:04:05', 'to': '2026-01-02T03:04:35'},
                    {'from': '2026-01-02T03:04:05+03:00', 'to': '2026-01-02T03:06:35+03:00'}]:
        try:
            api_nvr._times(payload)
            raise AssertionError('bad interval accepted')
        except ValueError:
            pass
    with tempfile.TemporaryDirectory() as folder:
        fake = Path(folder) / 'ffmpeg'
        fake.write_text('#!/bin/sh\nfor last do :; done\ncase "$last" in *clip.mp4) sleep 1; dd if=/dev/zero of="$last" bs=2048 count=2 2>/dev/null ;; *) exit 1 ;; esac\n')
        fake.chmod(0o755)
        fake_probe = Path(folder) / 'ffprobe'
        fake_probe.write_text('#!/bin/sh\necho 30.0\n')
        fake_probe.chmod(0o755)
        with TestServer(env={'PATH': folder + os.pathsep + os.environ.get('PATH', '')}) as server:
            code, preview = server.call('POST', '/api/nvr/channels/preview', {'host': '192.0.2.41', 'mode': 'dahua', 'count': 1})
            assert code == 200
            assert server.call('POST', '/api/nvr/channels/import', {'preview': preview['preview'], 'channels': [1]})[0] == 200
            cameras = server.call('GET', '/api/state')[1]['cameras']
            cid = cameras[0]['id']
            base = '/api/archive/' + cid + '/nvr'
            assert server.call('GET', base)[1]['supported']
            interval = {'from': '2026-01-02T03:04:05+03:00', 'to': '2026-01-02T03:04:35+03:00'}
            status, result = server.call('POST', base, interval)
            assert status == 200
            job = result['job']
            assert server.call('POST', base, interval)[0] == 429
            for _ in range(50):
                state = server.call('GET', base + '/' + job)[1]['state']
                if state != 'working':
                    break
                time.sleep(.1)
            assert state == 'ready', state
            status, content = server.call('GET', base + '/' + job + '/video', raw=True, headers={'Range': 'bytes=0-9'})
            assert status == 206 and len(content) == 10
            assert server.call('GET', base + '/' + job, anon=True)[0] in (401, 403)
            password = secrets.token_urlsafe(16)
            assert server.call('POST', '/api/users', {'name': 'limited', 'password': password, 'role': 'viewer', 'perms': {cid: ['view']}})[0] == 200
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            assert user_call(opener, server.base, 'POST', '/api/login', {'name': 'limited', 'password': password})[0] == 200
            assert user_call(opener, server.base, 'GET', base)[0] == 404
            assert user_call(opener, server.base, 'GET', base + '/' + job)[0] == 404
            assert server.call('DELETE', base + '/' + job)[0] == 200
            assert server.call('GET', base + '/' + job)[0] == 404
            status, result = server.call('POST', base, interval)
            assert status == 200
            stale = result['job']
            assert server.call('PUT', '/api/cameras/' + cid, {'url': 'rtsp://192.0.2.42/cam/realmonitor?channel=1&subtype=0'})[0] == 200
            assert server.call('GET', base)[1]['supported'] is False
            assert server.call('GET', base + '/' + stale)[0] == 404
    print('ВСЁ OK: recorder archive')


if __name__ == '__main__':
    main()
