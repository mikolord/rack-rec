"""Обход пресетов, авто-поворот и пресеты по расписанию.

    python tools/patrol_test.py
"""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from srvtest import TestServer  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rackrec import patrol as patrol_mod  # noqa: E402

fails = []


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


# ── разбор маршрута и расписания
route, err = patrol_mod.route_fields({'cam': 'cam1', 'presets': ['p1', 'p2', 'p1'], 'mode': 'cycle', 'dwell': 10},
                                     ['cam1', 'cam2'])
check('маршрут разбирается', err is None and route['presets'] == ['p1', 'p2'] and route['dwell'] == 10, (err, route))
check('без камеры — ошибка', patrol_mod.route_fields({'presets': ['p1']}, ['cam1'])[1] is not None)
check('чужая камера — ошибка', patrol_mod.route_fields({'cam': 'nope', 'presets': ['p1']}, ['cam1'])[1] is not None)
check('без позиций — ошибка', patrol_mod.route_fields({'cam': 'cam1', 'presets': []}, ['cam1'])[1] is not None)
check('чужой режим — ошибка', patrol_mod.route_fields({'cam': 'cam1', 'presets': ['p1'], 'mode': 'нет'}, ['cam1'])[1] is not None)
check('пауза в пределах', patrol_mod.route_fields({'cam': 'cam1', 'presets': ['p1'], 'dwell': 1}, ['cam1'])[0]['dwell'] == 5)
scheduled, error = patrol_mod.route_fields({'cam': 'cam1', 'name': 'Ночной', 'presets': ['p1', 'p2', 'p3'], 'holds': [5, 15, 20], 'mode': 'back', 'schedule': {'from': 1320, 'to': 360, 'days': [0]}}, ['cam1'])
check('расписание и время каждой позиции', error is None and scheduled['holds'] == [5, 15, 20] and scheduled['schedule']['from'] == 1320)
check('неполное время позиций запрещено', patrol_mod.route_fields({'cam': 'cam1', 'presets': ['p1', 'p2'], 'holds': [10]}, ['cam1'])[1] is not None)
check('пустые дни запрещены', patrol_mod.route_fields({'cam': 'cam1', 'presets': ['p1'], 'schedule': {'from': 0, 'to': 60, 'days': []}}, ['cam1'])[1] is not None)
import datetime
monday = datetime.datetime(2026, 11, 30, 23, 0)
check('ночной маршрут работает в выбранный день и после полуночи', patrol_mod.route_due(scheduled, monday.timestamp()) and patrol_mod.route_due(scheduled, (monday + datetime.timedelta(hours=3)).timestamp()) and not patrol_mod.route_due(scheduled, (monday + datetime.timedelta(days=1)).timestamp()))

row, err = patrol_mod.plan_fields({'cam': 'cam1', 'preset': 'p1', 'from': 8, 'to': 20}, ['cam1'])
check('расписание разбирается', err is None and row['from'] == 8 and row['to'] == 20, (err, row))
check('время вне 0–24 — ошибка', patrol_mod.plan_fields({'cam': 'cam1', 'preset': 'p1', 'from': 25, 'to': 2}, ['cam1'])[1] is not None)
check('начало и конец совпадают — ошибка', patrol_mod.plan_fields({'cam': 'cam1', 'preset': 'p1', 'from': 3, 'to': 3}, ['cam1'])[1] is not None)


# ── движок на поддельном регистраторе
class FakeCfg:
    def __init__(self):
        self.lock = threading.RLock()
        self.data = {'settings': {}, 'cameras': [{'id': 'cam1', 'name': 'Двор', 'url': 'demo://test'}, {'id': 'cam2', 'name': 'Въезд', 'url': 'demo://test'}]}

    def camera(self, cid):
        return next((c for c in self.data['cameras'] if c['id'] == cid), None)

    def save(self):
        pass


class FakeApp:
    def __init__(self):
        self.cfg = FakeCfg()
        self.ptz_cache = {'cam1': (0, {'ptz': True, 'token': 'tok',
                                       'presets': [{'token': 'p1', 'name': 'Двор'}, {'token': 'p2', 'name': 'Въезд'}]})}

    def host(self, cam):
        return '192.0.2.10'


calls = []
real_goto, real_move, real_info = patrol_mod.ptz.goto_preset, patrol_mod.ptz.move, patrol_mod.ptz.ptz_info
patrol_mod.ptz.goto_preset = lambda ip, user, pw, token, preset: calls.append(('goto', preset))
patrol_mod.ptz.move = lambda ip, user, pw, token, x, y, zoom, seconds: calls.append(('move', seconds))
patrol_mod.ptz.ptz_info = lambda ip, user, pw: {'ptz': True, 'token': 'tok',
                                               'presets': [{'token': 'p1', 'name': 'Двор'}, {'token': 'p2', 'name': 'Въезд'}]}
try:
    app = FakeApp()
    patrol = patrol_mod.Patrol(app, log=lambda *a: None)
    app.cfg.data['settings']['ptzPatrol'] = [
        {'id': 'r1', 'cam': 'cam1', 'presets': ['p1', 'p2'], 'mode': 'cycle', 'dwell': 5, 'enabled': True},
        {'id': 'r2', 'cam': 'cam2', 'presets': ['p1'], 'mode': 'auto', 'dwell': 5, 'enabled': True},
    ]
    patrol.start('r1')
    patrol.start('r2')
    check('маршруты пошли', sorted(patrol.running()) == ['r1', 'r2'], patrol.running())
    sample = {'cam': 'cam1', 'presets': ['p1', 'p2', 'p3'], 'holds': [5, 15, 20], 'mode': 'back', 'dwell': 30}
    sample_state = {'next': 0}
    before = len(calls)
    for _ in range(5):
        patrol._step(sample, sample_state)
    check('туда-обратно и паузы по позициям', calls[before:before + 5] == [('goto', 'p1'), ('goto', 'p2'), ('goto', 'p3'), ('goto', 'p2'), ('goto', 'p1')] and sample_state['wait'] == 5)
    calls.clear()

    deadline = time.time() + 12
    while time.time() < deadline and len(calls) < 3:
        time.sleep(.2)
    check('камера переходит по позициям', any(c == ('goto', 'p1') for c in calls), calls)
    check('авто-поворот двигает камеру', any(c[0] == 'move' for c in calls), calls)

    patrol.stop('r1')
    check('маршрут остановлен', patrol.running() == ['r2'], patrol.running())

    # расписание: окно вокруг заданного часа (проверка не зависит от времени машины)
    import datetime

    def at(hour, minute=0):
        return datetime.datetime.now().replace(hour=hour, minute=minute, second=0, microsecond=0).timestamp()

    app.cfg.data['settings']['ptzPresetPlan'] = [{'cam': 'cam1', 'preset': 'p2', 'from': 8, 'to': 20}]
    check('расписание найдено', patrol.plan_at(at(12)).get('cam1') == 'p2', patrol.plan_at(at(12)))
    check('вне окна расписания пусто', patrol.plan_at(at(3)).get('cam1') is None, patrol.plan_at(at(3)))
    app.cfg.data['settings']['ptzPresetPlan'] = [{'cam': 'cam1', 'preset': 'p2', 'from': 22, 'to': 6}]
    check('окно через полночь днём не действует', patrol.plan_at(at(12)).get('cam1') is None, patrol.plan_at(at(12)))
    check('окно через полночь ночью действует', patrol.plan_at(at(23)).get('cam1') == 'p2', patrol.plan_at(at(23)))
    check('окно через полночь после полуночи действует', patrol.plan_at(at(2)).get('cam1') == 'p2', patrol.plan_at(at(2)))

    patrol.stop_all_threads()
finally:
    patrol_mod.ptz.goto_preset, patrol_mod.ptz.move, patrol_mod.ptz.ptz_info = real_goto, real_move, real_info


# ── через API
from rackrec import auth  # noqa: E402

cfg = {'auth': auth.hash_password('correct horse'), 'secret': 'x' * 64, 'epoch': 1,
       'cameras': [{'id': 'a1b2c3d4', 'name': 'Двор', 'url': 'demo://test', 'enabled': True}],
       'settings': {}}
with TestServer(config=cfg) as s:
    s.call('POST', '/api/login', {'password': 'correct horse'})
    code, r = s.call('GET', '/api/patrol')
    check('API отдаёт маршруты', code == 200 and 'routes' in r and 'modes' in r, (code, r))
    check('чужим закрыт вход', s.call('GET', '/api/patrol', anon=True)[0] == 401)

    code, r = s.call('POST', '/api/patrol', {'cam': 'nope', 'presets': ['p1'], 'mode': 'cycle', 'dwell': 10})
    check('маршрут с чужой камерой отвергнут', r.get('ok') is False, (code, r))

    code, r = s.call('POST', '/api/patrol', {'cam': 'a1b2c3d4', 'presets': [], 'mode': 'cycle'})
    check('маршрут без позиций отвергнут', r.get('ok') is False, (code, r))

    code, r = s.call('POST', '/api/patrol', {'cam': 'a1b2c3d4', 'presets': ['p1', 'p2'], 'mode': 'back', 'dwell': 15})
    check('маршрут создан', r.get('ok') and r['route'].get('id'), (code, r))
    rid = r['route']['id']
    check('маршрут пошёл', r['route'].get('running'), r['route'])

    code, r = s.call('GET', '/api/patrol')
    check('маршрут в списке', len(r['routes']) == 1 and r['routes'][0]['mode'] == 'back', r)

    code, r = s.call('PUT', '/api/patrol/' + rid, {'cam': 'a1b2c3d4', 'presets': ['p1'], 'mode': 'cycle', 'dwell': 20})
    check('маршрут изменён', r.get('ok') and r['route']['dwell'] == 20, (code, r))

    code, r = s.call('POST', '/api/patrol/' + rid + '/stop')
    check('маршрут остановлен и выключение сохранено', r.get('ok') and not r['route'].get('running') and r['route'].get('enabled') is False, (code, r))
    code, r = s.call('POST', '/api/patrol/' + rid + '/start')
    check('маршрут запущен и включение сохранено', r.get('ok') and r['route'].get('running') and r['route'].get('enabled') is True, (code, r))

    code, r = s.call('GET', '/api/patrol/plan')
    check('расписание отдаётся', code == 200 and isinstance(r.get('plan'), list), (code, r))
    code, r = s.call('PUT', '/api/patrol/plan', {'plan': [{'cam': 'a1b2c3d4', 'preset': 'p1', 'from': 30, 'to': 2}]})
    check('плохое время отвергнуто', r.get('ok') is False, (code, r))
    code, r = s.call('PUT', '/api/patrol/plan', {'plan': [{'cam': 'a1b2c3d4', 'preset': 'p1', 'from': 8, 'to': 20}]})
    check('расписание сохранено', r.get('ok') and len(r['plan']) == 1, (code, r))
    code, r = s.call('GET', '/api/patrol/plan')
    check('расписание на месте', len(r['plan']) == 1 and r['plan'][0]['preset'] == 'p1', r)

    code, r = s.call('DELETE', '/api/patrol/' + rid)
    check('маршрут удалён', code == 200 and r.get('ok'), (code, r))
    check('удалённого нет', s.call('DELETE', '/api/patrol/' + rid)[0] == 404)

print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: ' + str(fails))
sys.exit(bool(fails))
