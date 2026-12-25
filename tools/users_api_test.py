"""Users and roles through the real server: admin / viewer, cameras per viewer, sessions end on password change and deletion,
an old one-password install keeps working.    python tools/users_api_test.py"""
import http.cookiejar, json, os, sys, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from srvtest import TestServer  # noqa: E402

fails = []


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


def session(s):
    """a second browser: own cookie jar"""
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(method, path, body=None):
        req = urllib.request.Request(s.base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={'Content-Type': 'application/json'} if body is not None else {})
        try:
            r = op.open(req, timeout=30)
            d = r.read()
            try:
                return r.status, json.loads(d.decode() or '{}')
            except ValueError:
                return r.status, d
        except urllib.error.HTTPError as e:
            return e.code, {}
    return call


with TestServer() as s:
    st = s.call('GET', '/api/state')[1]
    check('первый вход — администратор admin', st['user'].get('name') == 'admin' and st['user'].get('role') == 'admin', str(st.get('user')))
    check('у администратора все права', st['user'].get('rights') == ['archive', 'manage', 'view'], str(st.get('user')))
    a = s.call('POST', '/api/cameras', {'name': 'Двор', 'url': 'demo://test', 'force': True})[1]['camera']['id']
    b = s.call('POST', '/api/cameras', {'name': 'Склад', 'url': 'rtsp://192.0.2.5:554/s', 'force': True})[1]['camera']['id']
    check('короткий пароль пользователя отклонён', s.call('POST', '/api/users', {'name': 'vera', 'password': '123', 'role': 'viewer'})[0] == 400)
    c, r = s.call('POST', '/api/users', {'name': 'vera', 'password': 'vera-pass-1', 'role': 'viewer', 'cams': [a, 'nosuch']})
    check('зритель создан, чужие id камер отброшены', c == 200 and r['user']['cams'] == [a], str(r))
    check('дубль имени отклонён', s.call('POST', '/api/users', {'name': 'VERA', 'password': 'another-1', 'role': 'viewer'})[0] == 400)
    us = s.call('GET', '/api/users')[1]['users']
    check('в списке пользователей нет хэшей', 'auth' not in json.dumps(us) and len(us) == 2)

    v = session(s)
    check('вход зрителя по имени', v('POST', '/api/login', {'name': 'vera', 'password': 'vera-pass-1'})[0] == 200)
    check('неверное имя — 401', session(s)('POST', '/api/login', {'name': 'nobody', 'password': 'vera-pass-1'})[0] == 401)
    st = v('GET', '/api/state')[1]
    check('зритель видит только свою камеру', [c['id'] for c in st['cameras']] == [a] and st['user']['role'] == 'viewer')
    check('зрителю не передаются адреса и логины камер или настройки уведомлений',
          not set(st['cameras'][0]).intersection({'url', 'sub', 'user', 'hasPassword', 'transport', 'host'})
          and not set(st['settings']).intersection({'searchNets', 'telegram', 'notify'}))
    check('зритель: своя камера — снимок/архив доступны', v('GET', f'/api/archive/{a}')[0] == 200)
    check('зритель: чужая камера — 403', v('GET', f'/api/archive/{b}')[0] == 403 and v('GET', f'/api/cameras/{b}/snapshot.jpg')[0] == 403
          and v('POST', f'/api/cameras/{b}/live')[0] == 403)
    check('зритель: чужие записи — 403', v('GET', f'/rec/{b}/2026-01-01/00-00-00.mp4')[0] == 403)
    check('зритель не управляет камерами', v('POST', '/api/cameras', {'name': 'x', 'url': 'demo://test'})[0] == 403
          and v('PUT', f'/api/cameras/{a}', {'name': 'y'})[0] == 403 and v('DELETE', f'/api/cameras/{a}')[0] == 403)
    check('зритель не трогает пользователей и настройки', v('GET', '/api/users')[0] == 403 and v('PUT', '/api/settings', {'keepDays': 1})[0] == 403
          and v('GET', '/api/creds')[0] == 403 and v('POST', '/api/discover/start', {})[0] == 403 and v('GET', '/api/ext')[0] == 403)
    check('зритель: ссылка на чужую камеру — 403', v('POST', '/api/shares', {'cam': b, 'from': 1, 'to': 2})[0] == 403)
    check('зритель меняет свой пароль', v('POST', '/api/password', {'old': 'vera-pass-1', 'password': 'vera-pass-2'})[0] == 200)
    v2 = session(s)
    check('новый пароль работает', v2('POST', '/api/login', {'name': 'vera', 'password': 'vera-pass-2'})[0] == 200)
    s.call('PUT', '/api/users/vera', {'password': 'vera-pass-3'})
    check('смена пароля админом завершает сессии зрителя', v2('GET', '/api/state')[1].get('authed') is False)
    v3 = session(s)
    v3('POST', '/api/login', {'name': 'vera', 'password': 'vera-pass-3'})
    s.call('PUT', '/api/users/vera', {'cams': None})
    check('«все камеры» — зритель видит обе', len(v3('GET', '/api/state')[1]['cameras']) == 2)
    s.call('PUT', '/api/users/vera', {'role': 'admin'})
    check('повышение до админа действует сразу', v3('GET', '/api/users')[0] == 200)
    s.call('PUT', '/api/users/vera', {'role': 'viewer'})
    check('нельзя понизить/удалить последнего админа', s.call('PUT', '/api/users/admin', {'role': 'viewer'})[0] == 400
          and s.call('DELETE', '/api/users/admin')[0] == 400)
    s.call('DELETE', '/api/users/vera')
    check('удалённый пользователь сразу выходит', v3('GET', '/api/state')[1].get('authed') is False)

# an install from before 0.8: only cfg['auth'] — it must become «admin» with the same password
from rackrec import auth  # noqa: E402
old = {'auth': auth.hash_password('old-password-1'), 'secret': 'x' * 64, 'epoch': 1, 'cameras': [], 'settings': {}}
with TestServer(config=old) as s:
    check('старая установка: setup не нужен', s.call('GET', '/api/state')[1]['setupNeeded'] is False)
    check('старая установка: вход прежним паролем как admin', s.call('POST', '/api/login', {'password': 'old-password-1'})[0] == 200
          and s.call('GET', '/api/state')[1]['user']['role'] == 'admin')
print('\nВСЁ OK' if not fails else f'\nПРОВАЛЕНО: {len(fails)}: ' + '; '.join(fails))
sys.exit(1 if fails else 0)
