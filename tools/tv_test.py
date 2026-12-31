"""Temporary, restricted and single-use TV sessions."""
from concurrent.futures import ThreadPoolExecutor
import secrets
from srvtest import TestServer


def check(text, ok):
    assert ok, text
    print('ok', text)


with TestServer() as s:
    user = {'name':'tvroom','password':secrets.token_urlsafe(18),'role':'viewer','perms':{}}
    assert s.call('POST','/api/users',user)[0]==200
    def issue():
        status, r = s.call('POST','/api/tv/code',{'name':user['name']})
        assert status==200 and r['expiresIn']==120
        return r['code']
    def pair(code):
        return s.call('POST','/api/tv/pair',{'code':code},anon=True)[0]
    check('admin cannot be paired', s.call('POST','/api/tv/code',{'name':'admin'})[0]==400)
    check('issuing requires admin', s.call('POST','/api/tv/code',{'name':'tvroom'},anon=True)[0]==401)
    a=issue()
    s.call('DELETE','/api/tv/code')
    check('cancelled', pair(a)==401)
    b=issue()
    s.call('PUT','/api/users/tvroom',{'password':secrets.token_urlsafe(18)})
    check('stale code on password change',pair(b)==401)
    c=issue()
    with ThreadPoolExecutor(2) as pool:
        check('exactly one client can redeem',sorted(pool.map(pair,[c,c]))==[200,401])
    d=issue()
    check('device gets viewer privileges',s.call('POST','/api/tv/pair',{'code':d})[0]==200 and
          s.call('GET','/api/state')[1]['user']['role']=='viewer' and s.call('GET','/api/users')[0]==403)
    check('viewer cannot issue',s.call('POST','/api/tv/code',{'name':'tvroom'})[0]==403)
