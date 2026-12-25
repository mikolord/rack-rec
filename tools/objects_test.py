"""Person / vehicle / animal events recognised by the camera itself (onvif_events, alarms, events.tag, notify).    python tools/objects_test.py"""
import os, sys, tempfile, threading, time
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rackrec import alarms, events, notify, onvif_events as oe  # noqa: E402

fails = []


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


# --- topics -> kinds
for topic, want in [('tns1:RuleEngine/MyRuleDetector/PeopleDetect', 'human'), ('tns1:RuleEngine/HumanDetect/Human', 'human'),
                    ('tns1:RuleEngine/MyRuleDetector/VehicleDetect', 'vehicle'), ('tns1:RuleEngine/CarDetect', 'vehicle'),
                    ('tns1:RuleEngine/AnimalDetect', 'animal'), ('tns1:RuleEngine/CellMotionDetector/Motion', ''),
                    ('tns1:VideoSource/GlobalSceneChange/ImagingService', ''), ('tns1:RuleEngine/Scarf', '')]:
    check(f'{topic} -> {want or "none"}', oe.object_kind(topic) == want, oe.object_kind(topic))


def msg(topic, name, value):
    return ET.fromstring('<r xmlns:w="http://docs.oasis-open.org/wsn/b-2" xmlns:t="http://www.onvif.org/ver10/schema"><w:NotificationMessage><w:Topic>%s</w:Topic>'
                         '<w:Message><t:Message><t:Data><t:SimpleItem Name="%s" Value="%s"/></t:Data></t:Message></w:Message></w:NotificationMessage></r>' % (topic, name, value))


check('human true', oe._object_messages(msg('tns1:RuleEngine/PeopleDetect', 'IsPeople', 'true')) == [('human', True)])
check('human false is ignored', oe._object_messages(msg('tns1:RuleEngine/PeopleDetect', 'IsPeople', 'false')) == [])
check('motion is not an object', oe._object_messages(msg('tns1:RuleEngine/CellMotionDetector/Motion', 'IsMotion', 'true')) == [])
check('the old motion parser is untouched', oe._messages(msg('tns1:RuleEngine/CellMotionDetector/Motion', 'IsMotion', 'true')) == [('tns1:RuleEngine/CellMotionDetector/Motion', True)])

# --- the journal: tag an event once
ev = events.Events(tempfile.mkdtemp())
e = ev.add('motion', 'aaaaaaaa', 'Движение')
check('tag', ev.tag(e['id'], 'human') is True)
check('the same tag twice is a no-op', ev.tag(e['id'], 'human') is False)
check('a second kind is added', ev.tag(e['id'], 'vehicle') and ev.query()[0]['data']['objects'] == ['human', 'vehicle'], ev.query()[0])
try:
    ev.tag(e['id'], 'ufo'); refused = False
except ValueError:
    refused = True
check('unknown kind -> ValueError', refused)
check('unknown event -> False', ev.tag('0' * 12, 'human') is False)
check('survives a restart (re-read from disk)', events.Events(ev.folder).query()[0]['data']['objects'] == ['human', 'vehicle'])

# --- notifier: «Человек: Двор» with its own switch
sent = []


class FakeTG:
    def __init__(self, token, chats, log=print): pass
    def send(self, text, photo=None): sent.append(text); return True


notify.Telegram = FakeTG
cfg = {'telegram': {'enabled': True, 'token': 't', 'chats': ['1']}, 'notify': {'motion': True, 'offline': True, 'quiet': []}}
n = notify.Notifier(lambda: cfg)
n.event({'kind': 'object', 'cam': 'aaaaaaaa', 'text': 'Человек'}, 'Двор')
n.event({'kind': 'object', 'cam': 'aaaaaaaa', 'text': 'Машина'}, 'Двор')
n.event({'kind': 'object', 'cam': 'aaaaaaaa', 'text': 'Человек'}, 'Двор')
n.flush(5)
check('person and vehicle both sent, the repeat within a minute not', sent == ['Человек: Двор', 'Машина: Двор'], sent)
sent.clear()
cfg['notify']['object'] = False
n.event({'kind': 'object', 'cam': 'bbbbbbbb', 'text': 'Человек'}, 'Улица')
n.flush(5)
check('switch off -> silent', not sent)
n.close(5)


# --- alarms: the object arrives while a motion event is open -> that event is tagged
class App:
    def __init__(self, d):
        self.cfg = type('C', (), {'camera': lambda s, cid: {'id': cid, 'name': 'Двор'}, 'data': {'settings': {}}, 'cameras': []})()
        self.recorder = None

    def snapshot(self, cam): return b'\xff\xd8x\xff\xd9'


class FakeNotifier:
    def __init__(self): self.got = []
    def event(self, e, name='', jpeg=None): self.got.append((e, name, jpeg is not None))


al = alarms.Alarms.__new__(alarms.Alarms)
al.app, al.lock, al.open = App(None), threading.RLock(), {}
al.hooks = []                      # the rules of action listen here; __init__ was skipped on purpose
al.events = events.Events(tempfile.mkdtemp())
al.notifier = FakeNotifier()
open_ev = al.events.add('motion', 'aaaaaaaa', 'Движение')
al.open['aaaaaaaa'] = open_ev['id']
al.on_motion('aaaaaaaa', 'object', {'kind': 'human'})
for _ in range(60):
    if al.notifier.got:
        break
    time.sleep(.1)
check('open motion event is tagged', al.events.query()[0].get('data', {}).get('objects') == ['human'], al.events.query()[0])
check('owner told, with a snapshot', al.notifier.got and al.notifier.got[0][0]['text'] == 'Человек' and al.notifier.got[0][2], al.notifier.got)
al.notifier.got.clear()
al.on_motion('bbbbbbbb', 'object', {'kind': 'ufo'})
time.sleep(.3)
check('unknown object kind is ignored', not al.notifier.got)

# A second movement must not disappear while the previous JPEG is delayed.
entered = threading.Event()
release = threading.Event()


def delayed_snapshot(cam):
    if not entered.is_set():
        entered.set()
        release.wait(5)
    return b'fake JPEG'


al.app.snapshot = delayed_snapshot
al.on_motion('cccccccc', 'start', {'score': 1})
check('first snapshot is pending', entered.wait(2))
al.on_motion('cccccccc', 'end', {})
second_start = time.time()
al.on_motion('cccccccc', 'start', {'score': 2})
al.on_motion('cccccccc', 'end', {})
release.set()
for _ in range(100):
    rows = al.events.query(cam='cccccccc')
    if len(rows) == 2 and all('end' in row for row in rows):
        break
    time.sleep(.02)
check('two short movements retain their own detector timestamps', len(rows) == 2
      and rows[1]['data']['score'] == 1 and rows[1]['t'] <= rows[1].get('end', 0) <= second_start
      and second_start <= rows[0]['t'] <= rows[0].get('end', 0) and 'cccccccc' not in al.open)

print('\nВСЁ OK' if not fails else '\nЕСТЬ ОШИБКИ: ' + ', '.join(fails))
sys.exit(1 if fails else 0)
