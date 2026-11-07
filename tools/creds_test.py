"""Saved camera logins and connecting many cameras at once (camera answers are faked: no network).
    python tools/creds_test.py"""
import json, os, shutil, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp(prefix='rr-creds-')
os.environ.update(RR_DATA=os.path.join(tmp, 'data'), RR_REC=os.path.join(tmp, 'rec'), RR_LIVE=os.path.join(tmp, 'live'), RR_AUTOSEARCH='0')
from rackrec import server  # noqa: E402

fails = []


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


GOOD = {'192.0.2.10': ('admin', 'Street-2024'), '192.0.2.11': ('admin', 'Street-2024'), '192.0.2.12': ('admin', 'Yard-77')}
calls = []


def fake_identify(ip, user, pw, hint=None):
    calls.append((ip, user, pw))
    if ip == '192.0.2.99':
        return {'ok': False, 'error': 'Камера не отвечает'}
    if GOOD.get(ip) != (user, pw):
        return {'ok': False, 'loginWrong': True, 'error': 'Камера не приняла логин или пароль'}
    return {'ok': True, 'via': 'onvif', 'device': {'manufacturer': 'Hikvision', 'model': 'DS-2CD'},
            'streams': [{'name': 'Main', 'url': f'rtsp://{ip}:554/Streaming/Channels/101', 'codec': 'h265', 'width': 2560, 'height': 1440, 'fps': 20},
                        {'name': 'Third', 'url': f'rtsp://{ip}:554/Streaming/Channels/103', 'codec': 'h264', 'width': 1280, 'height': 720, 'fps': 15},
                        {'name': 'Sub', 'url': f'rtsp://{ip}:554/Streaming/Channels/102', 'codec': 'h264', 'width': 640, 'height': 360, 'fps': 15}]}


server.discover.identify = fake_identify
try:
    app = server.App()
    server.APP = app
    c1 = app.creds.add('admin', 'wrong-one', 'старый')
    c2 = app.creds.add('admin', 'Street-2024', 'улица')
    c3 = app.creds.add('admin', 'Yard-77', 'двор')
    check('дубль пароля не плодится', app.creds.add('admin', 'Street-2024')['id'] == c2['id'] and len(app.creds.items) == 3)
    check('в браузер пароль не уходит', 'Street-2024' not in json.dumps(app.creds.public()) and app.creds.public()[0]['user'] == 'admin')

    calls.clear()
    r = app.identify('192.0.2.12', {})
    check('подбор: нашёл подходящий сохранённый', r['ok'] and r['credId'] == c3['id'] and 'password' not in r, str(r))
    check('подбор: не больше 3 попыток', len(calls) <= 3, str(len(calls)))
    app.creds.used(c3['id']); app.creds.used(c3['id'])
    calls.clear()
    app.identify('192.0.2.12', {})
    check('подбор: сначала тот, что подходил чаще', calls[0][2] == 'Yard-77', str(calls))
    for i in range(3):
        app.creds.add('user%d' % i, 'x%d' % i)
    calls.clear()
    r = app.identify('192.0.2.50', {})
    check('подбор: ни один не подошёл — стоп после 3, просим ввести', not r['ok'] and r.get('needLogin') and len(calls) == 3, str((r, len(calls))))
    calls.clear()
    r = app.identify('192.0.2.99', {})
    check('подбор: камера не отвечает — дальше не перебираем', not r['ok'] and len(calls) == 1 and 'не отвечает' in r['error'])
    r = app.identify('192.0.2.10', {'credId': c2['id']})
    check('конкретный сохранённый пароль', r['ok'] and r['credId'] == c2['id'])
    r = app.identify('192.0.2.10', {'user': 'admin', 'password': 'nope'})
    check('введённый пароль не подменяется сохранёнными', not r['ok'] and r.get('loginWrong'))

    # bulk: two fit the saved «улица», one needs «двор» (auto finds it), one does not answer, one is a duplicate in the list
    err = app.bulk_start({'items': [{'ip': '192.0.2.10', 'brand': 'Hikvision'}, {'ip': '192.0.2.11', 'brand': 'Hikvision'}, {'ip': '192.0.2.12'},
                                    {'ip': '192.0.2.99'}, {'ip': '192.0.2.10'}, {'ip': '8.8.8.8'}, {'ip': 'cam'}]})
    check('массово: задача запущена', err is None, str(err))
    check('массово: вторая задача во время первой отклонена', app.bulk_start({'items': [{'ip': '192.0.2.13'}]}) is not None)
    for _ in range(100):
        if not app.bulk['running']:
            break
        time.sleep(.05)
    st = {x['ip']: x for x in app.bulk['items']}
    check('массово: только частные адреса и без дублей', sorted(st) == ['192.0.2.10', '192.0.2.11', '192.0.2.12', '192.0.2.99'], str(sorted(st)))
    check('массово: подключены три', [st[i]['state'] for i in ('192.0.2.10', '192.0.2.11', '192.0.2.12')] == ['ok'] * 3, json.dumps(st, ensure_ascii=False))
    check('массово: неотвечающая — ошибка с текстом', st['192.0.2.99']['state'] == 'error' and st['192.0.2.99']['text'])
    cams = {app.host(c): c for c in app.cfg.cameras}
    c = cams.get('192.0.2.12', {})
    check('массово: пароль камеры взят из сохранённого', c.get('user') == 'admin' and c.get('password') == 'Yard-77')
    check('массово: основной — самый большой, лёгкий — самый маленький', c.get('url', '').endswith('/101') and c.get('sub', '').endswith('/102'), str(c))
    check('массово: кодек и разрешение записаны', c.get('codec') == 'h265' and c.get('width') == 2560)
    check('массово: имена разные', len({x['name'] for x in app.cfg.cameras}) == len(app.cfg.cameras))
    check('массово: в состоянии задачи паролей нет', 'Street-2024' not in json.dumps(app.bulk) and 'Yard-77' not in json.dumps(app.bulk))
    app.bulk_start({'items': [{'ip': '192.0.2.10'}]})
    for _ in range(100):
        if not app.bulk['running']:
            break
        time.sleep(.05)
    check('массово: уже подключённая пропускается', app.bulk['items'][0]['state'] == 'skip' and len(app.cfg.cameras) == 3)
    check('сохранённые пароли не попали в state камер', 'Yard-77' not in json.dumps([app.public(c) for c in app.cfg.cameras]))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print('\nВСЁ OK' if not fails else f'\nПРОВАЛЕНО: {len(fails)}: ' + '; '.join(fails))
sys.exit(1 if fails else 0)
