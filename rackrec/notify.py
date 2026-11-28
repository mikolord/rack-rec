"""Telegram, email and webhook transports plus a bounded, single-worker notification queue."""
import base64
import collections
import copy
from datetime import datetime
import email.message
import email.utils
import html
import http.client
import json
import queue
import re
import smtplib
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid


class Telegram:
    def __init__(self, token, chats, api='https://api.telegram.org', log=print):
        self.token = str(token or '')
        self.chats = tuple(str(c) for c in (chats if isinstance(chats, (list, tuple)) else [chats]) if c)
        parsed = urllib.parse.urlsplit(api)
        if (parsed.scheme not in ('http', 'https') or not parsed.netloc or parsed.username
                or parsed.query or parsed.fragment):
            raise ValueError('Неверный адрес Telegram API')
        self.api, self.log = api.rstrip('/'), log

    def _log(self, text):
        try:
            self.log(text)
        except Exception:
            pass

    def _request(self, method, fields=None, photo=None):
        if not re.fullmatch(r'[A-Za-z0-9_:-]+', self.token):
            return False, {}, 401
        fields = fields or {}
        if photo is None:
            body = urllib.parse.urlencode(fields).encode()
            content_type = 'application/x-www-form-urlencoded'
        else:
            boundary = 'rackrec' + uuid.uuid4().hex
            parts = []
            for key, value in fields.items():
                parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n'
                              f'{value}\r\n').encode())
            parts.extend([(f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; '
                           'filename="event.jpg"\r\nContent-Type: image/jpeg\r\n\r\n').encode(),
                          photo, f'\r\n--{boundary}--\r\n'.encode()])
            body = b''.join(parts)
            content_type = 'multipart/form-data; boundary=' + boundary
        try:
            request = urllib.request.Request(f'{self.api}/bot{self.token}/{method}', data=body,
                                             headers={'Content-Type': content_type})
            with urllib.request.urlopen(request, timeout=10) as response:
                data = json.loads(response.read(1024*1024))
            if not isinstance(data, dict):
                return False, {}, 0
            return bool(data.get('ok')), data.get('result', {}), data.get('error_code', 0)
        except urllib.error.HTTPError as exc:
            code = exc.code
            exc.close()
            return False, {}, code
        except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException):
            return False, {}, 0

    def test(self):
        ok, _, code = self._request('getMe')
        if ok:
            return True, 'Связь с Telegram работает'
        return False, 'Неверный токен Telegram' if code in (401, 404) else 'Telegram недоступен: нет сети или ответа'

    def send(self, text, photo=None):
        if photo is not None and not isinstance(photo, bytes):
            raise ValueError('Фото должно быть JPEG в байтах')
        raw = str(text)
        if self.token:
            raw = raw.replace(self.token, '***')
        safe = html.escape(raw[:1024 if photo is not None else 4096])
        success = bool(self.chats)
        for chat in self.chats:
            fields = dict(chat_id=chat, parse_mode='HTML')
            fields['text' if photo is None else 'caption'] = safe
            ok, _, _ = self._request('sendMessage' if photo is None else 'sendPhoto', fields, photo)
            if not ok:
                self._log('Telegram: не удалось отправить уведомление')
            success = success and ok
        return success


class Email:
    """SMTP transport: the text and, when given, the event snapshot as a JPEG attachment."""

    def __init__(self, host, port=587, user='', password='', sender='', to=(), secure=False, starttls=True, log=print):
        self.host = str(host or '').strip()
        self.port = int(port or 587)
        self.user = str(user or '')
        self.password = str(password or '')
        self.sender = str(sender or self.user or '')
        self.to = tuple(str(t) for t in (to if isinstance(to, (list, tuple)) else [to]) if str(t).strip())
        self.secure = bool(secure)
        self.starttls = bool(starttls) and not self.secure
        self.log = log
        if not self.host or not self.to:
            raise ValueError('Почта: нужен сервер и хотя бы один получатель')

    def _log(self, text):
        try:
            self.log(text)
        except Exception:
            pass

    def _connect(self):
        if self.secure:
            return smtplib.SMTP_SSL(self.host, self.port, timeout=15)
        client = smtplib.SMTP(self.host, self.port, timeout=15)
        if self.starttls:
            try:
                client.starttls()
            except smtplib.SMTPException:
                pass
        return client

    def _message(self, text, photo=None):
        msg = email.message.EmailMessage()
        msg['Subject'] = 'Rack Rec'
        msg['From'] = self.sender or ('rackrec@' + self.host)
        msg['To'] = ', '.join(self.to)
        msg.set_content(str(text)[:4096])
        if photo:
            msg.add_attachment(bytes(photo), maintype='image', subtype='jpeg', filename='event.jpg')
        return msg

    def test(self):
        try:
            client = self._connect()
            try:
                if self.user:
                    client.login(self.user, self.password)
            finally:
                client.quit()
            return True, 'Почтовый сервер отвечает'
        except smtplib.SMTPAuthenticationError:
            return False, 'Почтовый сервер не принял логин или пароль'
        except (smtplib.SMTPException, OSError) as exc:
            return False, 'Почта недоступна: ' + str(exc)[:120]

    def send(self, text, photo=None, context=None):
        if photo is not None and not isinstance(photo, bytes):
            raise ValueError('Фото должно быть JPEG в байтах')
        try:
            client = self._connect()
            try:
                if self.user:
                    client.login(self.user, self.password)
                client.send_message(self._message(text, photo))
            finally:
                try:
                    client.quit()
                except Exception:
                    pass
            return True
        except smtplib.SMTPAuthenticationError:
            self._log('Почта: сервер не принял логин или пароль')
        except (smtplib.SMTPException, OSError) as exc:
            self._log('Почта: не удалось отправить (' + type(exc).__name__ + ')')
        return False


class Webhook:
    """HTTP transport: a JSON POST with the text, the event fields and an optional snapshot."""

    def __init__(self, url, headers=None, log=print):
        self.url = str(url or '').strip()
        parsed = urllib.parse.urlsplit(self.url)
        if parsed.scheme not in ('http', 'https') or not parsed.netloc or parsed.username or parsed.fragment:
            raise ValueError('Webhook: нужен полный адрес http:// или https://')
        self.headers = {}
        for key, value in (headers if isinstance(headers, dict) else {}).items():
            key, value = str(key).strip()[:64], str(value)[:512]
            if key and value and not re.search(r'[\r\n]', key + value):
                self.headers[key] = value
        self.log = log

    def _log(self, text):
        try:
            self.log(text)
        except Exception:
            pass

    def _payload(self, text, photo=None, context=None):
        data = {'text': str(text)[:4096], 'source': 'rackrec', 'time': datetime.now().isoformat(timespec='seconds')}
        for key, value in (context or {}).items():
            if isinstance(value, (str, int, float, bool)) or value is None:
                data[str(key)[:40]] = value if not isinstance(value, str) else value[:400]
        if photo:
            data['photo'] = base64.b64encode(bytes(photo)).decode('ascii')
        return data

    def test(self):
        try:
            request = urllib.request.Request(self.url, data=json.dumps({'text': 'Rack Rec: проверка связи', 'source': 'rackrec'}).encode(),
                                             headers={'Content-Type': 'application/json', **self.headers}, method='POST')
            with urllib.request.urlopen(request, timeout=15) as response:
                response.read(4096)
            return True, 'Webhook отвечает'
        except urllib.error.HTTPError as exc:
            code = exc.code
            exc.close()
            return False, f'Webhook вернул ошибку {code}'
        except (urllib.error.URLError, OSError, ValueError):
            return False, 'Webhook недоступен: нет сети или ответа'

    def send(self, text, photo=None, context=None):
        try:
            request = urllib.request.Request(self.url, data=json.dumps(self._payload(text, photo, context)).encode(),
                                             headers={'Content-Type': 'application/json', **self.headers}, method='POST')
            with urllib.request.urlopen(request, timeout=15) as response:
                response.read(4096)
            return True
        except urllib.error.HTTPError as exc:
            exc.close()
            self._log('Webhook: сервер вернул ошибку')
        except (urllib.error.URLError, OSError, ValueError):
            self._log('Webhook: не удалось отправить')
        return False


RETRY_WAITS = (0, 3, 9)          # seconds before the second and the third attempt

EVENT_KINDS = ('motion', 'offline', 'system', 'object', 'alarm')


def transport(kind, spec, log=print):
    """-> a transport object for one channel, or None if it is not configured."""
    try:
        if kind == 'telegram':
            if not spec.get('token') or not spec.get('chats'):
                return None
            return Telegram(spec.get('token'), spec.get('chats'), log=log)
        if kind == 'email':
            if not spec.get('host') or not spec.get('to'):
                return None
            return Email(spec.get('host'), spec.get('port') or 587, spec.get('user') or '', spec.get('password') or '',
                         spec.get('sender') or '', spec.get('to') or [], bool(spec.get('secure')), bool(spec.get('starttls', True)), log=log)
        if kind == 'webhook':
            if not spec.get('url'):
                return None
            return Webhook(spec.get('url'), spec.get('headers') or {}, log=log)
    except Exception:
        return None
    return None


class Notifier:
    def __init__(self, get_settings, log=print):
        self.get_settings, self.log = get_settings, log
        self._queue = queue.Queue(maxsize=100)
        self._lock = threading.Lock()
        self._last = {}
        self._closed = threading.Event()
        self.deliveries = collections.deque(maxlen=100)
        self.on_delivery = None          # the journal of actions listens here
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def channels(self, settings):
        """the enabled channels: telegram, email, webhook"""
        out = []
        telegram = settings.get('telegram') or {}
        if telegram.get('enabled') and telegram.get('token') and telegram.get('chats'):
            out.append(('telegram', telegram))
        email = settings.get('email') or {}
        if email.get('enabled') and email.get('host') and email.get('to'):
            out.append(('email', email))
        webhook = settings.get('webhook') or {}
        if webhook.get('enabled') and webhook.get('url'):
            out.append(('webhook', webhook))
        return out

    @staticmethod
    def _quiet(intervals, hour):
        for interval in intervals or []:
            try:
                start, end = map(float, interval)
                if not (0 <= start <= 24 and 0 <= end <= 24):
                    continue
                if start == end or (start <= hour < end if start < end else hour >= start or hour < end):
                    return True
            except (TypeError, ValueError):
                continue
        return False

    # ---- a channel may have its own rule: which events, which cameras, which quiet hours
    @staticmethod
    def _wants(rule, notify, kind):
        """does this channel want this kind of event? its own rule wins over the general one"""
        events = rule.get('events')
        if isinstance(events, dict):
            return bool(events.get(kind, False))
        if isinstance(events, (list, tuple)):
            return kind in events
        return bool(notify.get(kind, kind in ('system', 'object', 'alarm')))

    @staticmethod
    def _quiet_hours(rule, notify):
        """its own quiet hours (even an empty list = none), or the general ones"""
        hours = rule.get('quiet')
        return hours if isinstance(hours, list) else (notify.get('quiet') or [])

    @staticmethod
    def _camera_ok(rule, cam_id, kind):
        """its own list of cameras; empty = all of them. A problem of the recorder has no camera"""
        cams = rule.get('cameras')
        if kind == 'system' or not isinstance(cams, list) or not cams:
            return True
        return str(cam_id) in {str(c) for c in cams}

    def event(self, ev, cam_name='', jpeg=None):
        try:
            settings = copy.deepcopy(self.get_settings())
            notify = settings.get('notify') or {}
            rules = notify.get('rules') or {}
            kind = ev.get('kind')
            if kind not in EVENT_KINDS:
                return
            channels = self.channels(settings)
            if not channels:
                return
            now = datetime.now()
            hour = now.hour + now.minute/60
            cam_id = str(ev.get('cam', ''))
            label = {'motion': 'Движение', 'offline': 'Камера недоступна', 'system': 'Регистратор', 'object': str(ev.get('text') or 'Объект'), 'alarm': '🚨 Тревога'}[kind]
            text = label + (': ' + str(cam_name) if cam_name else '')
            if ev.get('text') and kind not in ('system', 'object', 'alarm'):
                text += '\n' + str(ev['text'])
            elif kind == 'system':
                text = '⚠️ ' + str(ev.get('text', ''))
            context = {'kind': kind, 'camera': str(cam_name or ''), 'cam': cam_id, 'time': int(ev.get('t') or 0)}
            key_kind = kind if kind not in ('system', 'object') else kind + ':' + str(ev.get('text', ''))[:60]
            with self._lock:
                moment = time.monotonic()
                if self._closed.is_set():
                    return
                for channel, spec in channels:
                    rule = rules.get(channel) or {}
                    if not isinstance(rule, dict):
                        rule = {}
                    if not self._wants(rule, notify, kind):
                        continue
                    if kind != 'alarm' and self._quiet(self._quiet_hours(rule, notify), hour):   # an alarm is never silenced
                        continue
                    if not self._camera_ok(rule, cam_id, kind):
                        continue
                    key = (channel, cam_id, key_kind)
                    if moment - self._last.get(key, float('-inf')) < 60:
                        continue
                    try:
                        self._queue.put_nowait((channel, spec, text, jpeg, context))
                    except queue.Full:
                        return
                    self._last[key] = moment
                # Bound anti-spam memory when camera ids change over time.
                self._last = {k: t for k, t in self._last.items() if moment-t < 60}
        except Exception:
            self._log('Уведомление: не удалось подготовить')

    def _log(self, message):
        try:
            self.log(message)
        except Exception:
            pass

    def _run(self):
        while not self._closed.is_set() or not self._queue.empty():
            try:
                channel, spec, text, photo, context = self._queue.get(timeout=.2)
            except queue.Empty:
                continue
            try:
                self._deliver(channel, spec, text, photo, context)
            except Exception:
                self._log('Уведомление: ' + channel + ' — сбой отправки')
            finally:
                self._queue.task_done()

    def _deliver(self, channel, spec, text, photo, context):
        """one message to one channel, with retries: a failed attempt is not lost"""
        sender = transport(channel, spec, log=self.log)
        if sender is None:
            return
        ok = False
        error = ''
        for attempt, wait in enumerate(RETRY_WAITS):
            if wait and not self._closed.is_set():
                time.sleep(wait)
            try:
                ok = bool(sender.send(text, photo, context) if channel != 'telegram' else sender.send(text, photo))
            except Exception as exc:
                ok, error = False, type(exc).__name__
            if ok:
                break
            error = error or 'не отправлено'
        entry = {'t': int(time.time()), 'channel': channel, 'ok': bool(ok), 'error': '' if ok else error,
                 'text': str(text)[:120], 'cam': str((context or {}).get('cam') or '')}
        with self._lock:
            self.deliveries.appendleft(entry)
        if self.on_delivery:
            try:
                self.on_delivery(dict(entry))
            except Exception:
                pass
        if not ok:
            self._log('Уведомление: ' + channel + ' — ' + error)

    def recent(self, limit=50):
        with self._lock:
            return list(self.deliveries)[:max(1, min(100, int(limit or 50)))]

    def send(self, channels, text, photo=None, context=None):
        """a message of its own (a rule of action): to the given channels only"""
        try:
            specs = dict(self.channels(copy.deepcopy(self.get_settings())))
            sent = 0
            with self._lock:
                for channel in channels or []:
                    spec = specs.get(channel)
                    if spec is None:
                        continue
                    try:
                        self._queue.put_nowait((channel, spec, str(text)[:4096], photo, dict(context or {})))
                    except queue.Full:
                        return False
                    sent += 1
            return sent > 0
        except Exception:
            self._log('Уведомление: не удалось отправить')
            return False

    def flush(self, timeout=15):
        deadline = time.monotonic()+timeout
        with self._queue.all_tasks_done:
            while self._queue.unfinished_tasks:
                remaining = deadline-time.monotonic()
                if remaining <= 0:
                    return False
                self._queue.all_tasks_done.wait(remaining)
        return True

    def close(self, timeout=15):
        with self._lock:
            self._closed.set()
        if self._thread is not threading.current_thread():
            self._thread.join(timeout)
        return not self._thread.is_alive()
