"""Telegram protocol tests against a local HTTP server only."""
from datetime import datetime as RealDateTime
import http.server
import json
from pathlib import Path
import sys
import threading
import urllib.parse
from unittest.mock import patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec.notify import Notifier, Telegram

fails, calls = [], []
token = uuid.uuid4().hex


def check(name, ok):
    print(('ok   ' if ok else 'FAIL ') + name)
    if not ok:
        fails.append(name)


class API(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers['Content-Length']))
        calls.append((self.path.rsplit('/', 1)[-1], self.headers['Content-Type'], body))
        code = 401 if '/botbad/' in self.path else 200
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(dict(ok=code == 200, result={'id': 1}, description=token)).encode())


def main(api):
    logs = []
    tg = Telegram(token, ['1', '2'], api, logs.append)
    check('getMe: успешный ответ', tg.test()[0])
    check('getMe: неверный токен', Telegram('bad', [], api).test() == (False, 'Неверный токен Telegram'))
    check('sendMessage: всем чатам', tg.send('<b>камера & дверь</b>') and len(calls) == 4)
    fields = urllib.parse.parse_qs(calls[-1][2].decode())
    check('HTML экранирован', fields['text'] == ['&lt;b&gt;камера &amp; дверь&lt;/b&gt;'] and fields['parse_mode'] == ['HTML'])
    photo = b'\xff\xd8test-jpeg\xff\xd9'
    check('sendPhoto: отправка', tg.send('Фото', photo))
    body, content = calls[-1][2], calls[-1][1]
    check('multipart: поля, файл, граница', content.startswith('multipart/form-data; boundary=')
          and b'name="chat_id"' in body and b'name="caption"' in body and b'name="photo"' in body
          and b'Content-Type: image/jpeg' in body and photo in body
          and body.endswith(('--'+content.split('boundary=')[1]+'--\r\n').encode()))
    with patch('rackrec.notify.urllib.request.urlopen', side_effect=OSError('network '+token)):
        check('нет сети: понятная ошибка', not tg.test()[0] and not tg.send('test'))
    check('токен не попал в лог', token not in str(logs))
    settings = {'telegram': {'token': token, 'chats': ['1'], 'enabled': True},
                'notify': {'motion': True, 'offline': True, 'quiet': []}}
    notifier = Notifier(lambda: settings, logs.append)
    real_telegram = Telegram

    def local_transport(token, chats, log=print):
        return real_telegram(token, chats, api, log)

    try:
        with patch('rackrec.notify.Telegram', side_effect=local_transport):
            before = len(calls)
            event = dict(kind='motion', cam='cam1', text='Проверка')
            notifier.event(event, '<камера>', photo)
            notifier.event(event)
            notifier.flush()
            check('антиспам: один раз на камеру+вид', len(calls) == before+1)
            notifier.event(dict(kind='offline', cam='cam1'))
            notifier.event(dict(kind='motion', cam='cam2'))
            notifier.flush()
            check('антиспам: другая камера и вид разрешены', len(calls) == before+3)
            with patch('rackrec.notify.time.monotonic', return_value=10**12):
                notifier.event(event)
            notifier.flush()
            check('антиспам: через 60 с можно снова', len(calls) == before+4)
            settings['notify']['quiet'] = [[22, 7]]
            with patch('rackrec.notify.datetime') as clock:
                clock.now.return_value = RealDateTime(2026, 11, 7, 23)
                notifier.event(dict(kind='motion', cam='quiet'))
            notifier.flush()
            check('ночные тихие часы', len(calls) == before+4)
            check('тихие часы: границы', Notifier._quiet([[22, 7]], 22)
                  and Notifier._quiet([[22, 7]], 6.9) and not Notifier._quiet([[22, 7]], 7)
                  and Notifier._quiet([[10, 12]], 11) and not Notifier._quiet([[10, 12]], 12))
            settings['notify']['quiet'] = []
            settings['notify']['motion'] = False
            notifier.event(dict(kind='motion', cam='disabled-kind'))
            settings['telegram']['enabled'] = False
            notifier.event(dict(kind='offline', cam='disabled'))
            notifier.flush()
            check('выключенные уведомления не отправляются', len(calls) == before+4)
            settings['telegram']['enabled'] = True
            with patch('rackrec.notify.urllib.request.urlopen', side_effect=OSError(token)):
                notifier.event(dict(kind='offline', cam='no-network'))
                notifier.flush()
            check('сбой сети: поток жив, токен скрыт', notifier._thread.is_alive() and token not in str(logs))
    finally:
        check('close: поток остановлен', notifier.close())


if __name__ == '__main__':
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), API)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        main(f'http://127.0.0.1:{server.server_port}')
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: ' + '; '.join(fails))
    sys.exit(bool(fails))
