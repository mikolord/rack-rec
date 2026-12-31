"""Real-server tests for authenticator and recovery login."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rackrec import mfa
from srvtest import TestServer


def check(name, condition):
    print(('ok   ' if condition else 'FAIL ') + name)
    if not condition:
        raise AssertionError(name)


# RFC 6238 SHA-1 test vector, truncated to six digits.
secret = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'
check('TOTP reference vector', mfa.code_at(secret, 1) == '287082')
check('TOTP replay rejected', mfa.match_step(secret, '287082', last=1, now=59) is None)

with TestServer() as s:
    status, initial = s.call('GET', '/api/mfa')
    check('initially disabled', status == 200 and initial['enabled'] is False)
    check('setup requires password', s.call('POST', '/api/mfa/start', {'password': 'bad'})[0] == 403)
    status, setup = s.call('POST', '/api/mfa/start', {'password': s.password})
    check('setup is private', status == 200 and bool(setup.get('secret')) and s.call('POST', '/api/mfa/start', {'password': s.password}, anon=True)[0] == 401)
    check('wrong code refused', s.call('POST', '/api/mfa/confirm', {'code': 'not-a-code'})[0] == 400)
    current = mfa.code_at(setup['secret'], int(__import__('time').time() // 30))
    import http.cookiejar
    jar = next(h.cookiejar for h in s.op.handlers if hasattr(h, 'cookiejar'))
    original_cookie = next(iter(jar)).value
    status, result = s.call('POST', '/api/mfa/confirm', {'code': current})
    check('old session revoked on enabling', s.call('GET', '/api/state', anon=True, headers={'Cookie': 'rr_session=' + original_cookie})[1]['authed'] is False)
    check('setup confirms and returns recovery once', status == 200 and len(result.get('recovery', [])) == 8)
    recovery = result['recovery']
    state = s.call('GET', '/api/state')[1]
    check('state hides secrets', setup['secret'] not in str(state) and recovery[0] not in str(state))
    s.call('POST', '/api/logout')
    check('used TOTP cannot be replayed', s.call('POST', '/api/login', {'name': 'admin', 'codeOnly': True, 'code': current})[0] == 401)
    status, result = s.call('POST', '/api/login', {'name': 'admin', 'password': s.password})
    check('password alone has no session', status == 200 and result.get('needCode') and s.call('GET', '/api/state')[1]['authed'] is False)
    status, result = s.call('POST', '/api/login', {'name': 'admin', 'password': s.password, 'code': recovery[0]})
    check('password and recovery code', status == 200 and result.get('ok'))
    s.call('POST', '/api/logout')
    check('recovery code cannot be reused', s.call('POST', '/api/login', {'name': 'admin', 'codeOnly': True, 'code': recovery[0]})[0] == 401)
    check('another backup code with password grants access',
          s.call('POST', '/api/login', {'name': 'admin', 'password': s.password, 'code': recovery[1]})[1].get('ok'))
    check('remaining count', s.call('GET', '/api/mfa')[1]['remaining'] == 6)
    check('disabling requires both password and code', s.call('POST', '/api/mfa/disable', {'password': s.password, 'code': 'bad'})[0] == 403)
    check('disable with password and recovery', s.call('POST', '/api/mfa/disable', {'password': s.password, 'code': recovery[2]})[0] == 200)
    s.call('POST', '/api/logout')
    check('password works after disabling', s.call('POST', '/api/login', {'name': 'admin', 'password': s.password})[0] == 200)
with TestServer() as s:
    s.call('POST', '/api/mfa/start', {'password': s.password})
    setup = s.call('POST', '/api/mfa/start', {'password': s.password})[1]
    current = mfa.code_at(setup['secret'], int(__import__('time').time() // 30))
    recovery = s.call('POST', '/api/mfa/confirm', {'code': current})[1]['recovery']
    s.call('POST', '/api/logout')
    check('backup code alone never grants access', s.call('POST', '/api/login',
          {'name': 'admin', 'codeOnly': True, 'code': recovery[0]})[0] == 401)
    check('denied sign-in does not consume backup code', s.call('POST', '/api/login',
          {'name': 'admin', 'password': s.password, 'code': recovery[0]})[1].get('ok'))
    s.call('POST', '/api/logout')
    for _ in range(5):
        status, _ = s.call('POST', '/api/login', {'name': 'admin', 'codeOnly': True, 'code': 'bad'})
        check('bad code rejected', status == 401)
    check('code guessing is throttled', s.call('POST', '/api/login', {'name': 'admin', 'codeOnly': True, 'code': 'bad'})[0] == 429)
print('ВСЁ OK')
