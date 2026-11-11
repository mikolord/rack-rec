"""Telegram transport and a bounded, single-worker notification queue."""
import copy
from datetime import datetime
import html
import http.client
import json
import queue
import re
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


class Notifier:
    def __init__(self, get_settings, log=print):
        self.get_settings, self.log = get_settings, log
        self._queue = queue.Queue(maxsize=100)
        self._lock = threading.Lock()
        self._last = {}
        self._closed = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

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

    def event(self, ev, cam_name='', jpeg=None):
        try:
            settings = copy.deepcopy(self.get_settings())
            telegram, notify = settings.get('telegram', {}), settings.get('notify', {})
            kind = ev.get('kind')
            if kind not in ('motion', 'offline', 'system', 'object', 'alarm') or not notify.get(kind, kind in ('system', 'object', 'alarm')) or not telegram.get('enabled'):
                return
            if not telegram.get('token') or not telegram.get('chats'):
                return
            now = datetime.now()
            if kind != 'alarm' and self._quiet(notify.get('quiet'), now.hour + now.minute/60):   # an alarm is never silenced
                return
            key = (str(ev.get('cam', '')), kind if kind not in ('system', 'object') else kind + ':' + str(ev.get('text', ''))[:60])
            label = {'motion': 'Движение', 'offline': 'Камера недоступна', 'system': 'Регистратор', 'object': str(ev.get('text') or 'Объект'), 'alarm': '🚨 Тревога'}[kind]
            text = label + (': ' + str(cam_name) if cam_name else '')
            if ev.get('text') and kind not in ('system', 'object', 'alarm'):
                text += '\n' + str(ev['text'])
            elif kind == 'system':
                text = '⚠️ ' + str(ev.get('text', ''))
            with self._lock:
                moment = time.monotonic()
                if self._closed.is_set() or moment - self._last.get(key, float('-inf')) < 60:
                    return
                try:
                    self._queue.put_nowait((telegram, text, jpeg))
                except queue.Full:
                    return
                self._last[key] = moment
                # Bound anti-spam memory when camera ids change over time.
                self._last = {k: t for k, t in self._last.items() if moment-t < 60}
        except Exception:
            self._log('Telegram: не удалось подготовить уведомление')

    def _log(self, message):
        try:
            self.log(message)
        except Exception:
            pass

    def _run(self):
        while not self._closed.is_set() or not self._queue.empty():
            try:
                settings, text, photo = self._queue.get(timeout=.2)
            except queue.Empty:
                continue
            try:
                Telegram(settings.get('token'), settings.get('chats'), log=self.log).send(text, photo)
            except Exception:
                self._log('Telegram: не удалось отправить уведомление')
            finally:
                self._queue.task_done()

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
