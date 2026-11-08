"""Camera-side ONVIF PullPoint motion events."""
import re
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
from . import onvif

EVENTS = 'http://www.onvif.org/ver10/events/wsdl'
WSNT = 'http://docs.oasis-open.org/wsn/b-2'


def _connect(ip, user, pw):
    port = onvif.find_port(ip, onvif.PORTS)
    if not port:
        raise onvif.OnvifError('Камера не отвечает по ONVIF')
    client = onvif.Onvif(ip, port, user, pw)
    client.sync_clock()
    return client


def _address(client, address):
    parsed = urllib.parse.urlsplit(address or '')
    if parsed.scheme not in ('http', 'https'):
        raise onvif.OnvifError('Неверный адрес сервиса событий')
    host = f'[{client.ip}]' if ':' in client.ip else client.ip
    port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    return urllib.parse.urlunsplit((parsed.scheme, f'{host}:{port}', parsed.path, parsed.query, ''))


def _endpoint(client):
    body = client.call('<tds:GetCapabilities><tds:Category>Events</tds:Category></tds:GetCapabilities>')
    for e in body.iter():
        if onvif.tag(e) == 'Events':
            value = next((x.text for x in e.iter() if onvif.tag(x) == 'XAddr' and x.text), '')
            if value:
                return _address(client, value)
    return None


def _call(client, url, name, content='', subscription=False):
    namespace = WSNT if subscription else EVENTS
    return client.call(f'<ev:{name} xmlns:ev="{namespace}">{content}</ev:{name}>', url, timeout=13)


def supports(ip, user, pw):
    try:
        client = _connect(ip, user, pw)
        endpoint = _endpoint(client)
        if not endpoint:
            return False
        body = _call(client, endpoint, 'GetEventProperties')
        return 'motion' in ET.tostring(body, encoding='unicode').lower()
    except (onvif.OnvifError, OSError, ValueError):
        return False


def _messages(body):
    result = []
    for message in body.iter():
        if onvif.tag(message) != 'NotificationMessage':
            continue
        topic = next((e.text or '' for e in message.iter() if onvif.tag(e) == 'Topic'), '')
        if 'motion' not in topic.lower():
            continue
        for item in message.iter():
            if onvif.tag(item) == 'SimpleItem' and item.get('Name', '').lower() in ('ismotion', 'state'):
                value = item.get('Value', '').lower()
                if value in ('true', 'false', '1', '0'):
                    result.append((topic, value in ('true', '1')))
    return result


_OBJECT_WORDS = {'human': {'human', 'people', 'person', 'pedestrian', 'man'},
                 'vehicle': {'vehicle', 'car', 'motor', 'truck', 'automobile'},
                 'animal': {'animal', 'pet', 'dog', 'cat'}}


def object_kind(topic):
    """'tns1:RuleEngine/MyRuleDetector/PeopleDetect' -> 'human'; anything else (and motion) -> ''"""
    words = {w.lower() for w in re.findall(r'[A-Z]?[a-z]+', topic or '')}
    for kind, names in _OBJECT_WORDS.items():
        if words & names:
            return kind
    return ''


def _object_messages(body):
    """what the camera recognised: [(kind, True/False)] — a person, a vehicle, an animal"""
    result = []
    for message in body.iter():
        if onvif.tag(message) != 'NotificationMessage':
            continue
        topic = next((e.text or '' for e in message.iter() if onvif.tag(e) == 'Topic'), '')
        kind = object_kind(topic)
        if not kind:
            continue
        for item in message.iter():
            if onvif.tag(item) == 'SimpleItem':
                value = item.get('Value', '').lower()
                if value in ('true', '1'):
                    result.append((kind, True))
                    break
    return result


class CameraEvents:
    def __init__(self, get_cameras, on_event, log=print):
        self.get_cameras, self.on_event, self.log = get_cameras, on_event, log
        self.lock, self._ops = threading.RLock(), threading.RLock()
        self._entries = {}
        self._stop = threading.Event()
        self._thread = None

    def _state(self, entry, state, error=''):
        with self.lock:
            if entry['stop'].is_set() and state!='off':return
            entry.update(state=state, error=error)

    def _emit(self, entry, phase, topic):
        try:
            self.on_event(entry['cam']['id'], phase, {'topic': topic, 'source': 'camera'})
        except Exception:
            self._log('События камеры: не удалось обработать событие')

    def _emit_object(self, entry, kind):
        try:
            self.on_event(entry['cam']['id'], 'object', {'kind': kind, 'source': 'camera'})
        except Exception:
            self._log('События камеры: не удалось обработать событие')

    def _log(self, text):
        try:
            self.log(text)
        except Exception:
            pass

    def _worker(self, entry):
        cam, stop = entry['cam'], entry['stop']
        delay = 5
        while not stop.is_set():
            client, subscription, active, topic = None, None, False, ''
            try:
                ip = urllib.parse.urlsplit(cam['url']).hostname
                client = _connect(ip, cam.get('user', ''), cam.get('password', ''))
                endpoint = _endpoint(client)
                if stop.is_set():break
                if not endpoint:
                    self._state(entry, 'unsupported')
                    stop.wait()
                    return
                properties = _call(client, endpoint, 'GetEventProperties')
                if stop.is_set():break
                if 'motion' not in ET.tostring(properties, encoding='unicode').lower():
                    self._state(entry, 'unsupported')
                    stop.wait()
                    return
                created = _call(client, endpoint, 'CreatePullPointSubscription',
                                '<ev:InitialTerminationTime>PT60S</ev:InitialTerminationTime>')
                address = next((e.text for e in created.iter() if onvif.tag(e) == 'Address' and e.text), '')
                subscription = _address(client, address)
                renew_at = time.monotonic()+45
                self._state(entry, 'watching')
                while not stop.is_set():
                    if time.monotonic() >= renew_at:
                        _call(client, subscription, 'Renew', '<ev:TerminationTime>PT60S</ev:TerminationTime>', True)
                        renew_at = time.monotonic()+45
                    body = _call(client, subscription, 'PullMessages',
                                 '<ev:Timeout>PT10S</ev:Timeout><ev:MessageLimit>10</ev:MessageLimit>')
                    for kind, _ in _object_messages(body):
                        self._emit_object(entry, kind)
                    for topic, value in _messages(body):
                        if value != active and not stop.is_set():
                            active = value
                            self._emit(entry, 'start' if value else 'end', topic)
                    # Some cameras return empty batches immediately; avoid a busy loop.
                    stop.wait(.05)
            except (onvif.OnvifError, OSError, ValueError, TypeError):
                self._state(entry, 'error', 'Не удалось получить события камеры')
                self._log('События камеры: нет ответа или отказ в доступе')
            finally:
                if active:
                    self._emit(entry, 'end', topic)
                if client and subscription:
                    try:
                        _call(client, subscription, 'Unsubscribe', subscription=True)
                    except (onvif.OnvifError, OSError, ValueError):
                        pass
            if stop.wait(delay):
                break
            delay = min(60, delay*2)

    def sync(self):
        with self._ops:
            if self._stop.is_set():
                return
            cameras = {c['id']: dict(c) for c in self.get_cameras()}
            dropped, launch = [], []
            with self.lock:
                for cid in list(self._entries):
                    if cid not in cameras:
                        dropped.append(self._entries.pop(cid))
                for cid, cam in cameras.items():
                    motion = cam.get('motion')
                    wanted = cam.get('enabled', True) and isinstance(motion, dict) and motion.get('source') == 'camera'
                    key = (cam.get('url'), cam.get('user'), cam.get('password'), wanted)
                    old = self._entries.get(cid)
                    if old and old['key'] == key:
                        continue
                    if old:
                        dropped.append(old)
                    entry = dict(cam=cam, key=key, state='off', error='', stop=threading.Event())
                    self._entries[cid] = entry
                    if wanted:
                        entry['worker'] = threading.Thread(target=self._worker, args=(entry,), daemon=True)
                        launch.append(entry)
            for e in dropped:
                e['stop'].set()
            for e in dropped:
                if e.get('worker') and e['worker'] is not threading.current_thread():
                    e['worker'].join(timeout=16)
            for e in launch:
                e['worker'].start()

    def status(self):
        with self.lock:
            return {cid: {k: e[k] for k in ('state', 'error')} for cid, e in self._entries.items()}

    def start(self):
        with self.lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def _run(self):
        while not self._stop.is_set():
            try:
                self.sync()
            except Exception:
                self._log('События камеры: не удалось обновить состояние')
            self._stop.wait(10)

    def stop_all(self):
        self._stop.set()
        with self._ops:
            with self.lock:
                entries = list(self._entries.values())
                for e in entries:
                    e['stop'].set()
            for e in entries:
                if e.get('worker') and e['worker'] is not threading.current_thread():
                    e['worker'].join(timeout=16)
                self._state(e, 'off')
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=2)
