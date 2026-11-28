"""Правила действий: триггер + условия + действия, проверка и журнал срабатываний.

    python tools/actions_test.py
"""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from srvtest import TestServer  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rackrec import actions  # noqa: E402

fails = []


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


def wait_for(fn, timeout=3):
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            return True
        time.sleep(.02)
    return False


# ── разбор правила
rule, err = actions.rule_fields({'name': 'Свет', 'trigger': 'motion', 'cams': ['cam1', 'nope'],
                                  'actions': [{'type': 'light', 'on': True}, {'type': 'нет такого'}]}, ['cam1', 'cam2'])
check('правило разбирается', err is None and rule['cams'] == ['cam1'] and len(rule['actions']) == 1, (err, rule))
check('без имени — ошибка', actions.rule_fields({'trigger': 'motion', 'actions': [{'type': 'light'}]})[1] is not None)
check('чужой триггер — ошибка', actions.rule_fields({'name': 'x', 'trigger': 'нет', 'actions': [{'type': 'light'}]})[1] is not None)
check('без действий — ошибка', actions.rule_fields({'name': 'x', 'trigger': 'motion', 'actions': []})[1] is not None)


# ── движок на поддельном регистраторе
class FakeNotifier:
    def __init__(self):
        self.sent = []

    def send(self, channels, text, photo=None, context=None):
        self.sent.append((list(channels), text))
        return True


class FakeAlarms:
    def __init__(self):
        self.hooks = []
        self.notifier = FakeNotifier()


class FakeCfg:
    def __init__(self):
        self.lock = threading.RLock()
        self.data = {'settings': {}, 'cameras': [{'id': 'cam1', 'name': 'Двор', 'url': 'demo://test'},
                                                 {'id': 'cam2', 'name': 'Гараж', 'url': 'demo://test'}]}

    def camera(self, cid):
        return next((c for c in self.data['cameras'] if c['id'] == cid), None)

    def save(self):
        pass


class FakeApp:
    def __init__(self):
        self.cfg = FakeCfg()
        self.alarms = FakeAlarms()
        self.ptz_cache = {}
        self.snaps = 0

    def camera(self, cid):
        return self.cfg.camera(cid)

    def snapshot(self, cam):
        self.snaps += 1
        return b'\xff\xd8jpeg'

    def host(self, cam):
        return '192.0.2.10'


app = FakeApp()
eng = actions.Actions(app, log=lambda *a: None)


def put(rule):
    rule = dict(rule, id=rule.get('id') or 'aaaaaaaaaaaa')
    app.cfg.data['settings']['actionRules'] = [rule]
    eng.history.clear()
    return rule


put({'name': 'Свет на движение', 'trigger': 'motion', 'cams': ['cam1'],
     'actions': [{'type': 'light', 'on': True}, {'type': 'bookmark', 'text': 'Движение'}, {'type': 'snapshot'}]})
eng.on_event('motion', 'cam2', 'Движение')
check('чужая камера не запускает правило', not wait_for(lambda: eng.log_rows()), eng.log_rows())
eng.on_event('motion', 'cam1', 'Движение')
check('своя камера запускает правило', wait_for(lambda: eng.log_rows()), eng.log_rows())
check('закладка сделана', len(app.cfg.data.get('bookmarks') or []) == 1, app.cfg.data.get('bookmarks'))
check('снимок сделан', app.snaps == 1, app.snaps)

put({'name': 'Только человек', 'trigger': 'object', 'objects': ['human'],
     'actions': [{'type': 'notify', 'channels': ['telegram'], 'text': 'Человек!'}]})
eng.on_event('object', 'cam1', 'Машина', {'kind': 'vehicle'})
check('машина не запускает правило', not wait_for(lambda: eng.log_rows()), eng.log_rows())
eng.on_event('object', 'cam1', 'Человек', {'kind': 'human'})
check('человек запускает правило', wait_for(lambda: eng.log_rows()), eng.log_rows())
check('сообщение ушло в Telegram', app.alarms.notifier.sent and app.alarms.notifier.sent[-1][0] == ['telegram'], app.alarms.notifier.sent)
check('текст сообщения свой', 'Человек!' in app.alarms.notifier.sent[-1][1], app.alarms.notifier.sent)

put({'name': 'Выключенное', 'trigger': 'motion', 'enabled': False, 'actions': [{'type': 'snapshot'}]})
eng.on_event('motion', 'cam1', 'Движение')
check('выключенное правило молчит', not wait_for(lambda: eng.log_rows()), eng.log_rows())

put({'name': 'С паузой', 'trigger': 'motion', 'cooldown': 300, 'actions': [{'type': 'snapshot'}]})
eng.on_event('motion', 'cam1', 'Движение')
check('правило сработало', wait_for(lambda: eng.log_rows()), eng.log_rows())
eng.on_event('motion', 'cam1', 'Движение')
time.sleep(.2)
check('пауза не даёт сработать снова', len(eng.log_rows()) == 1, eng.log_rows())

put({'name': 'Поворот', 'trigger': 'motion', 'actions': [{'type': 'ptz', 'preset': '1'}]})
eng.on_event('motion', 'cam1', 'Движение')
check('неповоротная камера — понятно', wait_for(lambda: eng.log_rows()) and 'не поворотная' in eng.log_rows()[0]['actions'][0]['text'], eng.log_rows())


# ── через API
with TestServer() as s:
    code, r = s.call('GET', '/api/actions/rules')
    check('правила отдаются', code == 200 and 'rules' in r and 'triggers' in r and 'cameras' in r, (code, r))
    check('чужим закрыт вход', s.call('GET', '/api/actions/rules', anon=True)[0] == 401)

    code, r = s.call('POST', '/api/actions/rules', {'name': 'Проверка', 'trigger': 'motion',
                                                    'actions': [{'type': 'bookmark', 'text': 'тест'}]})
    check('правило создано', code == 200 and r.get('ok') and r['rule'].get('id'), (code, r))
    rid = r['rule']['id']

    code, r = s.call('GET', '/api/actions/rules')
    check('правило в списке', len(r['rules']) == 1 and r['rules'][0]['name'] == 'Проверка', r)

    code, r = s.call('POST', '/api/actions/rules', {'trigger': 'motion', 'actions': [{'type': 'light'}]})
    check('без имени — ошибка', r.get('ok') is False, (code, r))
    code, r = s.call('POST', '/api/actions/rules', {'name': 'x', 'trigger': 'нет', 'actions': [{'type': 'light'}]})
    check('чужой триггер — ошибка', r.get('ok') is False, (code, r))
    code, r = s.call('POST', '/api/actions/rules', {'name': 'x', 'trigger': 'motion', 'actions': []})
    check('без действий — ошибка', r.get('ok') is False, (code, r))

    code, r = s.call('PUT', '/api/actions/rules/' + rid, {'name': 'Проверка 2', 'trigger': 'alarm',
                                                         'actions': [{'type': 'snapshot'}]})
    check('правило изменено', r.get('ok') and r['rule']['name'] == 'Проверка 2' and r['rule']['trigger'] == 'alarm', (code, r))

    code, r = s.call('POST', '/api/actions/rules/' + rid + '/test', {'cam': ''})
    check('правило выполняется', code == 200 and r.get('ok'), (code, r))
    code, r = s.call('GET', '/api/actions/log')
    check('журнал срабатываний ведётся', isinstance(r.get('runs'), list) and len(r['runs']) == 1, r)

    code, r = s.call('DELETE', '/api/actions/rules/' + rid)
    check('правило удалено', code == 200 and r.get('ok'), (code, r))
    check('удалённого нет', s.call('DELETE', '/api/actions/rules/' + rid)[0] == 404)

print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: ' + str(fails))
sys.exit(bool(fails))
