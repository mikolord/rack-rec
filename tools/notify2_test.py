"""Каналы уведомлений: почта и webhook — проверка настроек, секретов, отправки и журнала доставок.

    python tools/notify2_test.py
"""
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from srvtest import TestServer  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rackrec import notify  # noqa: E402

fails = []


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


# ── локальный приёмник webhook
received = []


class Hook(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get('Content-Length') or 0)
        received.append((self.headers.get('X-Token'), json.loads(self.rfile.read(length) or b'{}')))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'ok')

    def log_message(self, *a):
        pass


server = HTTPServer(('127.0.0.1', 0), Hook)
threading.Thread(target=server.serve_forever, daemon=True).start()
hook_url = f'http://127.0.0.1:{server.server_port}/hook'

with TestServer() as s:
    code, r = s.call('GET', '/api/notify/settings')
    check('настройки каналов отдаются', code == 200 and 'email' in r and 'webhook' in r, (code, r))
    check('чужим закрыт вход', s.call('GET', '/api/notify/settings', anon=True)[0] == 401)

    code, r = s.call('PUT', '/api/notify/settings', {'email': {'host': 'smtp.example.com', 'port': 587, 'user': 'a@b.com',
                                                              'password': 'secret-pass', 'to': 'x@example.com', 'enabled': True}})
    check('почта сохранена', code == 200 and r.get('ok'), (code, r))
    check('пароль почты не отдаётся', r['settings']['email'].get('hasPassword') is True and 'password' not in r['settings']['email'], r)

    code, r = s.call('PUT', '/api/notify/settings', {'email': {'host': 'bad host', 'to': 'x@example.com'}})
    check('плохой сервер отклонён', code == 200 and r.get('ok') is False, (code, r))
    code, r = s.call('PUT', '/api/notify/settings', {'email': {'host': 'smtp.example.com', 'to': 'not-an-email'}})
    check('плохой получатель отклонён', r.get('ok') is False, (code, r))
    code, r = s.call('PUT', '/api/notify/settings', {'email': {'host': 'smtp.example.com', 'port': 99999, 'to': 'x@example.com'}})
    check('плохой порт отклонён', r.get('ok') is False, (code, r))

    code, r = s.call('PUT', '/api/notify/settings', {'webhook': {'url': hook_url, 'headers': 'X-Token: abc123', 'enabled': True}})
    check('webhook сохранён', code == 200 and r.get('ok'), (code, r))
    check('значения заголовков не отдаются', r['settings']['webhook'].get('headers') == ['X-Token'], r)

    code, r = s.call('PUT', '/api/notify/settings', {'webhook': {'url': 'ftp://bad'}})
    check('плохой адрес webhook отклонён', r.get('ok') is False, (code, r))

    code, r = s.call('POST', '/api/notify/test', {'channel': 'webhook', 'webhook': {'url': hook_url, 'headers': 'X-Token: abc123'}})
    check('проверка webhook прошла', code == 200 and r.get('ok'), (code, r))
    check('webhook получил запрос', len(received) == 1 and received[0][0] == 'abc123', received)

    code, r = s.call('POST', '/api/notify/test', {'channel': 'email', 'email': {'host': '127.0.0.1', 'port': 1, 'to': 'x@example.com'}})
    check('недоступная почта сообщает об ошибке', code == 200 and r.get('ok') is False, (code, r))

    code, r = s.call('GET', '/api/notify/log')
    check('журнал доставок отдаётся', code == 200 and isinstance(r.get('deliveries'), list), (code, r))

    # уведомление уходит во все включённые каналы
    code, r = s.call('GET', '/api/notify/settings')
    check('почта и webhook включены', r['email']['enabled'] and r['webhook']['enabled'], r)

server.shutdown()

# ── сам транспорт: отправка и повторы
notifier = notify.Notifier(lambda: {}, log=lambda *a: None)
delivered = []


class FakeChannel:
    def __init__(self, fail_times=0):
        self.fail_times = fail_times
        self.calls = 0

    def send(self, text, photo=None, context=None):
        self.calls += 1
        if self.calls <= self.fail_times:
            return False
        delivered.append(text)
        return True


fake = FakeChannel()
notifier._deliver('webhook', {'url': 'http://127.0.0.1:1/x'}, 'проверка', None, {'kind': 'motion'})
check('канал с ошибкой отмечен как недоставленный', notifier.recent(1)[0]['ok'] is False, notifier.recent(1))

fake = FakeChannel(fail_times=2)
real_transport, real_waits = notify.transport, notify.RETRY_WAITS
notify.transport = lambda kind, spec, log=print: fake
notify.RETRY_WAITS = (0, 0, 0)
notifier._deliver('webhook', {'url': 'http://127.0.0.1:1/x'}, 'проверка', None, {})
notify.transport, notify.RETRY_WAITS = real_transport, real_waits
check('повтор доставляет сообщение', fake.calls == 3 and delivered and delivered[-1] == 'проверка', (fake.calls, delivered))

check('email без сервера и адресата не создаётся', notify.transport('email', {}) is None)
check('webhook без адреса не создаётся', notify.transport('webhook', {}) is None)
check('telegram без токена не создаётся', notify.transport('telegram', {}) is None)

notifier.close(2)

print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: ' + str(fails))
sys.exit(bool(fails))
