"""Журнал действий: запись, фильтры, ротация, выгрузка CSV и API.

    python tools/journal_test.py
"""
import json
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from srvtest import TestServer  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rackrec import api_journal, journal as journal_mod  # noqa: E402

fails = []


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


# ── модуль: запись и чтение
tmp = tempfile.mkdtemp(prefix='rr-journal-')
try:
    j = journal_mod.Journal(tmp, keep_days=30, max_mb=64, log=lambda *a: None)
    j.add('motion', 'Движение во дворе', 'cam1', 'info', {'score': 0.7})
    j.add('alarm', 'Тревога: движение в охраняемой зоне', 'cam2', 'warn')
    j.add('record', 'Запись: нет связи с камерой', 'cam1', 'error')
    j.add('user', 'Вход: admin', '', 'info')

    rows, total = j.query()
    check('записи пишутся', total == 4, total)
    check('новые сверху', rows and rows[0]['cat'] == 'user', rows[:1])

    rows, total = j.query(cats=['motion', 'alarm'])
    check('фильтр по категории', total == 2, total)
    rows, total = j.query(levels=['error'])
    check('фильтр по уровню', total == 1 and rows[0]['cat'] == 'record', rows)
    rows, total = j.query(cam='cam1')
    check('фильтр по камере', total == 2, total)
    rows, total = j.query(q='дворе')
    check('поиск по тексту', total == 1 and rows[0]['cat'] == 'motion', rows)
    rows, total = j.query(t_from=time.time() + 100)
    check('фильтр по времени', total == 0, total)

    counts = j.counts()
    check('счётчики по категориям', counts.get('motion') == 1 and counts.get('record') == 1, counts)

    # антиспам: тот же источник — не чаще, чем раз в минуту
    j.add('motion', 'Движение во дворе', 'cam1', 'info', spam=60)
    check('антиспам работает', j.query(cats=['motion'])[1] == 1, j.query(cats=['motion'])[1])

    # секреты не попадают в журнал
    j.add('system', 'Проверка', '', 'info', {'password': 'secret-value', 'token': 'abcdef'})
    row = j.query(q='Проверка')[0][0]
    check('секреты скрыты', row['data'].get('password') == '***' and row['data'].get('token') == '***', row['data'])

    # выгрузка CSV
    csv_text = j.export_csv()
    check('CSV с заголовком', csv_text.startswith('﻿Время;Категория;Уровень;Камера;Текст'), csv_text[:60])
    check('CSV со строками', 'Движение во дворе' in csv_text and 'Тревога' in csv_text)
    check('CSV разделитель «;»', csv_text.count(';') >= 5, csv_text[:200])

    # файл журнала — дневной, с правами 600
    files = [f for f in os.listdir(tmp) if f.endswith('.jsonl')]
    check('дневной файл журнала', len(files) == 1 and files[0].endswith('.jsonl'), files)
    if os.name != 'nt':            # the rights mean nothing on Windows
        check('права на файл 600', oct(os.stat(os.path.join(tmp, files[0])).st_mode & 0o777) == '0o600',
              oct(os.stat(os.path.join(tmp, files[0])).st_mode & 0o777))

    # ротация: старый день исчезает, лишний размер тоже
    old = os.path.join(tmp, '2000-01-01.jsonl')
    with open(old, 'w', encoding='utf-8') as fh:
        fh.write(json.dumps({'t': 1.0, 'cat': 'system', 'level': 'info', 'cam': '', 'text': 'старое'}) + '\n')
    info = j.cleanup(keep_days=30, max_mb=64)
    check('старый день удалён', not os.path.exists(old), os.listdir(tmp))
    check('свежие остались', info['days'] >= 1, info)

    j.add('system', 'Много', '', 'info')
    big = j.cleanup(keep_days=30, max_mb=1)
    check('размер под контролем', big['bytes'] <= 1024 * 1024, big)

    # очистка
    n = j.clear()
    check('очистка удаляет файлы', n >= 1 and not [f for f in os.listdir(tmp) if f.endswith('.jsonl')], (n, os.listdir(tmp)))
    check('после очистки пусто', j.query()[1] == 0)
finally:
    shutil.rmtree(tmp, ignore_errors=True)


# ── подписки: события камер и доставка уведомлений
class FakeNotifier:
    on_delivery = None


class FakeAlarms:
    def __init__(self):
        self.hooks = []
        self.notifier = FakeNotifier()


class FakeCfg:
    path = os.path.join(tempfile.gettempdir(), 'rr-journal-fake', 'config.json')

    def __init__(self):
        self.data = {'settings': {}, 'cameras': [{'id': 'cam1', 'name': 'Двор'}]}


class FakeApp:
    def __init__(self):
        self.cfg = FakeCfg()
        self.alarms = FakeAlarms()


fake = FakeApp()
fake.journal = journal_mod.Journal(tempfile.mkdtemp(prefix='rr-journal-fake-'), log=lambda *a: None)
listener = api_journal.JournalListener(fake)
check('журнал подписан на события', fake.alarms.hooks == [listener.on_event], fake.alarms.hooks)
check('журнал подписан на доставку', fake.alarms.notifier.on_delivery == listener.on_delivery)

listener.on_event('motion', 'cam1', 'Движение', {})
check('движение попало в журнал', fake.journal.query(cats=['motion'])[1] == 1, fake.journal.query())
listener.on_event('offline', 'cam1', 'Камера не на связи', {})
rows = fake.journal.query(cats=['camera'])[0]
check('пропавшая камера — с предупреждением', rows and rows[0]['level'] == 'warn', rows)
listener.on_delivery({'t': 1, 'channel': 'telegram', 'ok': False, 'error': 'сбой', 'text': 'Движение'})
rows = fake.journal.query(cats=['notify'])[0]
check('недоставленное уведомление — ошибка', rows and rows[0]['level'] == 'error', rows)


# ── через API
with TestServer() as s:
    code, r = s.call('GET', '/api/journal')
    check('API отдаёт журнал', code == 200 and 'rows' in r and 'categories' in r, (code, r))
    check('в API есть список категорий', len(r.get('categories') or []) == len(journal_mod.CATEGORIES), r.get('categories'))
    check('чужим закрыт вход', s.call('GET', '/api/journal', anon=True)[0] == 401)

    # вход в интерфейс попадает в журнал
    s.call('POST', '/api/login', {'name': 'admin', 'password': 'correct horse'})
    time.sleep(.3)
    code, r = s.call('GET', '/api/journal?cat=user')
    check('вход записан', any('Вход' in (row.get('text') or '') for row in r['rows']), r['rows'])

    # сработавшее правило — тоже в журнале
    code, r = s.call('POST', '/api/actions/rules', {'name': 'Проверка журнала', 'trigger': 'motion',
                                                    'actions': [{'type': 'bookmark', 'text': 'тест'}]})
    rid = (r.get('rule') or {}).get('id')
    s.call('POST', '/api/actions/rules/' + str(rid) + '/test', {})
    time.sleep(.5)
    code, r = s.call('GET', '/api/journal?cat=action')
    check('срабатывание правила записано', any('Проверка журнала' in (row.get('text') or '') for row in r['rows']), r['rows'])

    code, raw = s.call('GET', '/api/journal/export.csv', raw=True)
    check('CSV отдаётся файлом', code == 200 and raw.startswith('﻿'.encode('utf-8')), raw[:40])
    check('CSV с заголовком', 'Время;Категория' in raw.decode('utf-8'), raw[:80])

    code, r = s.call('POST', '/api/journal/clear')
    check('очистка через API', code == 200 and r.get('ok'), (code, r))
    code, r = s.call('GET', '/api/journal')
    check('после очистки пусто', r['total'] == 0, r['total'])

print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: ' + str(fails))
sys.exit(bool(fails))
