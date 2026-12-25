"""Registration requires a one-use invitation and explicit admin approval."""
import http.cookiejar
import json
import urllib.error
import urllib.request
from srvtest import TestServer


def session(s):
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def call(method, path, body=None):
        req = urllib.request.Request(s.base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={'Content-Type': 'application/json'} if body is not None else {})
        try:
            with op.open(req, timeout=30) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, {}
    return call


def check(label, value):
    print(('ok   ' if value else 'FAIL ') + label)
    assert value, label


with TestServer() as s:
    guest = session(s)
    camera = s.call('POST', '/api/cameras', {'name': 'Test', 'url': 'demo://test'})[1]['camera']['id']
    check('anonymous cannot create invitations', guest('POST', '/api/invitations', {})[0] == 401)
    token = s.call('POST', '/api/invitations', {})[1]['token']
    check('invalid link rejected', guest('POST', '/api/invitations/register', {'token': 'x' * 43, 'name': 'guest', 'password': 'password-123'})[0] == 400)
    check('registration accepted', guest('POST', '/api/invitations/register', {'token': token, 'name': 'guest', 'password': 'password-123'})[0] == 200)
    check('link is single use', guest('POST', '/api/invitations/register', {'token': token, 'name': 'other', 'password': 'password-123'})[0] == 400)
    check('pending user cannot log in', guest('POST', '/api/login', {'name': 'guest', 'password': 'password-123'})[0] == 401)
    pending = s.call('GET', '/api/invitations')[1]['pending']
    check('pending response contains no password hashes', len(pending) == 1 and 'auth' not in json.dumps(pending))
    ident = pending[0]['id']
    check('empty permissions refused', s.call('POST', '/api/invitations/pending/' + ident, {'action': 'approve', 'role': 'viewer', 'perms': {}})[0] == 400)
    check('empty camera grants refused', s.call('POST', '/api/invitations/pending/' + ident,
          {'action': 'approve', 'role': 'viewer', 'perms': {'*': []}})[0] == 400)
    check('approval succeeds', s.call('POST', '/api/invitations/pending/' + ident, {'action': 'approve', 'role': 'viewer', 'perms': {camera: ['view']}})[0] == 200)
    check('approved user logs in', guest('POST', '/api/login', {'name': 'guest', 'password': 'password-123'})[0] == 200)
    state = guest('GET', '/api/state')[1]
    check('camera rights enforced', len(state['cameras']) == 1 and state['cameras'][0]['rights'] == ['view'])
    check('viewer cannot approve or list requests', guest('GET', '/api/invitations')[0] == 403 and guest('POST', '/api/invitations/pending/' + ident, {'action': 'approve', 'role': 'admin'})[0] == 403)
    token = s.call('POST', '/api/invitations', {})[1]['token']
    links = s.call('GET', '/api/invitations')[1]['links']
    s.call('DELETE', '/api/invitations/' + links[0]['id'])
    check('revoked link rejected', guest('POST', '/api/invitations/register', {'token': token, 'name': 'newone', 'password': 'password-123'})[0] == 400)
print('ВСЁ OK')
