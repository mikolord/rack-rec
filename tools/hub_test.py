"""Independent Hub + outbound recorders using real HTTP, TLS and temporary files."""
from concurrent.futures import ThreadPoolExecutor
import os
from unittest.mock import patch
import copy
import http.client
import http.cookiejar
import json
from pathlib import Path
import re
import secrets
import ssl
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import hub_join, mfa
from hub_fixture import TestServer, add_camera, check, edit, eventually, installation, join, recording


def viewer(hub, login, password):
    who = copy.copy(hub)
    who.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    assert check(who, 'login', dict(name=login, password=password))['ok']
    return who


def public(hub, path, body=None, headers=None, status=200):
    ctx = ssl.create_default_context(cafile=hub.gateway.ca)
    c = http.client.HTTPSConnection('127.0.0.1', hub.gateway.server_port, context=ctx, timeout=8)
    try:
        c.request('GET' if body is None else 'POST', '/api/' + path,
                  None if body is None else json.dumps(body),
                  {'Content-Type': 'application/json', **(headers or {})})
        response = c.getresponse()
        data = response.read()
        assert response.status == status, (path, response.status)
        return json.loads(data), response.headers
    finally:
        c.close()


def proxy_checks(hub):
    origin = hub.gateway.origin
    data, headers = public(hub, 'identity/options', headers={'X-Forwarded-Proto': 'http'})
    assert data['server'] == origin and data['providers'] == []
    assert 'max-age' in headers['Strict-Transport-Security']
    public(hub, 'identity/start', {}, headers={'Origin': origin}, status=400)
    public(hub, 'identity/start', {}, headers={'Origin': 'https://other.invalid'}, status=403)
    public(hub, 'hub/agent/poll', {'slots': 1, 'run': 'f' * 16}, status=401)
    for proto, method, status in (('http', 'GET', 308), ('http', 'POST', 403), ('https,http', 'GET', 403)):
        c = http.client.HTTPConnection('127.0.0.1', hub.port, timeout=3)
        c.request(method, '/api/state?discard=1', headers={'Host': origin[8:], 'X-Forwarded-Proto': proto})
        r = c.getresponse()
        assert r.status == status and (status != 308 or r.headers['Location'] == origin + '/')
        r.read()
        c.close()
    public(hub, 'identity/options', headers={'Host': 'other.invalid'}, status=421)
    assert 'hub' not in check(hub, 'state', auth=False)
    check(hub, 'hub/config', status=401, auth=False)
    check(hub, 'hub/config', dict(action='invite'), headers={'Origin': 'https://other.invalid'}, status=403)
    check(hub, 'hub/config', dict(action='invite', name='Дом', password='wrong', revision=check(hub, 'hub/config')['revision']), status=403)
    check(hub, 'hub/config', dict(action='invite', name='Дом', revision='old'), status=409)
    print('ok  trusted gateway, HTTPS redirect, Host, CSRF, local auth, stale revision')


def user_checks(hub, sid, cid, other):
    user = {'name': 'guest', 'password': secrets.token_urlsafe(14), 'role': 'viewer', 'cams': []}
    check(hub, 'users', user)
    guest = viewer(hub, user['name'], user['password'])
    assert not check(guest, 'state')['hub']['sites']
    root = 'hub/sites/' + sid
    check(guest, root, status=403)
    check(guest, 'hub/config', status=403)
    check(guest, 'hub/config', dict(action='remove', id=sid), status=403)
    grant = dict(name='guest', cameras=[cid], archive=False)
    edit(hub, 'update', id=sid, name='Офис', grants=[grant])
    assert [c['id'] for c in check(guest, root)['cameras']] == [cid]
    assert check(guest, 'state')['hub']['sites'][0]['total'] == 1
    assert check(guest, root)['cameras'][0]['rights'] == ['view']
    check(guest, root + '/cameras/' + other + '/snapshot.jpg', status=403)
    check(guest, root + '/archive/' + cid + '/days', status=403)
    check(guest, root + '/archive/' + cid + '/nvr', status=403)
    check(guest, root + '/events/' + cid)
    edit(hub, 'update', id=sid, name='Офис', grants=[dict(grant, archive=True)])
    check(guest, root + '/archive/' + cid + '/days')
    assert check(guest, root + '/archive/' + cid + '/nvr')['supported'] is False
    check(guest, root + '/archive/' + cid + '/nvr', {'from': 'bad', 'to': 'bad'}, status=400)
    check(hub, 'users/guest', method='DELETE')
    check(guest, root, status=401)
    check(hub, 'users', user)
    check(viewer(hub, user['name'], user['password']), root, status=403)
    print('ok  viewers, camera grants, independent archive right, re-created username')


def media_checks(hub, site, sid, cid):
    root = 'hub/sites/' + sid
    cam = root + '/cameras/' + cid
    snapshot = check(hub, cam + '/snapshot.jpg', raw=True)
    assert snapshot.startswith(b'\xff\xd8')
    path = recording(site, cid)
    full = path.read_bytes()
    assert len(full) > 512 * 1024
    day = path.parent.name
    assert day in check(hub, root + '/archive/' + cid + '/days')['days']
    data = check(hub, root + '/archive/' + cid + '?day=' + day)
    url = data['segments'][0]['url']
    assert url.startswith('/api/' + root + '/archive/' + cid + '/')
    assert check(hub, url, raw=True, status=206, headers={'Range': 'bytes=23-151'}) == full[23:152]
    assert check(hub, url, raw=True, status=206, headers={'Range': 'bytes=-73'}) == full[-73:]
    check(hub, url, raw=True, status=416, headers={'Range': 'bytes=99999999-'})
    assert check(hub, url, raw=True) == full
    stream = check(hub, cam + '/live', {'quality': 'sub'})
    playlist = check(hub, stream['url'], raw=True).decode('ascii')
    part = next(p for p in playlist.splitlines() if re.fullmatch(r'seg\d+\.ts', p))
    ts = check(hub, stream['url'].rsplit('/', 1)[0] + '/' + part, raw=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-i', 'pipe:0', '-frames:v', '1',
                    '-f', 'null', '-'], input=ts, check=True, timeout=15)
    check(hub, cam + '/live/stop', {})
    path.unlink()
    check(hub, url, status=404)
    assert not list(Path(hub.rec_dir).rglob('*.mp4')) and not list(Path(hub.data_dir).rglob('*.jpg'))
    print('ok  remote frame, HLS decoded, MP4 seek + full response, overwrite, no Hub copies')


def main():
    with installation() as hub, TestServer(env={'SSL_CERT_FILE': hub.gateway.ca}) as site:
        proxy_checks(hub)
        assert not check(site, 'hub/config')['enabled']
        cid = add_camera(site, 'Главный вход')
        other = add_camera(site, 'Двор')
        cancel = edit(hub, 'invite', name='Отмена')
        edit(hub, 'remove', id=cancel['id'])
        fields = dict(origin=hub.gateway.origin, pairCode=cancel['pairCode'], archive=True, cameras=None)
        edit(site, 'connect', **fields, status=400)
        edit(site, 'connect', **dict(fields, origin='http://127.0.0.1'), status=400)
        invite = edit(hub, 'invite', name='Офис')
        sid = invite['id']
        fields.update(pairCode=invite['pairCode'])
        edit(hub, 'connect', **fields, status=400)
        with TestServer() as untrusted:
            edit(untrusted, 'connect', **fields, status=502)
        edit(site, 'connect', **fields)
        eventually(lambda: any(s['id'] == sid and s['online'] for s in check(hub, 'state')['hub']['sites']))
        public(hub, 'hub/agent/enroll', dict(pairCode=invite['pairCode'], digest=secrets.token_hex(32)), status=403)
        local = json.loads((Path(site.data_dir) / 'config.json').read_text())
        token = local['hub']['connection']['token']
        for target in (site, hub):
            for url in ('hub/config', 'state', 'backup?pw=1', 'users'):
                raw = check(target, url, raw=True)
                assert token.encode() not in raw and invite['pairCode'].encode() not in raw
        assert token not in (Path(hub.data_dir) / 'config.json').read_text()
        assert not any(k in str(check(hub, 'hub/sites/' + sid)) for k in ('demo://', 'password', 'token', 'secret'))
        print('ok  one-use enrollment, reject HTTP and untrusted TLS, no tokens in backups or Hub')
        user_checks(hub, sid, cid, other)
        if site.ffmpeg:
            media_checks(hub, site, sid, cid)
        with TestServer(env={'SSL_CERT_FILE': hub.gateway.ca}) as second:
            allowed = add_camera(second, 'Вход')
            hidden = add_camera(second, 'Кабинет')
            sid2 = join(hub, second, 'Проходная', cameras=[allowed], archive=False)
            root = 'hub/sites/' + sid2
            assert len(check(hub, 'state')['hub']['sites']) == 2
            assert [c['id'] for c in check(hub, root)['cameras']] == [allowed]
            check(hub, root + '/archive/' + allowed + '/days', status=403)
            check(hub, root + '/events/' + hidden, status=403)
            check(hub, root + '/events/' + cid, status=403)
            with ThreadPoolExecutor(max_workers=8) as pool:
                urls = [root + '/events/' + allowed, 'hub/sites/' + sid + '/events/' + cid] * 8
                assert all('events' in r for r in pool.map(lambda url: check(hub, url), urls))
            edit(second, 'scope', archive=True, cameras=[hidden])
            eventually(lambda: [c['id'] for c in check(hub, root)['cameras']] == [hidden])
            check(hub, root + '/events/' + allowed, status=403)
            check(hub, root + '/archive/' + hidden + '/days')
            edit(second, 'scope', archive=False, cameras=[allowed])
            eventually(lambda: [c['id'] for c in check(hub, root)['cameras']] == [allowed])
            check(hub, root + '/archive/' + allowed + '/days', status=403)
            check(hub, root + '/events/' + allowed)
            edit(second, 'disconnect')
            eventually(lambda: len(check(hub, 'state')['hub']['sites']) == 1)
        edit(hub, 'remove', id=sid)
        eventually(lambda: check(site, 'hub/config')['connection']['status'] == 'revoked')
        check(hub, 'hub/sites/' + sid, status=403)
        edit(site, 'disconnect')
        assert check(site, 'hub/config')['connection'] is None
        print('ok  two independent sites, object restrictions, parallel requests and both revocation paths')
        cli = edit(hub, 'invite', name='Консоль')
        answers = ['', cli['origin'], '1', 'нет', 'да']
        with patch.dict(os.environ, RR_PORT=str(site.port)), patch('builtins.input', side_effect=answers), \
                patch('getpass.getpass', side_effect=[site.password, cli['pairCode']]):
            hub_join.setup()
        target = 'hub/sites/' + cli['id']
        eventually(lambda: any(s['id'] == cli['id'] and s['online'] for s in check(hub, 'state')['hub']['sites']))
        assert len(check(hub, target)['cameras']) == 1
        check(hub, target + '/archive/' + check(hub, target)['cameras'][0]['id'] + '/days', status=403)
        edit(site, 'disconnect')
        eventually(lambda: not check(hub, 'state')['hub']['sites'])
        print('ok  local CLI authentication and selective pairing without public access to the site')
        setup = check(hub, 'mfa/start', {'password': hub.password})
        recovery = check(hub, 'mfa/confirm', {'code': mfa.code_at(setup['secret'], int(time.time() // 30))})['recovery']
        assert edit(hub, 'invite', name='Склад')['needCode']
        assert edit(hub, 'invite', name='Склад', code=recovery[0])['ok']
        assert len(check(hub, 'hub/config')['sites']) == 1
        print('ok  Hub administration requires the configured second factor')
    print('HUB OK')


if __name__ == '__main__':
    main()
