"""Per-user authenticator codes and one-time recovery codes."""
import base64
import hashlib
import hmac
import re
import secrets
import struct
import time
import urllib.parse


def secret_new():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip('=')


def code_at(secret, step):
    key = base64.b32decode(secret + '=' * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack('>Q', step), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return '%06d' % ((struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7fffffff) % 1000000)


def match_step(secret, code, last=-1, now=None):
    code = re.sub(r'\s', '', str(code or ''))
    if not re.fullmatch(r'[0-9]{6}', code):
        return None
    step = int((time.time() if now is None else now) // 30)
    for candidate in (step, step - 1, step + 1):
        if candidate >= 0 and candidate > last and hmac.compare_digest(code_at(secret, candidate), code):
            return candidate
    return None


def recovery_new():
    plain = [secrets.token_hex(8) for _ in range(8)]
    return plain, [recovery_hash(code) for code in plain]


def recovery_hash(code):
    normalized = re.sub(r'[\s-]', '', str(code or '').lower())
    return hashlib.sha256(normalized.encode('utf-8')).hexdigest()


def verify(record, code, allow_recovery=True):
    """Caller holds the configuration lock and saves only on success."""
    if not isinstance(record, dict) or not record.get('secret'):
        return False
    step = match_step(record['secret'], code, record.get('last', -1))
    if step is not None:
        record['last'] = step
        return True
    if allow_recovery:
        digest = recovery_hash(code)
        hashes = record.get('recovery') or []
        for i, saved in enumerate(hashes):
            if hmac.compare_digest(saved, digest):
                del hashes[i]
                return True
    return False


def uri(secret, name):
    account = urllib.parse.quote('Rack Rec:' + name, safe='')
    return 'otpauth://totp/' + account + '?secret=' + secret + '&issuer=Rack%20Rec&digits=6&period=30'
