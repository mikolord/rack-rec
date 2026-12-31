"""Remote permissions, stale edits and revocation across two isolated installations."""
import secrets
import time
from concurrent.futures import ThreadPoolExecutor

from hub_fixture import TestServer, add_camera, check, edit, eventually, installation, join
from hub_test import viewer
from rackrec import mfa


def check_response(hub, path, body):
    status, _ = hub.call('POST', '/api/' + path, body, headers={'Origin': hub.base})
    return status


def main():
    with installation() as hub, TestServer(env={'SSL_CERT_FILE': hub.gateway.ca}, password='only on recorder') as site:
        cid = add_camera(site, 'Двор')
        sid = join(hub, site, 'Офис')
        root = 'hub/sites/' + sid
        path = root + '/admin'
        check(hub, path, status=403)
        assert not check(site, 'hub/config')['connection']['manage']
        edit(site, 'scope', cameras=[cid], archive=False, manage=True, status=400)
        edit(site, 'scope', cameras=None, archive=False, manage=True)
        eventually(lambda: check(hub, root).get('manage'))
        user = dict(name='guest', password=secrets.token_urlsafe(14), role='viewer', cams=[])
        check(hub, 'users', user)
        edit(hub, 'update', id=sid, name='Офис', grants=[dict(name='guest', cameras=None, archive=True)])
        guest = viewer(hub, user['name'], user['password'])
        assert not check(guest, root).get('manage')
        check(guest, path, status=403)
        check(hub, path, auth=False, status=401)
        row = check(hub, path)
        assert row['total'] == 1 and row['version'] and row['disk']['total'] > 0
        body = dict(password=hub.password, revision=row['revision'], settings=dict(keepDays=31, notifyMotion=True,
                                                                                notifyObject=False, sensitivity=7))
        check(guest, path, body, status=403)
        check(hub, path, body, headers={'Origin': 'https://other.invalid'}, status=403)
        check(hub, path, dict(body, password='wrong'), status=403)
        for settings in ({'url': 'https://other.invalid'}, {'sensitivity': True}, {'notifyMotion': 1},
                         {'keepDays': 0}, {'eventDays': 366}, {'keepDays': 1, 'sensitivity': 5}):
            check(hub, path, dict(body, settings=settings), status=400)
        assert check(hub, path)['revision'] == row['revision']
        saved = check(hub, path, body)
        assert saved['revision'] != row['revision']
        assert all(saved['settings'][k] == v for k, v in body['settings'].items())
        assert check(site, 'state')['settings']['keepDays'] == 31
        check(hub, path, body, status=409)
        edit(site, 'scope', cameras=None, archive=True, manage=False)
        eventually(lambda: not check(hub, root).get('manage'))
        check(hub, path, status=403)
        check(hub, path, dict(body, revision=saved['revision']), status=403)
        edit(site, 'scope', cameras=None, archive=True, manage=True)
        eventually(lambda: check(hub, root).get('manage'))
        check(hub, path, dict(body, revision=saved['revision']), status=409)
        current = check(hub, path)
        assert current['settings'] == saved['settings']
        setup = check(hub, 'mfa/start', {'password': hub.password})
        recovery = check(hub, 'mfa/confirm', {'code': mfa.code_at(setup['secret'], int(time.time() // 30))})['recovery']
        change = dict(body, revision=current['revision'], settings=dict(eventDays=45))
        assert check(hub, path, change)['needCode']
        assert check(hub, path)['revision'] == current['revision']

        def concurrent_edit(code):
            return check_response(hub, path, dict(change, code=code))

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(concurrent_edit, recovery[:2])) == [200, 409]
        assert check(hub, path)['settings']['eventDays'] == 45
        edit(site, 'disconnect')
        check(hub, path, status=403)
    print('ok Hub · управление объектом, права, проверка данных, ревизия и отзыв')


if __name__ == '__main__':
    main()
