"""Interactive setup from the recorder's own console, including behind CGNAT."""
import getpass
import http.client
from http.cookies import SimpleCookie
import json
import os
import sys


class LocalSession:
    """Only the running loopback Viora API authenticates and persists changes."""
    def __init__(self):
        self.port = int(os.environ.get('RR_PORT', '9996'))
        self.cookie = ''

    def call(self, endpoint, data=None):
        origin = 'http://127.0.0.1:' + str(self.port)
        headers = {'Origin': origin, 'Content-Type': 'application/json'}
        if self.cookie:
            headers['Cookie'] = self.cookie
        client = http.client.HTTPConnection('127.0.0.1', self.port, timeout=30)
        try:
            client.request('GET' if data is None else 'POST', '/api/' + endpoint,
                           None if data is None else json.dumps(data).encode(), headers)
            r = client.getresponse()
            raw = r.read(4 * 1024 * 1024 + 1)
            if r.status not in (200, 400, 401, 403, 404, 409, 429, 502, 503) or len(raw) > 4 * 1024 * 1024:
                raise RuntimeError('Проверь, что Viora запущена на этом сервере.')
            result = json.loads(raw)
            if r.status != 200:
                raise RuntimeError(str(result.get('error', 'Сервер отклонил запрос.'))[:180])
            for value in r.headers.get_all('Set-Cookie', []):
                parsed = SimpleCookie(value)
                if 'rr_session' in parsed:
                    self.cookie = 'rr_session=' + parsed['rr_session'].value
            return result
        finally:
            client.close()


def setup():
    session = LocalSession()
    print('Подключение этого сервера Viora к Hub. Нужен локальный администратор.')
    login = input('Логин [admin] > ').strip() or 'admin'
    password = getpass.getpass('Пароль этого сервера > ')
    credentials = dict(name=login, password=password)
    if session.call('login', credentials).get('needCode'):
        session.call('login', dict(credentials, code=getpass.getpass('Второй фактор > ').strip()))
    cfg = session.call('hub/config')
    if not cfg.get('secure') or cfg.get('connection'):
        raise RuntimeError('Сервер уже подключён либо локальный доступ недоступен. Проверь «Viora Hub» в настройках.')
    cameras = [c for c in session.call('state')['cameras'] if c.get('enabled')]
    origin = input('Полный HTTPS-адрес Hub > ').strip()
    for i, cam in enumerate(cameras, 1):
        print(i, ''.join(c for c in cam['name'] if c.isprintable())[:96])
    raw = input('Номера камер через пробел или * для всех, в том числе будущих > ').strip()
    ids = None
    if raw != '*':
        chosen = raw.split()
        if not chosen or not all(n.isdecimal() and len(n) <= 4 and 1 <= int(n) <= len(cameras) for n in chosen):
            raise RuntimeError('Не выбраны камеры.')
        ids = [cameras[int(i) - 1]['id'] for i in chosen]
    archive = input('Разрешить просмотр архива этих камер? [да/нет] > ').strip().lower() == 'да'
    print('Администраторы Hub смогут смотреть выбранные камеры и выдавать доступ своим зрителям.')
    if input('Подключить к ' + origin + '? [да/нет] > ').strip().lower() != 'да':
        print('Подключение отменено.')
        return
    pair = getpass.getpass('Одноразовый код с Hub > ').strip()
    body = dict(action='connect', revision=cfg['revision'], origin=origin, pairCode=pair,
                cameras=ids, archive=archive, password=password)
    if session.call('hub/config', body).get('needCode'):
        code = getpass.getpass('Введи новый код второго фактора > ').strip()
        session.call('hub/config', dict(body, code=code))
    print('Связь настроена. Проверь объект в «Просмотр» на Hub.')


if __name__ == '__main__':
    if not sys.stdin.isatty():
        raise SystemExit('Запусти команду в интерактивном терминале с параметром -it.')
    try:
        setup()
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
    except (OSError, ValueError, http.client.HTTPException, EOFError, KeyboardInterrupt):
        raise SystemExit('Подключение не завершено. Проверь настройки и повтори команду.') from None
