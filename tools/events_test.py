"""Event journal persistence, filtering and retention."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec.events import Events

fails = []


def check(name, ok):
    print(('ok   ' if ok else 'FAIL ') + name)
    if not ok:
        fails.append(name)


def main(root):
    journal = Events(root)
    now = datetime.now().timestamp()
    with patch('rackrec.events.time.time', return_value=now-20):
        a = journal.add('motion', 'cam1', 'Движение', {'score': .5}, b'jpeg')
    with patch('rackrec.events.time.time', return_value=now-10):
        b = journal.add('offline', 'cam2', 'Нет связи')
    check('add: поля события', len(a['id']) == 12 and a['snap'] and a['data'] == {'score': .5})
    check('query: новые сверху и лимит', [e['id'] for e in journal.query()] == [b['id'], a['id']]
          and journal.query(limit=1)[0]['id'] == b['id'] and journal.query(limit=0) == [])
    check('query: время', [e['id'] for e in journal.query(t_from=now-15, t_to=now)] == [b['id']])
    check('query: камера и вид', journal.query(cam='cam1', kinds=['motion']) == [a] and journal.query(kinds='online') == [])
    one = journal.get(a['id'])
    one['text'] = 'changed'
    check('прямой поиск события: копия и отсутствующий id', journal.get(a['id'])['text'] != 'changed' and journal.get('missing') is None)
    journal.end(a['id'], now)
    check('end: одно событие после перезапуска', len(Events(root).query()) == 2 and journal.query(cam='cam1')[0]['end'] == now)
    check('snapshot: байты и неверные id', Path(journal.snapshot_path(a['id'])).read_bytes() == b'jpeg'
          and journal.snapshot_path('../x') is None and journal.snapshot_path('A'*12) is None
          and journal.snapshot_path(b['id']) is None)
    path = next(Path(root).glob('*.jsonl'))
    with path.open('a', encoding='utf-8') as f:
        f.write('broken\n[]\n{"id": "bad"}\n')
    check('битые строки пропускаются', len(journal.query()) == 2)
    old_time = (datetime.now() - timedelta(days=40)).timestamp()
    with patch('rackrec.events.time.time', return_value=old_time):
        old = journal.add('system', snapshot=b'old')
    journal.cleanup()
    check('cleanup: старый день и снимок удалены', journal.snapshot_path(old['id']) is None
          and len(journal.query()) == 2 and journal.snapshot_path(a['id']) is not None)
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(lambda i: journal.add('system', text=str(i)), range(30)))
    check('параллельная запись: все строки целы', len(journal.query()) == 32)
    secret = 'temporary-test-value'
    clean = journal.add('system', data={'password': secret, 'token': secret})
    check('секретные поля скрыты', secret not in json.dumps(clean))
    copied = journal.query()[0]
    copied['text'] = 'changed'
    check('query: нет общей изменяемой памяти', journal.query()[0]['text'] != 'changed')
    with path.open('a', encoding='utf-8') as f:
        f.write('{truncated')
    last = journal.add('system', text='После обрыва')
    check('запись после оборванной строки', any(e['id'] == last['id'] for e in journal.query()))


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='events-test-') as root:
        main(root)
    with tempfile.TemporaryDirectory(prefix='events-bench-') as root:
        journal = Events(root)
        start = time.perf_counter()
        for i in range(20000):
            ev = journal.add('motion', 'cam1')
        journal.end(ev['id'])
        elapsed = time.perf_counter()-start
        start = time.perf_counter()
        with patch.object(Path, 'open', side_effect=AssertionError('query read disk')):
            rows = journal.query(limit=30000)
        query_time = time.perf_counter()-start
        print(f'20000 add: {elapsed:.3f} s; query: {query_time:.3f} s')
        check('20000: индекс, скорость, восстановление end', elapsed < 30 and query_time < 3 and len(rows) == 20000
              and 'end' in Events(root).query(limit=1)[0])
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: ' + '; '.join(fails))
    sys.exit(bool(fails))
