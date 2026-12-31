"""Fixed OAuth/OIDC endpoints. The caller owns single-use state and browser binding."""
import base64
import hashlib
import http.client
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit

PROVIDERS = ('google', 'yandex', 'telegram')
_AUTH = {
    'google': 'https://accounts.google.com/o/oauth2/v2/auth',
    'yandex': 'https://oauth.yandex.ru/authorize',
    'telegram': 'https://oauth.telegram.org/auth',
}
_TOKEN = {
    'google': 'https://oauth2.googleapis.com/token',
    'yandex': 'https://oauth.yandex.ru/token',
    'telegram': 'https://oauth.telegram.org/token',
}
_JWKS = {
    'google': 'https://www.googleapis.com/oauth2/v3/certs',
    'telegram': 'https://oauth.telegram.org/.well-known/jwks.json',
}
_ISSUERS = {
    'google': ('accounts.google.com', 'https://accounts.google.com'),
    'telegram': ('https://oauth.telegram.org',),
}


class ProviderError(Exception):
    """Safe for callers to report without upstream data."""


def _require(condition):
    if not condition:
        raise ProviderError('Invalid provider response')


def _challenge(verifier):
    _require(re.fullmatch(r'[A-Za-z0-9._~-]{43,128}', verifier))
    digest = hashlib.sha256(verifier.encode('ascii')).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b'=').decode()


def authorization_url(provider, client_id, redirect_uri, state, verifier, nonce, *, identify=False):
    _require(provider in PROVIDERS and client_id and state)
    params = dict(client_id=client_id, redirect_uri=redirect_uri, response_type='code',
                  state=state, code_challenge=_challenge(verifier), code_challenge_method='S256',
                  scope='login:info' if provider == 'yandex' else 'openid')
    if provider != 'yandex':
        _require(nonce)
        params['nonce'] = nonce
    # Request a display label only when the user is about to bind a new account.
    if identify:
        if provider == 'google':
            params.update(scope='openid email', prompt='select_account')
        elif provider == 'telegram':
            params['scope'] = 'openid profile'
        else:
            params['force_confirm'] = 'yes'
    return _AUTH[provider] + '?' + urlencode(params)


def _json(raw):
    def unique(pairs):
        obj = dict(pairs)
        _require(len(obj) == len(pairs))
        return obj

    obj = json.loads(raw.decode('utf-8'), object_pairs_hook=unique)
    _require(isinstance(obj, dict) and 'error' not in obj)
    return obj


def _request(url, form=None, authorization=None):
    # HTTPSConnection never follows redirects or inherits proxy credentials.
    parts = urlsplit(url)
    conn = http.client.HTTPSConnection(parts.hostname, timeout=6)
    headers = {'Accept': 'application/json'}
    if authorization:
        headers['Authorization'] = authorization
    body = None
    if form is not None:
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
        body = urlencode(form).encode('ascii')
    try:
        conn.request('POST' if body else 'GET', parts.path, body, headers)
        with conn.getresponse() as response:
            _require(response.status == 200)
            raw = response.read(131073)
            _require(len(raw) <= 131072)
            return _json(raw)
    finally:
        conn.close()


def _decode(value):
    _require(re.fullmatch(r'[A-Za-z0-9_-]+', value))
    return base64.urlsafe_b64decode(value + '=' * (-len(value) % 4))


def _der(tag, content):
    # ASN.1 framing for the RSA public key supplied as JWK integers.
    size = len(content)
    length = bytes([size]) if size < 128 else b'\x82' + size.to_bytes(2, 'big')
    if 128 <= size <= 255:
        length = bytes([0x81, size])
    return bytes([tag]) + length + content


def _verify(provider, header, message, signature):
    kid = header.get('kid')
    _require(header.get('alg') == 'RS256' and isinstance(kid, str) and kid and 'crit' not in header)
    keys = _request(_JWKS[provider])['keys']
    _require(isinstance(keys, list))
    matches = [key for key in keys if isinstance(key, dict) and key.get('kid') == kid]
    _require(len(matches) == 1)
    key = matches[0]
    _require(key.get('kty') == 'RSA' and key.get('alg', 'RS256') == 'RS256'
             and key.get('use', 'sig') == 'sig' and 'verify' in key.get('key_ops', ['verify']))
    modulus = _decode(key['n'])
    exponent = _decode(key['e'])
    _require(256 <= len(modulus) <= 1024 and modulus[0] >= 128 and exponent == b'\x01\x00\x01')
    _require(len(signature) == len(modulus))
    rsa = _der(0x30, _der(2, b'\0' + modulus) + _der(2, exponent))
    algorithm = bytes.fromhex('300d06092a864886f70d0101010500')
    public = _der(0x30, algorithm + _der(3, b'\0' + rsa))
    with tempfile.TemporaryDirectory() as directory:
        pub = Path(directory) / 'public.pem'
        sig = Path(directory) / 'signature'
        pub.write_bytes(b'-----BEGIN PUBLIC KEY-----\n' + base64.encodebytes(public)
                        + b'-----END PUBLIC KEY-----\n')
        sig.write_bytes(signature)
        result = subprocess.run(['openssl', 'dgst', '-sha256', '-verify', str(pub),
                                 '-signature', str(sig)], input=message, timeout=4,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        _require(result.returncode == 0)


def _identity(sub, label):
    _require(isinstance(sub, str) and re.fullmatch(r'[!-~]{1,255}', sub))
    return {'sub': sub, 'label': label[:120] if isinstance(label, str) else ''}


def _oidc(provider, token, client_id, nonce):
    header, payload, signature = token.split('.')
    _verify(provider, _json(_decode(header)), (header + '.' + payload).encode('ascii'),
            _decode(signature))
    claims = _json(_decode(payload))
    _require(claims['iss'] in _ISSUERS[provider])
    aud = claims['aud']
    _require(aud == client_id or aud == [client_id])
    _require(claims.get('azp', client_id) == client_id)
    now = time.time()
    issued, expires = claims['iat'], claims['exp']
    _require(type(issued) is int and type(expires) is int and issued < expires
             and now - 660 <= issued <= now + 60 and expires > now)
    if 'nbf' in claims:
        _require(type(claims['nbf']) is int and claims['nbf'] <= now + 60)
    # Telegram's manual code flow documents PKCE and state, but may omit nonce.
    if provider == 'google' or 'nonce' in claims:
        _require(claims['nonce'] == nonce)
    label = claims.get('preferred_username') or claims.get('name')
    if provider == 'google' and claims.get('email_verified') is True:
        label = claims.get('email') or label
    return _identity(claims['sub'], label)


def exchange(provider, client_id, client_secret, redirect_uri, code, verifier, nonce):
    try:
        _require(provider in PROVIDERS and client_id and client_secret and code and nonce)
        _challenge(verifier)
        form = dict(grant_type='authorization_code', client_id=client_id,
                    code=code, code_verifier=verifier)
        auth = None
        if provider != 'yandex':
            form['redirect_uri'] = redirect_uri
        if provider == 'telegram':
            auth = 'Basic ' + base64.b64encode(f'{client_id}:{client_secret}'.encode()).decode()
        else:
            form['client_secret'] = client_secret
        tokens = _request(_TOKEN[provider], form, auth)
        if provider == 'yandex':
            token = tokens['access_token']
            _require(re.fullmatch(r'[!-~]{1,8192}', token))
            info = _request('https://login.yandex.ru/info', authorization='OAuth ' + token)
            _require(info.get('client_id', client_id) == client_id)
            return _identity(info['id'], info.get('login'))
        return _oidc(provider, tokens['id_token'], client_id, nonce)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError,
            subprocess.SubprocessError, http.client.HTTPException):
        raise ProviderError('Provider authentication failed') from None
