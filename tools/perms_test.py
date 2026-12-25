"""Rights per camera (view / archive / manage) and dual authentication through the real server.
The rights of a camera win over the default for all cameras ('*'), old accounts keep working,
and a dangerous action asks for the password once more when the setting is on.
    python tools/perms_test.py"""
import http.cookiejar, json, os, sys, urllib.request
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from srvtest import TestServer  # noqa: E402

fails = []
ADMIN_PW = 'correct horse'


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


def session(s):
    """a second browser: own cookie jar and its own headers"""
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(method, path, body=None, headers=None):
        h = dict(headers or {})
        if body is not None:
            h['Content-Type'] = 'application/json'
        req = urllib.request.Request(s.base + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None, headers=h)
        try:
            r = op.open(req, timeout=30)
            d = r.read()
            try:
                return r.status, json.loads(d.decode() or '{}')
            except ValueError:
                return r.status, d
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read().decode() or '{}')
            except ValueError:
                return e.code, {}
    return call


with TestServer() as s:
    a = s.call('POST', '/api/cameras', {'name': 'Двор', 'url': 'demo://test', 'force': True})[1]['camera']['id']
    b = s.call('POST', '/api/cameras', {'name': 'Склад', 'url': 'demo://test', 'force': True})[1]['camera']['id']
    c = s.call('POST', '/api/cameras', {'name': 'Дом', 'url': 'rtsp://192.0.2.5:554/s', 'force': True})[1]['camera']['id']

    # --- a viewer with rights for two cameras only
    perms = {a: ['view'], b: ['view', 'archive', 'manage']}
    code, r = s.call('POST', '/api/users', {'name': 'vera', 'password': 'vera-pass-1', 'role': 'viewer', 'perms': perms})
    check('зритель создан с правами по камерам', code == 200 and r['user']['perms'] == perms, str(r))
    check('чужие id камер в правах отброшены',
          s.call('POST', '/api/users', {'name': 'u2', 'password': 'u2-pass-1', 'role': 'viewer',
                                         'perms': {'nosuch': ['view'], '*': ['view']}})[1]['user']['perms'] == {'*': ['view']})
    check('неверные права отклонены',
          s.call('POST', '/api/users', {'name': 'u3', 'password': 'u3-pass-1', 'role': 'viewer',
                                         'perms': ['view']})[0] == 400)

    v = session(s)
    check('вход зрителя', v('POST', '/api/login', {'name': 'vera', 'password': 'vera-pass-1'})[0] == 200)
    st = v('GET', '/api/state')[1]
    rights = {x['id']: x.get('rights') for x in st['cameras']}
    check('видны только камеры с правом смотреть', sorted(rights) == sorted([a, b]), str(rights))
    check('права камеры в ответе состояния', rights.get(a) == ['view'] and rights.get(b) == ['archive', 'manage', 'view'], str(rights))
    check('права пользователя в ответе состояния', st['user'].get('rights') == ['archive', 'manage', 'view'], str(st['user']))

    # --- the archive needs the right "archive"
    check('архив без права — 403', v('GET', f'/api/archive/{a}')[0] == 403)
    check('архив с правом — 200', v('GET', f'/api/archive/{b}')[0] == 200)
    check('запись без права — 403', v('GET', f'/rec/{a}/2026-01-01/00-00-00.mp4')[0] == 403)
    check('запись с правом — не 403', v('GET', f'/rec/{b}/2026-01-01/00-00-00.mp4')[0] != 403)

    # --- managing needs the right "manage"
    check('поворот без права — 403', v('POST', f'/api/cameras/{a}/ptz', {'op': 'move'})[0] == 403)
    check('поворот с правом — не 403', v('POST', f'/api/cameras/{b}/ptz', {'op': 'move'})[0] != 403)
    check('снимок без права — 404', v('POST', f'/api/cameras/{a}/snapshot')[0] == 404)
    check('снимок с правом — не 404', v('POST', f'/api/cameras/{b}/snapshot')[0] != 404)
    check('камера без прав вовсе — 403', v('GET', f'/api/cameras/{c}/snapshot.jpg')[0] == 403)

    # --- the default for all cameras
    s.call('PUT', '/api/users/vera', {'perms': {'*': ['view']}})
    st = v('GET', '/api/state')[1]
    check('«все камеры» по умолчанию — видны все', len(st['cameras']) == 3, str(len(st['cameras'])))
    check('«все камеры» по умолчанию — архива нет ни у одной',
          v('GET', f'/api/archive/{a}')[0] == 403 and v('GET', f'/api/archive/{c}')[0] == 403)

    # --- the rights of a camera win over the default
    s.call('PUT', '/api/users/vera', {'perms': {'*': ['view', 'archive'], a: ['view']}})
    check('право камеры важнее умолчания: архив запрещён',
          v('GET', f'/api/archive/{a}')[0] == 403)
    check('право камеры важнее умолчания: у другой камеры архив есть',
          v('GET', f'/api/archive/{c}')[0] == 200)
    st = v('GET', '/api/state')[1]
    rights = {x['id']: x.get('rights') for x in st['cameras']}
    check('в состоянии видно разные права', rights.get(a) == ['view'] and rights.get(c) == ['archive', 'view'], str(rights))

    # Explicit revocations must not be interpreted as legacy unrestricted accounts.
    s.call('PUT', '/api/users/vera', {'perms': {'*': ['view'], a: []}})
    visible = {x['id'] for x in v('GET', '/api/state')[1]['cameras']}
    check('исключение одной камеры из общего доступа', visible == {b, c})
    for label, perms in [('все права сняты', {}), ('пустой список прав', {'*': []}),
                         ('удалённая камера', {'unknown': ['view']})]:
        code, result = s.call('PUT', '/api/users/vera', {'perms': perms})
        check(label, code == 200 and v('GET', '/api/state')[1]['cameras'] == [])
    check('ошибка смены пароля отменяет всю правку',
          s.call('PUT', '/api/users/vera', {'role': 'admin', 'password': 'short'})[0] == 400
          and v('GET', '/api/state')[1]['user']['role'] == 'viewer')
    new_name = 'Наблюдатель'
    code, result = s.call('POST', '/api/users', {'name': new_name, 'role': 'viewer',
                                               'password': 'viewer-example', 'perms': {}})
    check('новый зритель без разрешений', code == 200 and result['user']['perms'] == {})
    check('редактирование длинного имени на кириллице',
          s.call('PUT', '/api/users/' + quote(new_name), {'perms': {a: ['view']}})[0] == 200)
    check('удаление тестового пользователя с кириллическим именем',
          s.call('DELETE', '/api/users/' + quote(new_name))[0] == 200)

    # --- an old account (a list of cameras without rights) keeps working
    s.call('POST', '/api/users', {'name': 'old', 'password': 'old-pass-1', 'role': 'viewer', 'cams': [a]})
    o = session(s)
    o('POST', '/api/login', {'name': 'old', 'password': 'old-pass-1'})
    check('старый аккаунт: камера и её архив доступны',
          [x['id'] for x in o('GET', '/api/state')[1]['cameras']] == [a] and o('GET', f'/api/archive/{a}')[0] == 200)
    check('старый аккаунт: управлять нельзя', o('POST', f'/api/cameras/{a}/ptz', {'op': 'move'})[0] == 403)
    check('старый аккаунт: чужая камера — 403', o('GET', f'/api/archive/{c}')[0] == 403)

    # --- dual authentication
    check('настройка включилась', s.call('PUT', '/api/settings', {'dualAuth': True})[0] == 200
          and s.call('GET', '/api/state')[1]['settings'].get('dualAuth') is True)
    code, r = s.call('DELETE', f'/api/cameras/{c}')
    check('удаление камеры без пароля — 403 с запросом пароля', code == 403 and r.get('needPassword') is True, str(r))
    check('удаление камеры с неверным паролем — 403', s.call('DELETE', f'/api/cameras/{c}', headers={'X-RR-Confirm': 'wrong'})[0] == 403)
    check('удаление камеры с паролем — 200', s.call('DELETE', f'/api/cameras/{c}', headers={'X-RR-Confirm': ADMIN_PW})[0] == 200)
    code, r = s.call('DELETE', '/api/users/old')
    check('удаление пользователя без пароля — 403 с запросом пароля', code == 403 and r.get('needPassword') is True, str(r))
    check('удаление пользователя с паролем — 200', s.call('DELETE', '/api/users/old', headers={'X-RR-Confirm': ADMIN_PW})[0] == 200)
    s.call('PUT', '/api/settings', {'dualAuth': False})
    check('с выключенной настройкой пароль не спрашивается', s.call('DELETE', f'/api/cameras/{b}')[0] == 200)

print('\nВСЁ OK' if not fails else f'\nПРОВАЛЕНО: {len(fails)}: ' + '; '.join(fails))
sys.exit(1 if fails else 0)
