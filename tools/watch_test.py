"""Telegram messages about the recorder itself (kind 'system') and the unclean-stop marker (rackrec/api_watch.py).    python tools/watch_test.py"""
import os, sys, tempfile, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rackrec import api_watch, ext, notify  # noqa: E402

fails = []


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


sent = []


class FakeTG:
    def __init__(self, token, chats, log=print): pass
    def send(self, text, photo=None): sent.append(text); return True


notify.Telegram = FakeTG
tg = {'enabled': True, 'token': 't', 'chats': ['1']}
cfg = {'telegram': tg, 'notify': {'motion': True, 'offline': True, 'quiet': []}}
n = notify.Notifier(lambda: cfg)
n.event({'kind': 'system', 'text': 'Мало места'})
n.event({'kind': 'system', 'text': 'Мало места'})                 # the same text within a minute: once
n.event({'kind': 'system', 'text': 'Запись встала'})              # another text: goes
n.flush(5)
check('system message sent (switch absent = on)', any('Мало места' in t for t in sent), sent)
check('same text twice -> once, another text -> also sent', len(sent) == 2, sent)
check('marked as a warning for the registrator', all(t.startswith('⚠️') for t in sent), sent)
sent.clear()
cfg['notify']['system'] = False
n.event({'kind': 'system', 'text': 'Другое'})
n.flush(5)
check('switched off -> silent', not sent)
cfg['notify'].update(system=True, quiet=[[0, 24]])
n.event({'kind': 'system', 'text': 'Ночью'})
n.flush(5)
check('quiet hours -> silent', not sent)
n.close(5)

# --- the marker: present after an unclean stop, removed on a clean one
tmp = tempfile.mkdtemp()


class App:
    snapdir = os.path.join(tmp, 'snaps')
    alarms = type('A', (), {'notifier': type('N', (), {'event': lambda self, ev: sent.append(ev['text'])})()})()
    cfg = type('C', (), {'camera': lambda self, cid: {'name': 'Двор'}})()

    def problems(self): return []


time.sleep = lambda s: (_ for _ in ()).throw(SystemExit) if s == 60 else None     # first loop pass only
a = App()
check('first start: no marker yet', not os.path.exists(os.path.join(tmp, 'running')))
api_watch.start(a)
check('marker written at start', os.path.exists(os.path.join(tmp, 'running')))
api_watch.stop()
check('marker removed on a clean stop', not os.path.exists(os.path.join(tmp, 'running')))
open(os.path.join(tmp, 'running'), 'w').write('1')                # a leftover = the last run did not stop cleanly
sent.clear()
api_watch.start(a)
time.sleep = lambda s: None
import threading
for _ in range(50):
    if sent:
        break
    threading.Event().wait(0.1)
check('unclean stop is announced', sent and 'неожиданной остановки' in sent[0], sent)
check('ext.stop() exists', callable(ext.stop))

print('\nВСЁ OK' if not fails else '\nЕСТЬ ОШИБКИ: ' + ', '.join(fails))
sys.exit(1 if fails else 0)
