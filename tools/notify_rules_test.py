"""Матрица уведомлений: правила «событие × канал», свои камеры и тихие часы.

    python tools/notify_rules_test.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from srvtest import TestServer  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rackrec import notify  # noqa: E402

fails = []


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


def queued(settings, ev, cam_name='Двор'):
    """the messages the notifier would send (without touching the network)"""
    n = notify.Notifier(lambda: settings, log=lambda *a: None)
    sent = []
    n._queue.put_nowait = lambda item: sent.append(item)
    n.event(ev, cam_name)
    n.close(1)
    return sent


BASE = {
    'telegram': {'enabled': True, 'token': 'x', 'chats': ['1']},
    'email': {'enabled': True, 'host': 'smtp.example.com', 'to': ['a@b.com']},
    'notify': {'motion': True, 'offline': True, 'system': True, 'object': True, 'quiet': []},
}


def with_rules(rules, **extra):
    s = {k: dict(v) if isinstance(v, dict) else v for k, v in BASE.items()}
    s['notify'] = dict(s['notify'])
    s['notify']['rules'] = rules
    s.update(extra)
    return s


# ── правила через API
with TestServer() as s:
    code, r = s.call('GET', '/api/notify/rules')
    check('правила отдаются', code == 200 and isinstance(r.get('rules'), dict) and isinstance(r.get('cameras'), list), (code, r))
    check('чужим закрыт вход', s.call('GET', '/api/notify/rules', anon=True)[0] == 401)

    code, r = s.call('PUT', '/api/notify/rules', {'rules': {
        'telegram': {'events': {'motion': True, 'offline': False}},
        'email': {'quiet': [[23, 7]], 'cameras': ['cam2']},
    }})
    check('правила сохранены', code == 200 and r.get('ok'), (code, r))
    code, r = s.call('GET', '/api/notify/rules')
    check('правила вернулись', r['rules']['telegram']['events']['motion'] is True and r['rules']['email']['quiet'] == [[23, 7]], r)

    code, r = s.call('PUT', '/api/notify/rules', {'rules': {'telegram': {'quiet': [[0, 99]]}}})
    check('кривые тихие часы отклонены', r.get('ok') is False, (code, r))
    code, r = s.call('PUT', '/api/notify/rules', {'rules': {'telegram': {'quiet': 'ночь'}}})
    check('тихие часы не списком отклонены', r.get('ok') is False, (code, r))
    code, r = s.call('PUT', '/api/notify/rules', {'rules': {'telegram': {'cameras': 'cam1'}}})
    check('камеры не списком отклонены', r.get('ok') is False, (code, r))
    code, r = s.call('PUT', '/api/notify/rules', {'rules': {'telegram': {'events': 'всё'}}})
    check('события не словарём отклонены', r.get('ok') is False, (code, r))
    code, r = s.call('PUT', '/api/notify/rules', {'rules': {'unknown': {'events': {}}}})
    check('чужой канал отброшен', r.get('ok') and 'unknown' not in r.get('rules', {}), (code, r))
    code, r = s.call('PUT', '/api/notify/rules', {'rules': {'telegram': {'events': {'motion': True, 'нет': True}}}})
    check('чужое событие отброшено', r.get('ok') and 'нет' not in r['rules']['telegram']['events'], (code, r))

    # общие настройки не затирают правила каналов
    code, r = s.call('PUT', '/api/settings', {'notify': {'motion': True, 'offline': True, 'system': True, 'object': True, 'quiet': []}})
    check('общие настройки сохранены', code == 200 and r.get('ok'), (code, r))
    code, r = s.call('GET', '/api/notify/rules')
    check('правила пережили общие настройки', (r['rules'].get('telegram') or {}).get('events', {}).get('motion') is True, r)

# ── как правила работают
sent = queued(with_rules({'telegram': {'events': {'motion': True}}, 'email': {'events': {'offline': True}}}),
              {'kind': 'motion', 'cam': 'cam1'})
check('движение — только в свой канал', len(sent) == 1 and sent[0][0] == 'telegram', sent)

sent = queued(with_rules({'telegram': {'events': {'motion': True}}, 'email': {'events': {'offline': True}}}),
              {'kind': 'offline', 'cam': 'cam1'})
check('камера пропала — в другой канал', len(sent) == 1 and sent[0][0] == 'email', sent)

sent = queued(with_rules({'email': {'cameras': ['cam2']}}), {'kind': 'offline', 'cam': 'cam1'})
check('чужая камера не проходит фильтр', [i[0] for i in sent] == ['telegram'], sent)
sent = queued(with_rules({'email': {'cameras': ['cam2']}}), {'kind': 'offline', 'cam': 'cam2'})
check('своя камера проходит фильтр', [i[0] for i in sent] == ['telegram', 'email'], sent)

sent = queued(with_rules({'telegram': {'quiet': [[0, 24]]}}), {'kind': 'motion', 'cam': 'cam1'})
check('свои тихие часы гасят канал', [i[0] for i in sent] == ['email'], sent)
sent = queued(with_rules({'telegram': {'quiet': []}}), {'kind': 'motion', 'cam': 'cam1'})
check('пустые тихие часы пропускают канал', [i[0] for i in sent] == ['telegram', 'email'], sent)

sent = queued(with_rules({'telegram': {'events': {'motion': True}}}), {'kind': 'system', 'text': 'Кончилось место'})
check('канал со своим списком не получает лишнего', [i[0] for i in sent] == ['email'], sent)

sent = queued(BASE, {'kind': 'motion', 'cam': 'cam1'})
check('без правил все каналы получают всё', [i[0] for i in sent] == ['telegram', 'email'], sent)

sent = queued(with_rules({'telegram': {'events': {'alarm': True}}, 'email': {'events': {'alarm': False}}}), {'kind': 'alarm', 'cam': 'cam1', 'text': 'Тревога'})
check('тревога идёт в канал, которому разрешена', [i[0] for i in sent] == ['telegram'], sent)

print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: ' + str(fails))
sys.exit(bool(fails))
