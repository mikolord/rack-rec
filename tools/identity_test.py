"""Loopback HTTP tests of independent identities; never contact an OAuth provider or mail server."""
import base64
import copy
import http.client
from http.cookies import SimpleCookie
import json
from pathlib import Path
import re
import secrets
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import (api_identity, api_identity_mail, api_identity_sso, api_invites, auth, backup,
                     identity, identity_mail, mfa, server, sso_providers, store, users)

HOST = 'video.example.org'
SITE = 'https://' + HOST
PASSWORD = 'local-test-only'
BOX = 'owner@example.org'


class Browser:
    def __init__(self, port):
        self.port = port
        self.jar = {}
        self.last = None

    def request(self, path, body=None, *, status=200, host=HOST, secure=True, origin=None, method=None, address=None):
        headers = {'Host': host, 'Cookie': '; '.join(k + '=' + v for k, v in self.jar.items())}
        if secure:
            headers['X-Forwarded-Proto'] = 'https'
        if address:
            headers['X-Real-IP'] = address
        if body is not None:
            headers.update({'Content-Type': 'application/json',
                            'Origin': origin or ('https://' if secure else 'http://') + host})
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        try:
            conn.request(method or ('GET' if body is None else 'POST'), '/api/' + path,
                         None if body is None else json.dumps(body), headers)
            reply = conn.getresponse()
            self.last = reply.headers
            raw = reply.read()
            if reply.status != status:
                raise AssertionError(f'{path.split("?")[0]}: expected {status}, got {reply.status}')
            for row in reply.headers.get_all('Set-Cookie', []):
                parsed = SimpleCookie(row)
                for k, morsel in parsed.items():
                    if morsel.value:
                        self.jar[k] = morsel.value
                    else:
                        self.jar.pop(k, None)
            if path.startswith('identity/') and reply.status == 200:
                assert 'no-store' in reply.headers['Cache-Control']
            if reply.status == 303:
                assert not raw
                assert reply.headers['Referrer-Policy'] == 'no-referrer'
                return reply.headers['Location']
            return json.loads(raw or '{}')
        finally:
            conn.close()

    def login(self, name='admin', password=PASSWORD, **kwargs):
        return self.request('login', dict(name=name, password=password), **kwargs)

    def start(self, provider='google', intent='login', **data):
        if intent == 'link':
            data.setdefault('password', PASSWORD)
        result = self.request('identity/start', dict(provider=provider, intent=intent, **data))
        cookie = self.last['Set-Cookie']
        assert all(x in cookie for x in ['__Host-', 'Secure', 'HttpOnly', 'SameSite=Lax', 'Path=/'])
        assert 'Domain=' not in cookie
        params = parse_qs(urlsplit(result['url']).query)
        assert params['redirect_uri'] == [f'{SITE}/api/identity/callback/{provider}']
        assert params['code_challenge_method'] == ['S256']
        assert params['state'] and not any(k in params for k in ('secret', 'password', 'code_verifier'))
        return params['state'][0]

    def callback(self, state, provider='google', code='demo-subject', **kwargs):
        return self.request('identity/callback/' + provider + '?' +
                            urlencode({'code': code, 'state': state}), status=303, **kwargs)

    def pending(self, stage):
        return self.request('identity/pending/' + stage)['attempt']


class IdentityService(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = server.Server(('127.0.0.1', 0), server.Handler)
        cls.port = cls.srv.server_port
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        proxy = patch.dict('os.environ', RR_TRUSTED_PROXIES='127.0.0.1')
        proxy.start()
        self.addCleanup(proxy.stop)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        server.APP = app = server.App.__new__(server.App)
        self.app = app
        app.cfg = store.Store(directory.name)
        self.cfg = app.cfg
        app.users = users.Users(app.cfg)
        app.users.add('admin', PASSWORD, 'admin')
        app.users.add('user', PASSWORD, 'viewer', perms={'camera1': ['view']})
        app.auth_lock = threading.RLock()
        app.identity = identity.Transient()
        app.fails = {}
        app.cfg.data['settings']['email'] = dict(host='smtp.example.org', sender='server@example.org',
                                               secure=True, port=465, to=['alerts@example.org'])
        self.admin, self.viewer = Browser(self.port), Browser(self.port)
        self.admin.login()
        self.viewer.login('user')
        self.spec = dict(origin=SITE, password=PASSWORD, mail=True, providers=[
            dict(id=p, clientId=str(i + 100), clientSecret=secrets.token_urlsafe(24), enabled=True)
            for i, p in enumerate(identity.PROVIDERS)])
        fake = patch.object(sso_providers, 'exchange', side_effect=lambda *a: {'sub': a[4], 'label': BOX})
        self.exchange = fake.start()
        self.addCleanup(fake.stop)
        delivery = patch.object(identity_mail, 'queue', return_value=True)
        self.sent = delivery.start()
        self.addCleanup(delivery.stop)
        self.result = self.admin.request('identity/config', self.spec)
        self.spec['revision'] = self.result['revision']

    def code(self):
        return re.search(r'Код: ([0-9]{8})', self.sent.call_args.args[3])[1]

    def verify_mail(self, browser, addr=BOX):
        browser.request('identity/email/start', dict(email=addr, password=PASSWORD))
        code = self.code()
        browser.request('identity/email/confirm', dict(code=code))

    def test_isolation_and_redaction(self):
        for p in self.spec['providers']:
            self.assertNotIn(p['clientSecret'], json.dumps(self.result))
            self.assertNotIn(p['clientSecret'].encode(), backup.export(self.cfg, True))
        anon = Browser(self.port)
        anon.request('identity/config', status=401)
        self.viewer.request('identity/config', status=403)
        self.viewer.request('identity/config', self.spec, status=403)
        self.admin.request('identity/config', self.spec, secure=False, status=403)
        self.admin.request('identity/config', self.spec, origin='https://other.example.org', status=403)
        self.admin.request('identity/config', dict(self.spec, revision='stale'), status=409)
        self.admin.request('identity/config', dict(self.spec, password='wrong'), status=403)
        for value in ['http://example.org', SITE + '/path', SITE + '?a=1', 'https://x@y.org', SITE + ':88888']:
            self.admin.request('identity/config', dict(self.spec, origin=value), status=400)
        for options in [dict(secure=False), dict(host='other.example.org')]:
            display = anon.request('identity/options', **options)
            self.assertEqual(display['providers'], [])
            self.assertFalse(display['mail'])
        self.assertEqual(anon.request('identity/options')['providers'], list(identity.PROVIDERS))
        self.assertNotIn('secret', json.dumps(anon.request('identity/options')).lower())
        before = self.cfg.data['identity']['providers']['google']['secret']
        self.spec['providers'][0]['clientSecret'] = ''
        self.admin.request('identity/config', self.spec)
        self.assertEqual(before, self.cfg.data['identity']['providers']['google']['secret'])
        self.assertEqual(store.Store(self.cfg.folder).data['identity'], self.cfg.data['identity'])

    def test_three_providers_no_automatic_email_matching(self):
        self.verify_mail(self.admin)
        for provider in identity.PROVIDERS:
            visitor = Browser(self.port)
            self.assertEqual(visitor.callback(visitor.start(provider), provider), '/#identity=unknown')
            visitor.request('identity/me', status=401)
            state = self.viewer.start(provider, 'link')
            self.assertEqual(self.viewer.callback(state, provider), '/#identity=review')
            review = self.viewer.request('identity/pending/review')
            self.assertEqual((review['name'], review['label'], review['provider']), ('user', BOX, provider))
            self.assertNotIn('key', review)
            self.viewer.request('identity/review', dict(approve=True, attempt=review['attempt']))
            self.assertNotIn('demo-subject', json.dumps(self.cfg.data))
            self.assertEqual(visitor.callback(visitor.start(provider), provider), '/#identity=success')
            self.assertIn('Secure', str(visitor.last.get_all('Set-Cookie')))
            self.assertNotIn('__Host-viora_login', visitor.jar)
            visitor.request('users', status=403)
            me = visitor.request('identity/me')
            self.assertEqual(me['email'], '')
            self.assertNotIn('key', json.dumps(me))
            self.assertTrue(next(p['linked'] for p in me['providers'] if p['id'] == provider))
            self.assertEqual(self.admin.callback(self.admin.start(provider, 'link'), provider), '/#identity=conflict')
            self.viewer.request('identity/unlink', dict(provider=provider, password='xx'), status=403)
            self.viewer.request('identity/unlink', dict(provider=provider, password=PASSWORD))
            visitor.request('identity/me', status=401)
            self.assertEqual(visitor.callback(visitor.start(provider), provider), '/#identity=unknown')
            self.assertEqual(self.app.user_rec('user')['perms'], {'camera1': ['view']})

    def test_browser_and_state_binding(self):
        visitor, other = Browser(self.port), Browser(self.port)
        state = visitor.start()
        self.assertEqual(other.callback(state), '/#identity=expired')
        self.assertEqual(visitor.callback(state, 'telegram'), '/#identity=expired')
        self.assertEqual(visitor.callback('wrong'), '/#identity=expired')
        self.assertEqual(visitor.callback(state, host='other.example.org'), '/#identity=expired')
        self.assertEqual(visitor.callback(state, secure=False), '/#identity=expired')
        self.assertEqual(visitor.request('identity/callback/google?state=' + state + '&state=' + state +
                                         '&code=xx', status=303), '/#identity=expired')
        self.exchange.assert_not_called()
        saved = dict(visitor.jar)
        self.assertEqual(visitor.callback(state), '/#identity=unknown')
        visitor.jar = saved
        self.assertEqual(visitor.callback(state), '/#identity=expired')
        self.assertEqual(self.exchange.call_count, 1)
        state = visitor.start()
        self.assertEqual(visitor.request('identity/callback/google?state=' + state +
                                         '&error=access_denied', status=303), '/#identity=cancelled')
        self.exchange.side_effect = sso_providers.ProviderError('private detail')
        self.assertEqual(visitor.callback(visitor.start()), '/#identity=failed')
        state = visitor.start()
        with patch.object(identity, 'now', return_value=time.monotonic() + 310):
            self.assertEqual(visitor.callback(state), '/#identity=expired')
        state = visitor.start()
        self.admin.request('identity/config', self.spec)
        self.assertEqual(visitor.callback(state), '/#identity=expired')

    def test_password_sign_in_and_logout_cancel_outstanding_flows(self):
        for action in ('login', 'logout'):
            guest = Browser(self.port)
            state = guest.start()
            old_cookie = dict(guest.jar)
            if action == 'login':
                guest.login('user')
            else:
                guest.request('logout', {})
            self.assertNotIn('__Host-viora_login', guest.jar)
            guest.jar = old_cookie
            self.assertEqual(guest.callback(state), '/#identity=expired')
        self.exchange.assert_not_called()

    def test_trusted_proxy_and_account_limits(self):
        guest = Browser(self.port)
        for _ in range(6):
            guest.login('user', 'wrong', status=401, address='192.0.2.1')
        guest.login('user', status=429, address='192.0.2.2')
        guest.login('admin', status=429, address='192.0.2.1')
        guest.login('admin', address='192.0.2.2')
        with patch.dict('os.environ', RR_TRUSTED_PROXIES='192.0.2.50'):
            self.assertEqual(guest.request('identity/options', address='192.0.2.2')['providers'], [])
            self.assertFalse(guest.request('identity/config')['secure'])

    def test_link_must_keep_session(self):
        state = self.viewer.start('yandex', 'link')
        self.viewer.request('logout', {})
        self.assertEqual(self.viewer.callback(state, 'yandex'), '/#identity=expired')
        self.assertFalse(self.app.user_rec('user').get('identities'))
        before = copy.deepcopy(self.admin.jar)
        self.admin.request('users/user', {}, method='DELETE')
        self.admin.request('users', dict(name='user', password=PASSWORD))
        self.viewer.login('user')
        old = copy.deepcopy(self.viewer.jar)
        self.admin.request('users/user', {}, method='DELETE')
        self.admin.request('users', dict(name='user', password=PASSWORD))
        self.viewer.jar = old
        self.viewer.request('identity/me', status=401)
        self.assertEqual(self.admin.jar, before)

    def test_review_is_explicit_session_bound_and_cancellable(self):
        other = Browser(self.port)
        other.login('user')
        self.assertNotEqual(other.jar[server.COOKIE], self.viewer.jar[server.COOKIE])
        self.assertEqual(self.viewer.callback(self.viewer.start(intent='link')), '/#identity=review')
        review = dict(approve=True, attempt=self.viewer.pending('review'))
        self.assertFalse(self.app.user_rec('user').get('identities'))
        other.jar['__Host-viora_login'] = self.viewer.jar['__Host-viora_login']
        other.request('identity/pending/review', status=403)
        other.request('identity/review', review, status=403)
        self.viewer.request('identity/review', dict(review, approve='true'), status=400)
        self.viewer.request('identity/review', dict(approve=True), status=403)
        self.viewer.request('identity/cancel/review', review)
        self.viewer.request('identity/review', review, status=403)
        self.assertFalse(self.app.user_rec('user').get('identities'))
        self.assertEqual(self.viewer.callback(self.viewer.start(intent='link'), code='different'), '/#identity=review')
        self.viewer.request('identity/review', review, status=403)
        review['attempt'] = self.viewer.pending('review')
        self.viewer.request('identity/review', review)
        self.viewer.request('identity/review', review, status=403)
        other.request('identity/me', status=401)

    def test_end_other_sessions_and_change_password_with_factor(self):
        other = Browser(self.port)
        other.login('user')
        rec = self.app.user_rec('user')
        codes, hashed = mfa.recovery_new()
        rec['mfa'] = dict(secret=mfa.secret_new(), recovery=hashed)
        self.assertTrue(self.viewer.request('identity/end-sessions', dict(password=PASSWORD))['needCode'])
        other.request('identity/me')
        self.viewer.request('identity/end-sessions', dict(password=PASSWORD, code=codes[0]))
        self.viewer.request('identity/me')
        other.request('identity/me', status=401)
        self.admin.request('identity/me')
        body = dict(old=PASSWORD, password='updated-local-password')
        self.assertTrue(self.viewer.request('password', body)['needCode'])
        self.viewer.request('password', dict(body, code=codes[0]), status=403)
        self.assertTrue(auth.check_password(PASSWORD, rec['auth']))
        self.viewer.request('password', dict(body, code=codes[1]))
        self.assertTrue(auth.check_password(body['password'], rec['auth']))
        self.viewer.request('identity/me')
        self.assertTrue(other.login('user', body['password'])['needCode'])

    def test_previous_version_sessions_survive_upgrade(self):
        rec = self.app.user_rec('user')
        body = f"{int(time.time()) + 600}.{self.cfg.data['epoch']}.{auth._b64('user')}.{rec['epoch']}"
        old = base64.urlsafe_b64encode(f'{body}.{auth._sig(self.cfg, body)}'.encode()).decode()
        self.viewer.jar[server.COOKIE] = old
        self.viewer.request('identity/me')
        self.admin.request('users/user', dict(password='different password'), method='PUT')
        self.viewer.request('identity/me', status=401)

    def test_invitation_flow_and_approval(self):
        guest = Browser(self.port)
        link = self.admin.request('invitations', {})['token']
        self.assertEqual(guest.callback(guest.start('google', 'invite', invite=link)), '/#identity=enroll')
        attempt = guest.pending('enroll')
        guest.request('identity/enroll', dict(name='admin', password=PASSWORD, attempt=attempt), status=400)
        guest.request('identity/enroll', dict(name='newuser', password=PASSWORD, role='admin', attempt=attempt))
        guest.request('identity/enroll', dict(name='another', password=PASSWORD), status=403)
        guest.request('invitations/register', dict(name='second', password=PASSWORD, token=link), status=400)
        self.assertEqual(guest.callback(guest.start()), '/#identity=pending')
        guest.request('identity/me', status=401)
        pending = self.admin.request('invitations')['pending']
        self.assertEqual(len(pending), 1)
        self.assertNotIn('identities', pending[0])
        self.admin.request('invitations/pending/' + pending[0]['id'],
                           dict(action='approve', role='viewer', perms={'*': ['view']}))
        self.assertEqual(guest.callback(guest.start()), '/#identity=success')
        guest.request('users', status=403)
        self.assertEqual(self.app.user_rec('newuser')['perms'], {'*': ['view']})
        guest.request('logout', {})
        guest.login('newuser')

    def test_invite_revoked_before_submit(self):
        guest = Browser(self.port)
        link = self.admin.request('invitations', {})['token']
        self.assertEqual(guest.callback(guest.start('telegram', 'invite', invite=link), 'telegram'),
                         '/#identity=enroll')
        link_id = self.admin.request('invitations')['links'][0]['id']
        self.admin.request('invitations/' + link_id, {}, method='DELETE')
        guest.request('identity/enroll', dict(name='late', password=PASSWORD, attempt=guest.pending('enroll')), status=400)
        self.assertFalse(self.app.user_rec('late'))

    def test_factor_cannot_be_bypassed(self):
        rec = self.app.user_rec('user')
        plain, hashes = mfa.recovery_new()
        rec['mfa'] = dict(secret=mfa.secret_new(), recovery=hashes)
        body = dict(intent='link', provider='google', password=PASSWORD)
        self.assertTrue(self.viewer.request('identity/start', body)['needCode'])
        self.viewer.request('identity/start', dict(body, code='no'), status=403)
        self.assertEqual(self.viewer.callback(self.viewer.start('google', 'link', code=plain[0])),
                         '/#identity=review')
        self.viewer.request('identity/review', dict(approve=True, attempt=self.viewer.pending('review')))
        guest = Browser(self.port)
        self.assertEqual(guest.callback(guest.start()), '/#identity=factor')
        attempt = guest.pending('factor')
        visitor = Browser(self.port)
        visitor.request('identity/finish', dict(code=plain[1], attempt=attempt), status=403)
        guest.request('identity/me', status=401)
        guest.request('identity/finish', dict(code=plain[0], attempt=attempt), status=403)
        guest.request('identity/finish', dict(code=plain[1], attempt=attempt))
        guest.request('identity/me')
        guest.request('identity/finish', dict(code=plain[1]), status=403)
        guest.request('logout', {})
        self.assertEqual(guest.callback(guest.start()), '/#identity=factor')
        self.admin.request('users/user', dict(password='different password'), method='PUT')
        guest.request('identity/finish', dict(code=plain[2], attempt=guest.pending('factor')), status=403)
        guest.request('identity/me', status=401)

    def test_private_mail_and_recovery(self):
        self.verify_mail(self.viewer, BOX.upper())
        self.admin.request('identity/email/start', dict(email=BOX, password=PASSWORD), status=409)
        guest = Browser(self.port)
        guest.login(BOX.upper())
        self.assertNotIn(BOX.encode(), backup.export(self.cfg, True))
        self.assertNotIn(BOX, json.dumps(self.admin.request('users')))
        rec = self.app.user_rec('user')
        plain, hashes = mfa.recovery_new()
        rec['mfa'] = dict(secret=mfa.secret_new(), recovery=hashes)
        self.sent.reset_mock()
        anonymous = Browser(self.port)
        neutral = anonymous.request('identity/recover', dict(email='unknown@example.org'))
        self.sent.assert_not_called()
        self.assertEqual(anonymous.request('identity/recover', dict(email=BOX)), neutral)
        self.assertEqual(self.sent.call_args.args[1], BOX)
        self.assertIn('Логин Viora: user', self.sent.call_args.args[3])
        code = self.code()
        anonymous.request('identity/reset', dict(email=BOX, code='invalid', password='other password'), status=400)
        anonymous.request('identity/reset', dict(email=BOX, code=code, password='other password'))
        anonymous.request('identity/reset', dict(email=BOX, code=code, password='other password'), status=400)
        guest.request('identity/me', status=401)
        self.viewer.request('identity/me', status=401)
        self.admin.request('identity/me')
        self.assertTrue(guest.login('user', 'other password')['needCode'])
        guest.request('identity/me', status=401)
        guest.request('login', dict(name=BOX, password='other password', code=plain[0]))
        guest.request('identity/email/remove', dict(password='other password', code=plain[1]))
        guest.request('logout', {})
        guest.login(BOX, 'other password', status=401)

    def test_code_expires_is_limited_and_is_not_forwarded(self):
        self.viewer.request('identity/email/start', dict(email=BOX, password=PASSWORD))
        code = self.code()
        self.admin.request('identity/email/confirm', dict(code=code), status=400)
        for _ in range(5):
            self.viewer.request('identity/email/confirm', dict(code='invalid'), status=400)
        self.viewer.request('identity/email/confirm', dict(code=code), status=400)
        self.viewer.request('identity/email/start', dict(email=BOX, password=PASSWORD))
        code = self.code()
        with patch.object(identity, 'now', return_value=time.monotonic() + 610):
            self.viewer.request('identity/email/confirm', dict(code=code), status=400)
        transport = identity_mail.transport(self.cfg)
        with patch('smtplib.SMTP_SSL') as smtp:
            identity_mail.deliver(transport, BOX, 'subject', 'test')
            smtp.return_value.send_message.assert_called_once()
            self.assertEqual(smtp.return_value.send_message.call_args.kwargs['to_addrs'], [BOX])
            self.assertTrue(smtp.call_args.kwargs['context'].check_hostname)
        with patch('smtplib.SMTP') as smtp:
            smtp.return_value.starttls.side_effect = OSError()
            with self.assertRaises(OSError):
                identity_mail.deliver(dict(transport, secure=False, user='sender'), BOX, 'subject', 'test')
            smtp.return_value.login.assert_not_called()
            smtp.return_value.send_message.assert_not_called()
        self.cfg.data['settings']['email']['host'] = 'different.example.org'
        self.assertFalse(self.viewer.request('identity/options')['mail'])
        self.viewer.request('identity/recover', dict(email=BOX), status=403)


if __name__ == '__main__':
    unittest.main(verbosity=2)
