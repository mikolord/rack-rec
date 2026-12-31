"""Verify TLS proxy migration and rollback without a router or existing data."""
import copy
import http.client
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import identity, store
from srvtest import TestServer

OLD = 'https://old.example.org'
NEW = 'https://video.example.org'
ENV = dict(RR_PUBLIC_ORIGIN=NEW, RR_PUBLIC_ALIAS=OLD, RR_TRUSTED_PROXIES='127.0.0.1',
           RR_HUB_ENABLED='1', RR_DEMO_RECORDERS='1')


def refused(call):
    try:
        call()
    except (RuntimeError, ValueError, identity.Rejection):
        return
    raise AssertionError('Migration must fail closed')


def migration():
    with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, ENV):
        cfg = store.Store(folder)
        cfg.data.update(identity=dict(origin=OLD), hub=dict(enabled=True, sites={}))
        cfg.save()
        before = copy.deepcopy(cfg.data)
        with patch.dict(os.environ, RR_PUBLIC_ALIAS=''):
            refused(lambda: identity.initialize(cfg))
        for bad in (NEW, 'http://old.example.org', OLD + '/x', 'https://another.example.org'):
            with patch.dict(os.environ, RR_PUBLIC_ALIAS=bad):
                refused(lambda: identity.initialize(cfg))
        for update in (dict(mail=True), dict(providers={'test': dict(enabled=True)})):
            cfg.data['identity'] = dict(origin=OLD, **update)
            refused(lambda: identity.initialize(cfg))
        cfg.data = copy.deepcopy(before)
        cfg.data['hub']['sites']['existing'] = {}
        refused(lambda: identity.initialize(cfg))
        cfg.data = copy.deepcopy(before)
        with patch.object(cfg, 'save', side_effect=ValueError('disk error')):
            refused(lambda: identity.initialize(cfg))
        assert cfg.data == before
        identity.initialize(cfg)
        assert cfg.data['identity']['origin'] == NEW
        assert store.Store(folder).data == cfg.data
        identity.initialize(cfg)
        cfg.data['settings']['name'] = 'New name'
        cfg.save()
        refused(lambda: identity.restore_origin(folder, OLD, 'https://another.example.org'))
        assert store.Store(folder).data == cfg.data
        identity.restore_origin(folder, OLD, NEW)
        identity.restore_origin(folder, OLD, NEW)
        before['settings']['name'] = 'New name'
        assert store.Store(folder).data == before
        assert stat.S_IMODE(os.stat(cfg.path).st_mode) == 0o600
        print('ok  explicit pin migration, refusal and rollback preserve unrelated data')


def request(server, host, path, status, proto='https', method='GET', extra=None):
    con = http.client.HTTPConnection('127.0.0.1', server.port, timeout=5)
    try:
        headers = {'Host': host[8:], 'X-Forwarded-Proto': proto, **(extra or {})}
        con.request(method, path, headers=headers)
        response = con.getresponse()
        data = response.read()
        assert response.status == status, (path, response.status, status)
        if status in (307, 308):
            assert response.headers['Location'] == NEW + '/'
            assert 'no-store' in response.headers['Cache-Control']
            assert 'Set-Cookie' not in response.headers
        if status == 200 and path.startswith('/api/'):
            return json.loads(data)
    finally:
        con.close()


def gateway():
    with TestServer(env=ENV) as s:
        for path in ('/', '/index.html', '/?drop=1', '/index.html?discard=2'):
            request(s, OLD, path, 307)
        request(s, NEW, '/', 200)
        request(s, OLD, '/index.html', 200, extra={'Sec-Fetch-Mode': 'cors'})
        request(s, OLD, '/sw.js', 200)
        request(s, OLD, '/api/state?discard=1', 308, 'http')
        request(s, OLD, '/api/state', 403, 'http', 'POST')
        request(s, NEW, '/api/state', 403, 'https,http')
        request(s, 'https://wrong.example.org', '/', 421)
        request(s, OLD, '/api/identity/start', 403, method='POST', extra={'Origin': NEW})
        assert request(s, NEW, '/api/identity/options', 200)['server'] == NEW
        assert not request(s, OLD, '/api/identity/options', 200)['server']
        public = request(s, OLD, '/api/state', 200)
        assert not public['authed'] and 'demoRecorders' not in public
        assert s.call('GET', '/api/state')[1]['demoRecorders'] is True
        print('ok  old links, canonical login, API and service worker, spoofing and demo privacy')
    with TestServer() as s:
        assert not s.call('GET', '/api/state')[1]['demoRecorders']
        print('ok  other installations have no demo by default')


if __name__ == '__main__':
    migration()
    gateway()
