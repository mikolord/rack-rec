"""Rack Rec — HTTP server (Python standard library only; ffmpeg is the one external binary)."""
import gzip, http.server, ipaddress, json, mimetypes, os, re, secrets, shutil, signal, socketserver, sys, threading, time, traceback, urllib.parse
from concurrent.futures import ThreadPoolExecutor

from . import auth, brands, discover, ff, live, store

VERSION = '0.3.0'
DATA = os.environ.get('RR_DATA', '/data')
WEB = os.environ.get('RR_WEB', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web'))
PORT = int(os.environ.get('RR_PORT', '9996'))
REC = os.environ.get('RR_REC', os.path.join(DATA, 'recordings'))
LIVE_ROOT = os.environ.get('RR_LIVE', '/dev/shm/rackrec-live' if os.path.isdir('/dev/shm') else os.path.join(DATA, 'live'))
COOKIE = 'rr_session'
SNAP_TTL = 12                      # a snapshot younger than this is served from the cache (cameras dislike many sessions)

mimetypes.add_type('application/manifest+json', '.json')
mimetypes.add_type('text/javascript', '.js')


class App:
    def __init__(self):
        self.cfg = store.Store(DATA)
        os.makedirs(REC, exist_ok=True)
        self.snapdir = os.path.join(DATA, 'snaps')
        os.makedirs(self.snapdir, exist_ok=True)
        self.live = live.Live(LIVE_ROOT)
        self.discover = discover.Discover(self)
        self.status = {}               # camera id -> {online, checked, error}
        self.snap_locks = {}
        self.fails = {}                # ip -> [times of failed logins]
        self.started = time.time()
        threading.Thread(target=self._poll, daemon=True).start()
        threading.Thread(target=self._auto_search, daemon=True).start()

    def search_nets(self):
        """where the automatic search looks: this machine's networks + the ones the owner added + the /24 of every added camera"""
        nets = [n['cidr'] for n in discover.local_nets()] + list(self.cfg.data['settings'].get('searchNets', []))
        for c in self.cfg.cameras:
            h = urllib.parse.urlsplit(c['url']).hostname
            if h and discover.private_ip(h):
                nets.append(str(ipaddress.ip_network(h + '/24', strict=False)))
        out, total = [], 0
        for n in dict.fromkeys(nets):
            size = max(ipaddress.ip_network(n).num_addresses - 2, 1)
            if total + size <= discover.MAX_HOSTS:
                out.append(n)
                total += size
        return out

    def _auto_search(self):
        """the camera list is already filled when the owner opens it: a search shortly after start and every 6 hours"""
        time.sleep(int(os.environ.get('RR_AUTOSEARCH_DELAY', '20')))
        while True:
            if os.environ.get('RR_AUTOSEARCH', '1') == '1':
                self.discover.start(self.search_nets())
            time.sleep(6 * 3600)

    # ---- camera helpers
    def host(self, c):
        return urllib.parse.urlsplit(c['url']).hostname or ''

    def public(self, c):
        st = self.status.get(c['id'], {})
        return {'id': c['id'], 'name': c['name'], 'url': c['url'], 'host': '' if ff.is_demo(c) else self.host(c), 'sub': c.get('sub', ''), 'user': c.get('user', ''), 'hasPassword': bool(c.get('password')),
                'transport': c.get('transport', 'tcp'), 'enabled': c.get('enabled', True), 'demo': ff.is_demo(c),
                'codec': c.get('codec'), 'width': c.get('width'), 'height': c.get('height'), 'fps': c.get('fps'),
                'online': st.get('online'), 'checked': st.get('checked'), 'error': st.get('error', ''),
                'live': self.live.running(c['id'])}

    def _poll(self):
        pool = ThreadPoolExecutor(max_workers=8)
        while True:
            cams = list(self.cfg.cameras)

            def one(c):
                ok, err = ff.tcp_check(c)
                self.status[c['id']] = {'online': ok, 'checked': int(time.time()), 'error': err}
            list(pool.map(one, [c for c in cams if c.get('enabled', True)]))
            time.sleep(45)

    def snapshot(self, c):
        lock = self.snap_locks.setdefault(c['id'], threading.Lock())
        path = os.path.join(self.snapdir, c['id'] + '.jpg')
        with lock:
            age = time.time() - os.path.getmtime(path) if os.path.exists(path) else 1e9
            if age < SNAP_TTL or (os.path.exists(path) and self.live.running(c['id'])):
                return open(path, 'rb').read()
            try:
                jpg = ff.snapshot(dict(c, url=c['sub']) if c.get('sub') else c)      # the light sub stream is enough for a preview
            except ff.FFError as e:
                self.status[c['id']] = {'online': False, 'checked': int(time.time()), 'error': str(e)}
                raise
            self.status[c['id']] = {'online': True, 'checked': int(time.time()), 'error': ''}
            with open(path, 'wb') as f:
                f.write(jpg)
            return jpg

    def disk(self):
        try:
            u = shutil.disk_usage(REC)
            return {'total': u.total, 'free': u.free}
        except OSError:
            return None

    def throttle(self, ip):
        now = time.time()
        recent = [t for t in self.fails.get(ip, []) if now - t < 300]
        self.fails[ip] = recent
        return len(recent) >= 6


APP = None


def is_private(ip):
    try:
        a = ipaddress.ip_address(ip.split('%')[0])
        return a.is_private or a.is_loopback
    except ValueError:
        return False


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version = 'RackRec'

    def log_message(self, fmt, *a):
        pass

    # ---- plumbing
    def ip(self):
        return self.client_address[0]

    def send(self, code, body=b'', ctype='application/json; charset=utf-8', headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode('utf-8')
        elif isinstance(body, str):
            body = body.encode('utf-8')
        h = dict(headers or {})
        if len(body) > 1024 and 'gzip' in self.headers.get('Accept-Encoding', '') and ctype.split(';')[0] in (
                'application/json', 'text/html', 'text/css', 'text/javascript', 'image/svg+xml', 'application/manifest+json'):
            body = gzip.compress(body, 5)
            h['Content-Encoding'] = 'gzip'
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        for k, v in h.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def err(self, code, text):
        self.send(code, {'error': text}, headers={'Cache-Control': 'no-store'})

    def body(self):
        try:
            n = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            raise ValueError('bad length')
        if n < 0 or n > 65536:
            raise ValueError('bad length')
        raw = self.rfile.read(n) if n else b''
        if not raw:
            return {}
        d = json.loads(raw.decode('utf-8'))
        if not isinstance(d, dict):
            raise ValueError('object expected')
        return d

    def cookie(self):
        for part in (self.headers.get('Cookie') or '').split(';'):
            k, _, v = part.strip().partition('=')
            if k == COOKIE:
                return v
        return ''

    def authed(self):
        return auth.valid_token(APP.cfg, self.cookie())

    def session_headers(self):
        return {'Set-Cookie': f'{COOKIE}={auth.make_token(APP.cfg)}; Path=/; HttpOnly; SameSite=Lax; Max-Age={auth.SESSION_DAYS * 86400}'}

    # ---- dispatch
    def do_HEAD(self):
        self.route('GET')

    def do_GET(self):
        self.route('GET')

    def do_POST(self):
        self.route('POST')

    def do_PUT(self):
        self.route('PUT')

    def do_DELETE(self):
        self.route('DELETE')

    def route(self, method):
        try:
            path = urllib.parse.urlsplit(self.path).path
            if method != 'GET':
                origin = self.headers.get('Origin')
                if origin and urllib.parse.urlsplit(origin).netloc != self.headers.get('Host'):
                    return self.err(403, 'Запрос с чужого сайта')
            if path.startswith('/api/'):
                return self.api(method, path[5:])
            if path.startswith('/live/'):
                return self.hls(path[6:])
            if method == 'GET':
                return self.static(path)
            return self.err(404, 'Не найдено')
        except (BrokenPipeError, ConnectionResetError):
            pass
        except ValueError as e:
            self.err(400, str(e))
        except Exception:
            traceback.print_exc()
            try:
                self.err(500, 'Внутренняя ошибка')
            except Exception:
                pass

    # ---- static
    def static(self, path):
        if path in ('', '/'):
            path = '/index.html'
        root = os.path.realpath(WEB)
        full = os.path.realpath(os.path.join(root, urllib.parse.unquote(path).lstrip('/')))
        if not (full == root or full.startswith(root + os.sep)) or not os.path.isfile(full):
            return self.err(404, 'Не найдено')
        st = os.stat(full)
        etag = f'"{int(st.st_mtime)}-{st.st_size}"'
        if self.headers.get('If-None-Match') == etag:
            self.send_response(304)
            self.send_header('ETag', etag)
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        ctype = mimetypes.guess_type(full)[0] or 'application/octet-stream'
        if ctype.startswith('text/') or ctype.endswith('json') or ctype.endswith('javascript'):
            ctype += '; charset=utf-8'
        with open(full, 'rb') as f:
            data = f.read()
        self.send(200, data, ctype, {'ETag': etag, 'Cache-Control': 'no-cache'})

    # ---- HLS files
    def hls(self, rest):
        if not self.authed():
            return self.err(401, 'Нужен вход')
        m = re.fullmatch(r'([0-9a-f]{8})/(index\.m3u8|seg\d{5}\.ts)', rest)
        if not m:
            return self.err(404, 'Не найдено')
        cid, name = m.groups()
        full = os.path.join(APP.live.folder(cid), name)
        try:
            with open(full, 'rb') as f:
                data = f.read()
        except OSError:
            return self.err(404, 'Нет такого куска потока')
        APP.live.touch(cid)
        self.send(200, data, 'application/vnd.apple.mpegurl' if name.endswith('.m3u8') else 'video/mp2t',
                  {'Cache-Control': 'no-store'})

    # ---- API
    def api(self, method, p):
        cfg = APP.cfg
        ip = self.ip()
        if p == 'state' and method == 'GET':
            out = {'version': VERSION, 'setupNeeded': cfg.data['auth'] is None, 'authed': self.authed()}
            if out['authed']:
                out.update({'cameras': [APP.public(c) for c in cfg.cameras],
                            'ffmpeg': {'ok': ff.available(), 'version': ff.version()}, 'disk': APP.disk(),
                            'uptime': int(time.time() - APP.started), 'templates': brands.templates(),
                            'settings': {'searchNets': cfg.data['settings'].get('searchNets', [])}})
            return self.send(200, out, headers={'Cache-Control': 'no-store'})

        if p == 'setup' and method == 'POST':
            if cfg.data['auth'] is not None:
                return self.err(409, 'Пароль уже задан')
            if not is_private(ip):
                return self.err(403, 'Первый пароль можно задать только из домашней сети')
            pw = str(self.body().get('password') or '')
            if len(pw) < 8:
                return self.err(400, 'Пароль не короче 8 знаков')
            cfg.data['auth'] = auth.hash_password(pw)
            cfg.save()
            return self.send(200, {'ok': True}, headers=self.session_headers())

        if p == 'login' and method == 'POST':
            if APP.throttle(ip):
                return self.err(429, 'Слишком много попыток, подожди несколько минут')
            pw = str(self.body().get('password') or '')
            if not auth.check_password(pw, cfg.data['auth']):
                APP.fails.setdefault(ip, []).append(time.time())
                return self.err(401, 'Неверный пароль')
            return self.send(200, {'ok': True}, headers=self.session_headers())

        if p == 'logout' and method == 'POST':
            return self.send(200, {'ok': True}, headers={'Set-Cookie': f'{COOKIE}=; Path=/; HttpOnly; Max-Age=0'})

        if not self.authed():
            return self.err(401, 'Нужен вход')

        if p == 'password' and method == 'POST':
            d = self.body()
            if not auth.check_password(str(d.get('old') or ''), cfg.data['auth']):
                return self.err(403, 'Старый пароль неверный')
            new = str(d.get('password') or '')
            if len(new) < 8:
                return self.err(400, 'Пароль не короче 8 знаков')
            cfg.data['auth'] = auth.hash_password(new)
            cfg.data['epoch'] += 1
            cfg.save()
            return self.send(200, {'ok': True}, headers=self.session_headers())

        if p == 'discover' and method == 'GET':
            st = APP.discover.status()
            hosts = {(urllib.parse.urlsplit(c['url']).hostname or '') for c in cfg.cameras}
            for it in st['items']:
                it['added'] = it['ip'] in hosts
            st['templates'] = brands.templates()
            st['auto'] = APP.search_nets()
            return self.send(200, st, headers={'Cache-Control': 'no-store'})
        if p == 'settings' and method == 'PUT':
            d = self.body()
            if 'searchNets' in d:
                nets, err = discover.parse_cidrs(d.get('searchNets') or [])
                if err:
                    return self.send(200, {'ok': False, 'error': err})
                cfg.data['settings']['searchNets'] = [str(n) for n in nets]
            cfg.save()
            return self.send(200, {'ok': True, 'settings': cfg.data['settings']})
        if p == 'discover/activate' and method == 'POST':
            d = self.body()
            ip, pw = str(d.get('ip') or '').strip(), str(d.get('password') or '')
            it = next((x for x in APP.discover.status()['items'] if x['ip'] == ip), None)
            if not it or it.get('family') != 'hikvision':
                return self.send(200, {'ok': False, 'error': 'Активировать отсюда умею только камеры семейства Hikvision. Для этой нужна программа производителя.'})
            err = discover.check_new_password(pw)
            if err:
                return self.send(200, {'ok': False, 'error': err})
            try:
                discover.hik_activate(ip, int(it.get('http') or 80), pw)
            except discover.CamError as e:
                return self.send(200, {'ok': False, 'error': str(e)})
            APP.discover.mark(ip, activated=True, login='password')
            return self.send(200, {'ok': True})
        if p == 'discover/start' and method == 'POST':
            d = self.body()
            err = APP.discover.start(d.get('cidrs') or d.get('cidr') or APP.search_nets())
            if err:
                return self.send(200, {'ok': False, 'error': err})
            return self.send(200, {'ok': True})
        if p == 'discover/stop' and method == 'POST':
            APP.discover.stop()
            return self.send(200, {'ok': True})
        if p == 'discover/identify' and method == 'POST':
            d = self.body()
            ip = str(d.get('ip') or '').strip()
            if not re.fullmatch(r'\d{1,3}(\.\d{1,3}){3}', ip):
                return self.send(200, {'ok': False, 'error': 'Введи адрес камеры цифрами, например 192.168.1.50'})
            return self.send(200, discover.identify(ip, str(d.get('user') or '')[:80], str(d.get('password') or '')[:120],
                                                    {'brand': str(d.get('brand') or ''), 'family': str(d.get('family') or '')}))

        if p == 'cameras/test' and method == 'POST':
            d = self.body()
            d['name'] = d.get('name') or 'test'
            cam = self.cam_from(d, cfg.camera(str(d.get('id') or '')))
            try:
                info = ff.probe(cam)
            except ff.FFError as e:
                return self.send(200, {'ok': False, 'error': str(e)})
            return self.send(200, {'ok': True, **info})

        if p == 'cameras' and method == 'POST':
            d = self.body()
            cam = self.cam_from(d, None)
            cam['id'] = secrets.token_hex(4)
            cam['created'] = int(time.time())
            try:
                cam.update(ff.probe(cam))
            except ff.FFError as e:
                if not d.get('force'):
                    return self.send(200, {'ok': False, 'error': str(e), 'canForce': True})
            if len(cfg.cameras) >= 64:
                return self.err(400, 'Слишком много камер')
            with cfg.lock:
                cfg.cameras.append(cam)
                cfg.save()
            return self.send(200, {'ok': True, 'camera': APP.public(cam)})

        m = re.fullmatch(r'cameras/([0-9a-f]{8})(?:/(snapshot\.jpg|live|live/stop|reboot))?', p)
        if m:
            cid, sub = m.groups()
            cam = cfg.camera(cid)
            if not cam:
                return self.err(404, 'Камера не найдена')
            if sub is None and method == 'PUT':
                new = self.cam_from(self.body(), cam)
                with cfg.lock:
                    changed = (new['url'], new['sub'], new.get('user'), new.get('password'), new.get('transport')) != \
                              (cam['url'], cam.get('sub', ''), cam.get('user'), cam.get('password'), cam.get('transport'))
                    cam.update(new)
                    if changed:
                        cam.pop('codec', None)
                        APP.live.stop(cid)
                        try:
                            os.remove(os.path.join(APP.snapdir, cid + '.jpg'))
                        except OSError:
                            pass
                    cfg.save()
                return self.send(200, {'ok': True, 'camera': APP.public(cam)})
            if sub is None and method == 'DELETE':
                APP.live.stop(cid)
                with cfg.lock:
                    cfg.data['cameras'] = [c for c in cfg.cameras if c['id'] != cid]
                    cfg.save()
                APP.status.pop(cid, None)
                try:
                    os.remove(os.path.join(APP.snapdir, cid + '.jpg'))
                except OSError:
                    pass
                return self.send(200, {'ok': True})
            if sub == 'snapshot.jpg' and method == 'GET':
                try:
                    jpg = APP.snapshot(cam)
                except ff.FFError as e:
                    return self.err(502, str(e))
                return self.send(200, jpg, 'image/jpeg', {'Cache-Control': 'no-store'})
            if sub == 'live' and method == 'POST':
                try:
                    codec = cam.get('codec')
                    if not codec and not ff.is_demo(cam):
                        info = ff.probe(cam)
                        with cfg.lock:
                            cam.update(info)
                            cfg.save()
                        codec = info['codec']
                    APP.live.start(cam, codec or 'h264')
                except ff.FFError as e:
                    return self.err(502, str(e))
                return self.send(200, {'ok': True, 'url': f'/live/{cid}/index.m3u8'})
            if sub == 'reboot' and method == 'POST':
                if ff.is_demo(cam):
                    return self.send(200, {'ok': False, 'error': 'Демо-камеру перезагружать незачем'})
                try:
                    discover.reboot(APP.host(cam), cam.get('user', ''), cam.get('password', ''))
                except discover.CamError as e:
                    return self.send(200, {'ok': False, 'error': str(e)})
                APP.live.stop(cid)
                return self.send(200, {'ok': True})
            if sub == 'live/stop' and method == 'POST':
                APP.live.stop(cid)
                return self.send(200, {'ok': True})
        return self.err(404, 'Не найдено')

    def cam_from(self, d, old):
        """Validate camera fields from a request. old=existing camera (empty password keeps the saved one)."""
        name = str(d.get('name') or '').strip()[:60]
        raw_user = str(d['user']) if 'user' in d else (old or {}).get('user', '')
        url, user, pw = ff.normalize(str(d.get('url') or (old or {}).get('url') or ''), raw_user, str(d.get('password') or ''))
        if old and not pw and user == old.get('user', ''):
            pw = old.get('password', '')           # password field left blank = keep the saved one
        if not name:
            raise ValueError('Дай камере имя')
        transport = 'udp' if d.get('transport', (old or {}).get('transport')) == 'udp' else 'tcp'
        sub = ''
        raw_sub = str(d['sub']).strip() if 'sub' in d else (old or {}).get('sub', '')
        if raw_sub:
            sub = ff.normalize(raw_sub)[0]
        out = {'name': name, 'url': url, 'sub': sub, 'user': user[:80], 'password': pw[:120], 'transport': transport,
               'enabled': bool(d.get('enabled', True))}
        return out


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64


def main():
    global APP
    APP = App()
    srv = Server(('0.0.0.0', PORT), Handler)

    def bye(*_):
        APP.live.stop_all()
        APP.cfg.save()
        threading.Thread(target=srv.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)
    print(f'Rack Rec {VERSION} on :{PORT}, data {DATA}, ffmpeg {ff.version() or "NOT FOUND"}', flush=True)
    srv.serve_forever()
    APP.live.stop_all()
