"""Offline OAuth tests with ephemeral signing keys."""
import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import sso_providers as sso

VERIFIER = 'v' * 48
REDIRECT = 'https://example.org/callback'


def encode(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


def exchange(provider):
    return sso.exchange(provider, '123', 'secret', REDIRECT, 'code', VERIFIER, 'nonce')


class Providers(unittest.TestCase):
    def setUp(self):
        network = patch.object(sso.http.client, 'HTTPSConnection')
        self.conn = network.start()
        self.addCleanup(network.stop)

    def test_authorization(self):
        for provider in sso.PROVIDERS:
            url = sso.authorization_url(provider, '123', REDIRECT, 'state', VERIFIER, 'nonce')
            params = parse_qs(urlsplit(url).query)
            self.assertEqual(params['state'], ['state'])
            self.assertEqual(params['code_challenge_method'], ['S256'])
            self.assertEqual(params['code_challenge'], [sso._challenge(VERIFIER)])
            self.assertNotIn(VERIFIER, url)
            self.assertNotIn('client_secret', params)
            self.assertEqual(params['scope'], ['login:info' if provider == 'yandex' else 'openid'])
            url = sso.authorization_url(provider, '123', REDIRECT, 'state', VERIFIER, 'nonce', identify=True)
            profile = parse_qs(urlsplit(url).query)
            self.assertEqual(profile['scope'], [{'google': 'openid email', 'telegram': 'openid profile',
                                                  'yandex': 'login:info'}[provider]])
            if provider == 'google':
                self.assertEqual(profile['prompt'], ['select_account'])
            if provider == 'yandex':
                self.assertEqual(profile['force_confirm'], ['yes'])
        with self.assertRaises(sso.ProviderError):
            sso.authorization_url('other', '123', REDIRECT, 's', VERIFIER, 'n')

    def test_transport(self):
        response = self.conn.return_value.getresponse.return_value.__enter__.return_value
        for status, raw in [(302, b'{}'), (200, b' ' * 131073), (200, b'{"a":1,"a":2}')]:
            response.status = status
            response.read.return_value = raw
            with self.assertRaises(sso.ProviderError):
                exchange('yandex')
        self.assertEqual(self.conn.call_count, 3)

    def test_yandex(self):
        with patch.object(sso, '_request', side_effect=[
                {'access_token': 'token'}, {'id': '001', 'login': 'example'}]) as request:
            self.assertEqual(exchange('yandex'), {'sub': '001', 'label': 'example'})
            request.assert_called_with('https://login.yandex.ru/info', authorization='OAuth token')

    def test_signed_tokens(self):
        with tempfile.TemporaryDirectory() as directory:
            key = str(Path(directory) / 'key')
            subprocess.run(['openssl', 'genrsa', '-out', key, '2048'], check=True,
                           stderr=subprocess.DEVNULL)
            line = subprocess.check_output(['openssl', 'rsa', '-in', key, '-noout', '-modulus'])
            modulus = bytes.fromhex(line.decode().strip().split('=')[1])
            jwks = {'keys': [dict(kid='1', kty='RSA', n=encode(modulus), e='AQAB')]}
            now = int(time.time())
            claims = dict(iss='https://accounts.google.com', sub='001', aud='123',
                          exp=now + 300, iat=now, nonce='nonce')

            def login(provider, data, corrupt=False):
                header = encode(b'{"kid":"1","alg":"RS256"}')
                message = header + '.' + encode(json.dumps(data).encode())
                signature = subprocess.check_output(['openssl', 'dgst', '-sha256', '-sign', key],
                                                    input=message.encode())
                if corrupt:
                    signature = bytes([signature[0] ^ 1]) + signature[1:]
                with patch.object(sso, '_request', side_effect=[
                        {'id_token': message + '.' + encode(signature)}, jwks]):
                    return exchange(provider)

            self.assertEqual(login('google', claims)['sub'], '001')
            self.assertEqual(login('google', dict(claims, email='a@example.org'))['label'], '')
            self.assertEqual(login('google', dict(claims, email='a@example.org', email_verified=True))['label'],
                             'a@example.org')
            with self.assertRaises(sso.ProviderError):
                login('google', claims, True)
            for change in [dict(iss='other'), dict(aud=['123', 'other']), dict(azp='other'),
                           dict(exp=now), dict(iat=now + 90), dict(sub=''), dict(nonce='other')]:
                with self.assertRaises(sso.ProviderError):
                    login('google', dict(claims, **change))
            del claims['nonce']
            with self.assertRaises(sso.ProviderError):
                login('google', claims)
            claims['iss'] = 'https://oauth.telegram.org'
            self.assertEqual(login('telegram', claims)['sub'], '001')
            with self.assertRaises(sso.ProviderError):
                login('telegram', dict(claims, nonce='other'))


if __name__ == '__main__':
    unittest.main()
