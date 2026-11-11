"""Guard (arm modes, camera roles, zones), light API on a demo camera, archive frames route, alarm in the notifier."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from srvtest import TestServer

ok = True


def check(name, cond):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name)
    ok = ok and bool(cond)


# pure parts
from rackrec.motion import FrameDetector, inside
check('точка в зоне', inside(.5, .5, [[0, 0], [1, 0], [1, 1], [0, 1]]) and not inside(.9, .9, [[0, 0], [.5, 0], [.5, .5]]))
d = FrameDetector(96, 54, 5, None, [[[0, 0], [.5, 0], [.5, 1], [0, 1]]])
check('зона ограничивает детектор', len(d.indices) == 96 * 54 // 2)
frame0, frame1 = bytes(96 * 54), bytearray(96 * 54)
for y in range(54):
    for x in range(60, 96):
        frame1[y * 96 + x] = 200                 # motion only on the right half, outside the zone
d.feed(frame0, 0); d.feed(bytes(frame1), 1); lvl, ph = d.feed(bytes(frame0), 2)
check('движение вне зоны не считается', ph is None)
from rackrec.light import aux_label
check('подписи света', aux_label('tt:Light|On') == ('Подсветка', 'on') and aux_label('tt:IRLamp|Off') == ('ИК-подсветка', 'off'))
from rackrec import notify
sent = []


class N(notify.Notifier):
    pass


n = notify.Notifier(lambda: {'telegram': {'enabled': True, 'token': 'x', 'chats': ['1']}, 'notify': {'quiet': [[0, 24]]}}, log=lambda *a: None)
n._queue.put_nowait = lambda item: sent.append(item)
n.event({'kind': 'motion', 'cam': 'a'}, 'Двор')
n.event({'kind': 'alarm', 'cam': 'a', 'text': 'Тревога'}, 'Двор')
check('тревога идёт и в тихие часы, движение — нет', len(sent) == 1 and 'Тревога' in sent[0][1])
n.close(1)

with TestServer() as s:
    code, r = s.call('POST', '/api/cameras', {'name': 'Двор', 'url': 'demo://test'})
    cid = r['camera']['id']
    code, r = s.call('GET', '/api/guard')
    check('охрана по умолчанию снята', code == 200 and r['mode'] == 'off')
    code, r = s.call('POST', '/api/guard', {'mode': 'away'})
    check('поставить «Ушёл»', r.get('ok') and r['mode'] == 'away')
    code, r = s.call('POST', '/api/guard', {'mode': 'party'})
    check('чужой режим — 400', code == 400)
    code, st = s.call('GET', '/api/state')
    check('режим в состоянии', st['settings']['arm'] == 'away')
    zone = [[.1, .1], [.6, .1], [.6, .8]]
    code, r = s.call('PUT', '/api/cameras/' + cid, {'guard': 'perimeter', 'zones': [{'name': 'Калитка', 'pts': zone}],
                                                    'light': {'mode': 'motion', 'kind': 'aux', 'on': 'tt:Light|On', 'off': 'tt:Light|Off', 'hold': 40}})
    check('сохранить охрану, зону и свет', code == 200)
    code, st = s.call('GET', '/api/state')
    c = st['cameras'][0]
    check('камера: охрана и зона', c['guard'] == 'perimeter' and c['zones'][0]['name'] == 'Калитка' and len(c['zones'][0]['pts']) == 3)
    check('камера: свет', c['light']['mode'] == 'motion' and c['light']['hold'] == 40)
    code, r = s.call('PUT', '/api/cameras/' + cid, {'zones': [{'pts': [[0, 0], [1, 1]]}]})
    check('зона из двух точек — ошибка', code == 400)
    code, r = s.call('PUT', '/api/cameras/' + cid, {'guard': 'everywhere'})
    check('чужая роль — ошибка', code == 400)
    code, r = s.call('GET', f'/api/cameras/{cid}/light')
    check('свет у демо-камеры', r.get('ok') and r['ircut']['mode'] == 'AUTO' and len(r['aux']) >= 2)
    code, r = s.call('POST', f'/api/cameras/{cid}/light', {'op': 'ircut', 'mode': 'OFF'})
    check('ночной режим у демо', r.get('ok'))
    code, r = s.call('POST', f'/api/cameras/{cid}/light', {'op': 'boom'})
    check('неизвестная команда света', code == 400)
    code, r = s.call('GET', f'/api/cameras/{cid}/light', anon=True)
    check('свет без входа закрыт', code in (401, 403, 404))
    code, r = s.call('GET', f'/api/archive/{cid}/thumb?t=1700000000', raw=True)
    check('кадр без записи — 404', code == 404)
    code, r = s.call('GET', f'/api/archive/{cid}/thumb', raw=True)
    check('кадр без времени — 400', code == 400)
    code, ev = s.call('GET', '/api/events?kinds=system&limit=10')
    check('смена охраны в журнале', any('Охрана' in e.get('text', '') for e in ev.get('events', [])))

print('ВСЁ OK' if ok else 'ЕСТЬ ОШИБКИ')
sys.exit(0 if ok else 1)
