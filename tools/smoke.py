"""Smoke test: starts a server on temporary data and a free port, walks the API.
Parts that need ffmpeg (snapshot, live HLS) run only if ffmpeg exists (inside the Docker image it does); otherwise they print SKIP.
    python tools/smoke.py            # exit code 0 = OK
"""
import http.cookiejar, json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = []


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


def free_port():
    s = socket.socket(); s.bind(('127.0.0.1', 0)); p = s.getsockname()[1]; s.close(); return p


tmp = tempfile.mkdtemp(prefix='rr-smoke-')
port = free_port()
env = dict(os.environ, RR_DATA=os.path.join(tmp, 'data'), RR_REC=os.path.join(tmp, 'rec'), RR_LIVE=os.path.join(tmp, 'live'),
           RR_PORT=str(port), RR_AUTOSEARCH='0', RR_BIND='127.0.0.1', RR_WEB=os.path.join(ROOT, 'web'), PYTHONUNBUFFERED='1')
proc = subprocess.Popen([sys.executable, '-m', 'rackrec'], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
BASE = f'http://127.0.0.1:{port}'
jar = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def call(method, path, body=None, raw=False, opener=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Content-Type': 'application/json'} if body is not None else {})
    try:
        r = (opener or op).open(req, timeout=60)
        data = r.read()
        return r.status, (data if raw else json.loads(data.decode() or '{}'))
    except urllib.error.HTTPError as e:
        data = e.read()
        try:
            return e.code, json.loads(data.decode())
        except ValueError:
            return e.code, {}


try:
    for _ in range(50):
        try:
            urllib.request.urlopen(BASE + '/api/state', timeout=1); break
        except Exception:
            time.sleep(0.2)
    c, s = call('GET', '/api/state')
    check('state: версия и первый запуск', c == 200 and s.get('setupNeeded') is True and s.get('authed') is False and 'cameras' not in s)
    ffmpeg = bool(shutil.which('ffmpeg'))

    check('до входа камеры закрыты', call('GET', '/api/cameras/test')[0] in (401, 404) and call('POST', '/api/cameras', {})[0] == 401)
    check('короткий пароль отклонён', call('POST', '/api/setup', {'password': 'abc'})[0] == 400)
    c, _ = call('POST', '/api/setup', {'password': 'correct horse'})
    check('пароль задан, сессия выдана', c == 200 and any(x.name == 'rr_session' for x in jar))
    check('повторный setup запрещён', call('POST', '/api/setup', {'password': 'another one!'})[0] == 409)

    anon = urllib.request.build_opener()
    check('вход с неверным паролем', call('POST', '/api/login', {'password': 'nope nope'}, opener=anon)[0] == 401)
    check('вход с верным паролем', call('POST', '/api/login', {'password': 'correct horse'}, opener=anon)[0] == 200)
    # CSRF: чужой Origin
    req = urllib.request.Request(BASE + '/api/logout', method='POST', data=b'{}', headers={'Origin': 'http://evil.example', 'Content-Type': 'application/json'})
    try:
        urllib.request.urlopen(req, timeout=5); csrf = 200
    except urllib.error.HTTPError as e:
        csrf = e.code
    check('запрос с чужого сайта отклонён', csrf == 403)

    c, s = call('GET', '/api/state')
    check('state после входа', c == 200 and s['authed'] and s['cameras'] == [] and 'ffmpeg' in s and s['disk'])

    # validation
    check('адрес file:// отклонён', call('POST', '/api/cameras', {'name': 'x', 'url': 'file:///etc/passwd'})[0] == 400)
    check('адрес http:// отклонён', call('POST', '/api/cameras', {'name': 'x', 'url': 'http://192.0.2.1/'})[0] == 400)
    check('пустое имя отклонено', call('POST', '/api/cameras', {'name': '', 'url': 'rtsp://192.0.2.1/s'})[0] == 400)

    # camera that does not exist: probe fails -> canForce; force adds it; password never leaves the server
    c, r = call('POST', '/api/cameras', {'name': 'Тест', 'url': 'rtsp://admin:S3cret!@192.0.2.55:554/live', 'transport': 'tcp'})
    if ffmpeg:
        check('недоступная камера: ошибка + canForce', c == 200 and r.get('ok') is False and r.get('canForce'), str(r))
        check('в ошибке нет пароля', 'S3cret' not in json.dumps(r))
    c, r = call('POST', '/api/cameras', {'name': 'Тест', 'url': 'rtsp://admin:S3cret!@192.0.2.55:554/live', 'force': True})
    cam = r.get('camera', {})
    check('камера добавлена (force)', c == 200 and cam.get('id') and cam['url'] == 'rtsp://192.0.2.55:554/live' and cam['user'] == 'admin' and cam['hasPassword'])
    c, s = call('GET', '/api/state')
    check('пароль не уходит в браузер', 'S3cret' not in json.dumps(s))
    c, r = call('PUT', '/api/cameras/' + cam['id'], {'name': 'Двор', 'url': 'rtsp://192.0.2.55:554/live', 'user': 'admin', 'password': ''})
    check('переименование с пустым паролем сохраняет пароль', c == 200 and r['camera']['hasPassword'] and r['camera']['name'] == 'Двор')
    cfg = json.load(open(os.path.join(tmp, 'data', 'config.json'), encoding='utf-8'))
    check('пароль камеры лежит в config.json', cfg['cameras'][0]['password'] == 'S3cret!')
    c, _ = call('DELETE', '/api/cameras/' + cam['id'])
    check('камера удалена', c == 200 and call('GET', '/api/state')[1]['cameras'] == [])

    # demo camera: full path through ffmpeg
    c, r = call('POST', '/api/cameras', {'name': 'Демо', 'url': 'demo://test'})
    demo = r.get('camera', {})
    check('демо-камера добавлена', c == 200 and demo.get('demo') and demo.get('codec') == 'h264')
    if ffmpeg:
        c, jpg = call('GET', f'/api/cameras/{demo["id"]}/snapshot.jpg', raw=True)
        check('снимок: JPEG', c == 200 and jpg[:3] == b'\xff\xd8\xff' and len(jpg) > 2000, str(len(jpg)))
        t0 = time.time()
        c, r = call('POST', f'/api/cameras/{demo["id"]}/live')
        check('живой просмотр стартует', c == 200 and r.get('url'), f'{c} {r}')
        if c == 200:
            c, pl = call('GET', r['url'], raw=True)
            seg = [l for l in pl.decode().splitlines() if l.endswith('.ts')]
            check('HLS-плейлист со сегментами', c == 200 and b'#EXTM3U' in pl and seg)
            if seg:
                c, data = call('GET', '/live/' + demo['id'] + '/' + seg[0], raw=True)
                check('HLS-сегмент: MPEG-TS', c == 200 and data[:1] == b'\x47' and len(data) > 1000, f'{c} {len(data)}')
            check('HLS без входа закрыт', call('GET', r['url'], raw=True, opener=urllib.request.build_opener())[0] == 401)
            print(f'     (запуск потока занял {time.time() - t0:.1f} с)')
            c, s = call('GET', '/api/state')
            check('в state видно, что поток идёт', s['cameras'][0]['live'] is True)
            c, r2 = call('POST', f'/api/cameras/{demo["id"]}/live', {'quality': 'sub'})
            check('лёгкий поток без sub — отдаётся основной', c == 200 and r2.get('quality') == 'main' and r2['url'] == r['url'], str(r2))
            check('HLS: чужой формат адреса — 404', call('GET', '/live/' + demo['id'] + '-x/index.m3u8', raw=True)[0] == 404)
            call('POST', f'/api/cameras/{demo["id"]}/live/stop')
            time.sleep(0.5)
            check('поток остановлен', call('GET', '/api/state')[1]['cameras'][0]['live'] is False)
    else:
        print('SKIP снимок и живой просмотр: на этой машине нет ffmpeg (проверяется внутри контейнера)')

    c, d = call('GET', '/api/discover')
    check('поиск: состояние, сети и шаблоны марок', c == 200 and d['running'] is False and isinstance(d['items'], list) and any('Dahua' in t['name'] for t in d['templates']))
    check('поиск: чужая публичная сеть отклонена', call('POST', '/api/discover/start', {'cidrs': ['8.8.8.0/24']})[1].get('ok') is False)
    check('опознание: нужен IP цифрами', call('POST', '/api/discover/identify', {'ip': 'cam.local'})[1].get('ok') is False)
    check('опознание: публичный адрес запрещён', call('POST', '/api/discover/identify', {'ip': '8.8.8.8'})[1].get('ok') is False)
    check('поиск закрыт без входа', call('GET', '/api/discover', opener=urllib.request.build_opener())[0] == 401)
    c, r = call('POST', '/api/cameras', {'name': 'С превью', 'url': 'demo://test', 'sub': 'rtsp://192.0.2.9:554/s2', 'force': True})
    check('камера с лёгким потоком сохраняет sub', c == 200 and r['camera']['sub'] == 'rtsp://192.0.2.9:554/s2', str(r))

    c, r = call('PUT', '/api/settings', {'searchNets': ['198.51.100.0/24']})
    check('настройки: частная сеть поиска сохранена', r.get('ok') and r['settings']['searchNets'] == ['198.51.100.0/24'], str(r))
    check('настройки: публичная сеть отклонена', call('PUT', '/api/settings', {'searchNets': ['8.8.8.0/24']})[1].get('ok') is False)
    c, d = call('GET', '/api/discover')
    check('автопоиск: в сетях есть сохранённая', '198.51.100.0/24' in d['auto'], str(d.get('auto')))
    check('state: настройки отдаются', call('GET', '/api/state')[1]['settings']['searchNets'] == ['198.51.100.0/24'])
    check('активация неизвестного адреса отклонена', call('POST', '/api/discover/activate', {'ip': '198.51.100.5', 'password': 'Abcdefgh1'})[1].get('ok') is False)
    demo_id = [c for c in call('GET', '/api/state')[1]['cameras'] if c['demo']][0]['id']
    check('демо-камеру не перезагружаем', call('POST', '/api/cameras/' + demo_id + '/reboot')[1].get('ok') is False)
    c, r = call('PUT', '/api/cameras/' + demo_id, {'name': 'Демо', 'enabled': False})
    check('камеру можно выключить, остальное не теряется', c == 200 and r['camera']['enabled'] is False and r['camera']['url'] == 'demo://test', str(r))

    check('архив: срок хранения проверяется', call('PUT', '/api/settings', {'keepDays': 0})[1].get('ok') is False)
    check('архив: срок хранения сохраняется', call('PUT', '/api/settings', {'keepDays': 7, 'minFreePct': 5})[1].get('ok')
          and call('GET', '/api/state')[1]['settings']['keepDays'] == 7)
    check('камера: неизвестный режим записи отклонён', call('POST', '/api/cameras', {'name': 'x', 'url': 'demo://test', 'record': 'always'})[0] == 400)
    if ffmpeg:
        c, r = call('POST', '/api/cameras', {'name': 'Пишущая', 'url': 'demo://test', 'record': 'continuous'})
        rid = r['camera']['id']
        segs, t0 = [], time.time()
        while time.time() - t0 < 40:
            segs = call('GET', f'/api/archive/{rid}')[1].get('segments', [])
            if segs and segs[-1]['end'] - segs[-1]['start'] > 7:
                break
            time.sleep(1)
        check('запись: появился кусок архива', bool(segs), f'{time.time() - t0:.0f} с')
        st = call('GET', '/api/state')[1]
        check('запись: в state камера пишет', [x for x in st['cameras'] if x['id'] == rid][0]['rec'].get('state') == 'recording')
        if segs:
            check('архив: день в списке', time.strftime('%Y-%m-%d') in call('GET', f'/api/archive/{rid}/days')[1]['days'])
            check('архив: шкала дня не пустая', call('GET', f'/api/archive/{rid}')[1]['timeline'])
            req = urllib.request.Request(BASE + '/rec/' + segs[0]['file'], headers={'Range': 'bytes=0-99'})
            r = op.open(req, timeout=10)
            body = r.read()
            check('архив: файл отдаётся частями (Range, перемотка)', r.status == 206 and len(body) == 100 and r.headers['Content-Range'].startswith('bytes 0-99/'))
            check('архив: файл без входа закрыт', call('GET', '/rec/' + segs[0]['file'], raw=True, opener=urllib.request.build_opener())[0] == 401)
            check('архив: выход из папки закрыт', call('GET', '/rec/' + rid + '/..%2F..%2Fconfig.json', raw=True)[0] == 404)
            s0 = segs[0]['start']
            c, clipb = call('GET', f'/api/archive/{rid}/clip?from={s0 + 1}&to={s0 + 5}', raw=True)
            check('архив: отрезок скачивается одним MP4', c == 200 and clipb[4:8] == b'ftyp' and len(clipb) > 1000, f'{c} {clipb[:40]!r}')
            c, r = call('POST', '/api/shares', {'cam': rid, 'from': s0 + 1, 'to': s0 + 5, 'hours': 1})
            anon = urllib.request.build_opener()
            check('ссылка: создана', c == 200 and r.get('url', '').startswith('/s/'), str(r))
            if r.get('url'):
                c, page = call('GET', r['url'], raw=True, opener=anon)
                check('ссылка: страница открывается без входа', c == 200 and b'<video' in page)
                c, vid = call('GET', r['url'] + '/clip.mp4', raw=True, opener=anon)
                check('ссылка: ролик отдаётся без входа', c == 200 and vid[4:8] == b'ftyp', f'{c}')
                check('ссылка: поддельная — 404', call('GET', r['url'][:-4] + '0000', raw=True, opener=anon)[0] == 404)
                sid = r['url'][3:15]
                call('DELETE', '/api/shares/' + sid)
                check('ссылка: после отзыва не открывается', call('GET', r['url'], raw=True, opener=anon)[0] == 404)
            c, r = call('POST', '/api/locks', {'cam': rid, 'from': s0, 'to': s0 + 3, 'note': 'тест'})
            check('закрепление: создано и видно', c == 200 and any(x['id'] == r['lock']['id'] for x in call('GET', f'/api/locks?cam={rid}')[1]['locks']))
            call('DELETE', '/api/locks/' + r['lock']['id'])
            check('закрепление: снято', call('GET', f'/api/locks?cam={rid}')[1]['locks'] == [])
            check('архив: пустой отрезок — понятная ошибка', call('GET', f'/api/archive/{rid}/clip?from={s0 + 5}&to={s0 + 1}')[0] == 400)
        call('PUT', f'/api/cameras/{rid}', {'record': 'off'})
        time.sleep(2)
        check('запись: выключение останавливает', [x for x in call('GET', '/api/state')[1]['cameras'] if x['id'] == rid][0]['rec'].get('state') == 'off')
    else:
        print('SKIP запись и архив: на этой машине нет ffmpeg (проверяется внутри контейнера)')

    # Telegram settings: token checked, kept, never returned
    check('telegram: кривой токен отклонён', call('PUT', '/api/settings', {'telegram': {'token': 'nope', 'chats': '123456'}})[1].get('ok') is False)
    check('telegram: кривой ID чата отклонён', call('PUT', '/api/settings', {'telegram': {'token': '123456789:' + 'A' * 35, 'chats': 'вася'}})[1].get('ok') is False)
    c, r = call('PUT', '/api/settings', {'telegram': {'token': '123456789:' + 'B' * 35, 'chats': '123456, -100987654', 'enabled': True},
                                         'notify': {'motion': True, 'offline': False, 'quiet': [[23, 7]]}})
    st = call('GET', '/api/state')[1]['settings']
    check('telegram: сохранено, токен в браузер не уходит', r.get('ok') and st['telegram']['hasToken'] and st['telegram']['chats'] == ['123456', '-100987654']
          and 'BBBBBBBB' not in json.dumps(st) and st['notify']['quiet'] == [[23, 7]], str(st.get('telegram')))
    call('PUT', '/api/settings', {'telegram': {'chats': '123456', 'enabled': False}})
    check('telegram: пустой токен при сохранении не стирает сохранённый', call('GET', '/api/state')[1]['settings']['telegram']['hasToken'])
    c, r = call('POST', '/api/cameras', {'name': 'Маска', 'url': 'demo://test', 'motion': {'source': 'video', 'sens': 4, 'mask': [[0.1, 0.1, 0.3, 0.2], [0.9, 0.9, 0.5, 0.5]]}})
    mk = r.get('camera', {}).get('motion', {})
    check('маска движения сохраняется и обрезается по кадру', c == 200 and mk.get('mask') == [[0.1, 0.1, 0.3, 0.2], [0.9, 0.9, 0.1, 0.1]], str(mk))
    check('маска: мусор отклонён', call('PUT', f"/api/cameras/{r['camera']['id']}", {'motion': {'source': 'video', 'mask': [['a', 1, 2, 3]]}})[0] == 400)
    call('DELETE', f"/api/cameras/{r['camera']['id']}")
    sch = {'default': 'motion', 'rules': [{'days': [0, 1, 2, 3, 4], 'from': '08:00', 'to': '20:00', 'mode': 'continuous'}]}
    c, r = call('POST', '/api/cameras', {'name': 'Расписание', 'url': 'demo://test', 'record': 'schedule', 'schedule': sch})
    check('расписание записи сохраняется с описанием', c == 200 and r['camera']['schedule'] == sch and r['camera']['scheduleText'], str(r)[:300])
    sid = r.get('camera', {}).get('id')
    check('расписание: кривое время отклонено', call('PUT', f'/api/cameras/{sid}', {'record': 'schedule', 'schedule': {'default': 'off', 'rules': [{'days': [1], 'from': '25:00', 'to': '10:00', 'mode': 'off'}]}})[0] == 400)
    c, r = call('PUT', f'/api/cameras/{sid}', {'record': 'continuous'})
    check('расписание снимается при переходе на «постоянно»', c == 200 and r['camera']['schedule'] is None and r['camera']['record'] == 'continuous', str(r)[:300])
    call('DELETE', f'/api/cameras/{sid}')
    check('камера: неизвестный детектор отклонён', call('POST', '/api/cameras', {'name': 'x', 'url': 'demo://test', 'motion': {'source': 'magic'}})[0] == 400)
    check('события: список отдаётся', call('GET', '/api/events')[0] == 200)
    c, sy = call('GET', '/api/system')
    check('состояние регистратора отдаётся', c == 200 and 'usage' in sy and isinstance(sy.get('problems'), list))
    check('проблемы приходят в state', isinstance(call('GET', '/api/state')[1].get('problems'), list))
    demo_any = [x for x in call('GET', '/api/state')[1]['cameras'] if x['demo']]
    if demo_any:
        check('PTZ: у демо-камеры нет поворота', call('GET', f"/api/cameras/{demo_any[0]['id']}/ptz")[1].get('ptz') is False)
    check('ссылки: без входа список закрыт', call('GET', '/api/shares', opener=urllib.request.build_opener())[0] == 401)
    check('ссылка: мусорный адрес — 404', call('GET', '/s/abc', raw=True, opener=urllib.request.build_opener())[0] == 404)
    check('события: без входа закрыты', call('GET', '/api/events', opener=urllib.request.build_opener())[0] == 401)
    check('события: чужой снимок — 404', call('GET', '/api/events/0123456789ab/snap.jpg', raw=True)[0] == 404)
    if ffmpeg:
        c, r = call('POST', '/api/cameras', {'name': 'Движение', 'url': 'demo://test', 'record': 'motion', 'motion': {'source': 'video', 'sens': 8}})
        mid = r['camera']['id']
        evs, t0 = [], time.time()
        while time.time() - t0 < 40:
            evs = call('GET', f'/api/events?cam={mid}&kinds=motion')[1]['events']
            if evs:
                break
            time.sleep(1)
        check('движение: детектор создал событие', bool(evs), f'{time.time() - t0:.0f} с')
        if evs:
            time.sleep(1)
            evs = call('GET', f'/api/events?cam={mid}&kinds=motion')[1]['events']
            check('движение: у события есть снимок', evs[0]['snap'] and call('GET', f"/api/events/{evs[0]['id']}/snap.jpg", raw=True)[1][:3] == b'\xff\xd8\xff')
            st = [x for x in call('GET', '/api/state')[1]['cameras'] if x['id'] == mid][0]
            check('движение: в state детектор следит', st['motionState'].get('state') == 'watching' and st['record'] == 'motion', str(st['motionState']))
            check('движение: режим «по движению» пишет', st['rec'].get('state') == 'recording', str(st['rec']))
            check('архив: события дня приходят со шкалой', any(e['id'] == evs[0]['id'] for e in call('GET', f'/api/archive/{mid}')[1]['events']))
        call('DELETE', f'/api/cameras/{mid}')
    else:
        print('SKIP движение: на этой машине нет ffmpeg (проверяется внутри контейнера)')

    check('статика: index.html', call('GET', '/', raw=True)[0] == 200)
    check('статика: app.js', call('GET', '/app.js', raw=True)[0] == 200)
    check('статика: выход из web закрыт', call('GET', '/..%2f..%2frackrec/server.py', raw=True)[0] == 404)
    check('статика: manifest', call('GET', '/manifest.json', raw=True)[0] == 200)
finally:
    proc.terminate()
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()
    out = proc.stdout.read().decode(errors='replace') if proc.stdout else ''
    if 'Traceback' in out:
        fails.append('Traceback в логе сервера')
        print(out[-2500:])
    shutil.rmtree(tmp, ignore_errors=True)

print('\nВСЁ OK' if not fails else f'\nПРОВАЛЕНО: {len(fails)}: ' + '; '.join(fails))
sys.exit(1 if fails else 0)
