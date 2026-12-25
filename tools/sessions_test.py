"""HTTP connection reuse and independent HLS viewers on temporary data."""
import http.client
import json
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec.live import IDLE, Live
from srvtest import TestServer


def check(label, condition):
    print(('ok   ' if condition else 'FAIL ') + label)
    if not condition:
        raise AssertionError(label)


def requests(server):
    cookies = next(h.cookiejar for h in server.op.handlers if hasattr(h, 'cookiejar'))
    cookie = next(iter(cookies))
    headers = {'Cookie': cookie.name + '=' + cookie.value, 'Content-Type': 'application/json'}
    connection = http.client.HTTPConnection('127.0.0.1', server.port, timeout=10)
    connection.connect()
    original = connection.sock
    cam = server.call('POST', '/api/cameras', {'name': 'Тест', 'url': 'demo://test'})[1]['camera']['id']
    url = '/api/cameras/' + cam
    backup = server.call('GET', '/api/backup', raw=True)[1]
    for path, body, expected, auth in [
        ('/api/logout', b'{}', 200, True),
        ('/api/discover/stop', b'{}', 200, True),
        (url + '/live/stop', b'{}', 200, True),
        (url + '/live/stop', b'{}', 401, False),
        ('/api/clientlog', b'[]', 400, True),
        ('/api/backup/preview', backup + b' ' * 70000, 200, True),
    ]:
        connection.request('POST', path, body=body, headers=headers if auth else {})
        response = connection.getresponse()
        data = response.read()
        if path == '/api/backup/preview':
            check('большая резервная копия прочитана полностью', json.loads(data)['ok'])
        connection.request('GET', '/api/state')
        state = connection.getresponse()
        anonymous = not json.loads(state.read())['authed']
        check('тот же сокет после ' + path + ' (' + str(expected) + ')',
              response.status == expected and state.status == 200 and anonymous and connection.sock is original)
    connection.request('POST', '/api/clientlog', body=b' ' * 65537, headers=headers)
    response = connection.getresponse()
    response.read()
    check('слишком большой обычный запрос отклонён', response.status == 400 and response.will_close)
    connection.close()
    server.call('PUT', url, {'enabled': False})
    for method, suffix in [('POST', '/live'), ('GET', '/snapshot.jpg'), ('POST', '/snapshot')]:
        check('выключенная камера не запускается через ' + suffix,
              server.call(method, url + suffix, raw=True)[0] == 409)


def viewers():
    live = Live.__new__(Live)
    live.lock = threading.Lock()
    live.s = {}
    cid = '01234567'
    sub = cid + '-s'
    for key in (cid, sub):
        live.s[key] = {'proc': SimpleNamespace(poll=lambda: None), 'viewers': {}}
        live.touch(key, 1)
    live.touch(sub, 2)
    with patch.object(live, '_drop', side_effect=live.s.pop):
        live.stop_camera(cid, 1)
        check('второй зритель продолжает смотреть лёгкий поток', set(live.s) == {sub} and live.running(cid))
        live.s[sub]['viewers'][3] = time.time() - IDLE - 1
        live.stop_camera(cid, 2)
        check('последний зритель освобождает поток', not live.s and not live.running(cid))
        live.s.update({cid: {'viewers': {1: time.time()}}, sub: {'viewers': {2: time.time()}}})
        live.stop_camera(cid)
        check('смена камеры останавливает оба потока', not live.s)


if __name__ == '__main__':
    with TestServer() as server:
        requests(server)
    viewers()
    print('ВСЁ OK')
