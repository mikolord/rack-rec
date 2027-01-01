"""Rack Rec — HTTP server (Python standard library only; ffmpeg is the one external binary)."""
import gzip, html, http.server, ipaddress, json, mimetypes, os, re, secrets, shutil, signal, socketserver, sys, threading, time, traceback, urllib.parse
from concurrent.futures import ThreadPoolExecutor

from . import alarms, archive, auth, brands, creds, discover, ext, fastarchive, ff, health, identity, identity_mail, live, locks, mfa, notify, problems, ptz, quota, recorder, recorders, retention, share, snapgrab, storage, store, users

VERSION = '0.62.0'
DATA = os.environ.get('RR_DATA', '/data')
WEB = os.environ.get('RR_WEB', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web'))
PORT = int(os.environ.get('RR_PORT', '9996'))
REC = os.environ.get('RR_REC', os.path.join(DATA, 'recordings'))
LIVE_ROOT = os.environ.get('RR_LIVE', '/dev/shm/rackrec-live' if os.path.isdir('/dev/shm') else os.path.join(DATA, 'live'))
COOKIE = 'rr_session'
SNAP_TTL = 12                      # a snapshot younger than this is served from the cache (cameras dislike many sessions)
SNAP_MAX_AGE = 300                 # a saved frame of a camera that is alive is still shown (no waiting for ffmpeg)
SNAP_TIMEOUT = 10                  # how long we wait for a camera to give a frame for the preview

mimetypes.add_type('application/manifest+json', '.json')
mimetypes.add_type('text/javascript', '.js')


class App:
    def __init__(self):
        self.cfg = store.Store(DATA)
        identity.initialize(self.cfg)
        self.users = users.Users(self.cfg)
        if not self.cfg.data['users'] and self.cfg.data.get('auth'):
            # before 0.8 there was one password: it becomes the administrator «admin»
            self.cfg.data['users'].append({'name': 'admin', 'role': 'admin', 'auth': self.cfg.data['auth'], 'cams': None, 'epoch': 1})
            self.cfg.save()
        os.makedirs(REC, exist_ok=True)
        self.snapdir = os.path.join(DATA, 'snaps')
        os.makedirs(self.snapdir, exist_ok=True)
        self.live = live.Live(LIVE_ROOT, self.cfg.data['settings'].get('liveLimit', 8))
        self.discover = discover.Discover(self)
        self.creds = creds.Creds(self.cfg)
        self.bulk = {'running': False, 'items': []}
        self.status = {}               # camera id -> {online, checked, error}
        self.snap_locks = {}
        self.snap_sem = threading.BoundedSemaphore(2)     # not more than two previews from ffmpeg at a time
        self.fails = {}                # IP or local account -> times of failed logins
        self.auth_lock = threading.RLock()
        self.mfa_pending = {}
        self.identity = identity.Transient()
        self.fast_archive = fastarchive.FastArchive()
        self.started = time.time()
        threading.Thread(target=self._poll, daemon=True).start()
        threading.Thread(target=self._auto_search, daemon=True).start()
        self.recorder = recorder.Recorder(REC, lambda: self.alarms.recorder_cams(), log=self._log)
        self.alarms = alarms.Alarms(self, os.path.join(DATA, 'events'), log=self._log)
        self.retention = retention.Retention(self.recorder, self.alarms.events, active_ids=self._active_events)
        self.recorder.cleanup = self._cleanup          # the recorder's own thread calls cleanup(): use the owner's settings
        self.locks = locks.Locks(os.path.join(DATA, 'locks.json'))
        self.shares = share.Shares(os.path.join(DATA, 'shares.json'), self.cfg.data['secret'] + ':share')
        self.share_lock = threading.Lock()
        self.ptz_cache = {}
        self.sys = {}
        self.recorder.start()
        threading.Thread(target=self._sys_loop, daemon=True).start()

    def _log(self, text):
        """what the recorder and the alarms say goes to the log and to the journal of actions"""
        print(text, flush=True)
        journal = getattr(self, 'journal', None)
        if journal is None:
            return
        s = str(text)
        if s.startswith('Запись'):
            journal.add('record', s, level='error')

    def _sys_loop(self):
        """health and the disk forecast take a second or more to measure: refresh them in the background"""
        while True:
            s = self.cfg.data['settings']
            try:
                self.sys = {'health': health.snapshot(self.recorder, self.live, self.alarms.motion),
                            'forecast': storage.forecast(self.recorder, int(s.get('keepDays', 14)), int(s.get('minFreePct', 10))),
                            't': int(time.time())}
            except Exception:
                traceback.print_exc()
            try:
                self.shares.cleanup()
                alive = {r['id'] for r in self.shares.list()}
                tmp = os.path.join(DATA, 'tmp')
                for n in os.listdir(tmp) if os.path.isdir(tmp) else []:
                    m = re.fullmatch(r'share-([0-9a-f]{12})\.mp4', n)
                    if m and m.group(1) not in alive:
                        os.remove(os.path.join(tmp, n))
            except Exception:
                pass
            time.sleep(30)

    def user_rec(self, name):
        name = str(name or '').casefold()
        return next((u for u in self.cfg.data['users'] if u['name'].casefold() == name), None)

    def problems(self):
        rec = self.recorder.status()
        return problems.collect(list(self.cfg.cameras), self.status, rec, self.sys.get('health'), self.sys.get('forecast'))

    def _active_events(self):
        ids = self.alarms.active_event_ids()
        bridge = getattr(self, 'analytics', None)
        if bridge:
            ids.update(bridge.active_event_ids())
        return ids

    def _cleanup(self, **kw):
        s = self.cfg.data['settings']
        out = recorder.Recorder.cleanup(self.recorder, keep_days=int(s.get('keepDays', 14)), min_free_pct=int(s.get('minFreePct', 10)),
                                        protected=lambda cid, a, b: self.locks.covers(cid, a, b), on_removed=self.retention.recordings_removed)
        # per-camera quota: the oldest files of that camera go first, locked ones stay
        try:
            quota.enforce(self.recorder, list(self.cfg.cameras), protected=lambda cid, a, b: self.locks.covers(cid, a, b), on_removed=self.retention.recordings_removed)
        except Exception:
            traceback.print_exc()
        return out

    def changed(self):
        """cameras changed: let the recorder start/stop ffmpeg now, not in 10 s (in the background: stopping one may take seconds)"""
        threading.Thread(target=self.recorder.sync, daemon=True).start()
        if hasattr(self, 'analytics'):
            self.analytics.changed.set()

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

    # ---- connecting cameras
    def identify(self, ip, d):
        """identify with: a saved login (credId), a typed one, or — nothing typed — the saved ones in turn (max 3: cameras lock out)"""
        hint = {'brand': str(d.get('brand') or ''), 'family': str(d.get('family') or ''), 'port': int(d.get('port') or 0)}
        cid = str(d.get('credId') or '')
        user, pw = str(d.get('user') or '')[:80], str(d.get('password') or '')[:120]
        if cid:
            c = self.creds.get(cid)
            if not c:
                return {'ok': False, 'error': 'Сохранённый пароль не найден'}
            r = discover.identify(ip, c['user'], c['password'], hint)
            if r.get('ok'):
                r.update(credId=cid, user=c['user'])
            return r
        if user or pw or not self.creds.items:
            return discover.identify(ip, user, pw, hint)
        tried = 0
        for c in self.creds.ordered()[:3]:
            r = discover.identify(ip, c['user'], c['password'], hint)
            tried += 1
            if r.get('ok'):
                r.update(credId=c['id'], user=c['user'])
                return r
            if not r.get('loginWrong'):
                return r                                   # not a password problem (no answer...): trying more will not help
        return {'ok': False, 'loginWrong': True, 'needLogin': True,
                'error': f'Сохранённые пароли не подошли (проверил {tried}). Введи логин и пароль этой камеры.'}

    def login_of(self, d):
        """-> (user, password) from a request: credId wins over typed fields"""
        c = self.creds.get(str(d.get('credId') or ''))
        if c:
            return c['user'], c['password']
        return str(d.get('user') or '')[:80], str(d.get('password') or '')[:120]

    def unique_name(self, name):
        names = {c['name'] for c in self.cfg.cameras}
        base, n = name[:56], 2
        while name in names:
            name = f'{base} {n}'
            n += 1
        return name

    def bulk_start(self, d):
        if self.bulk.get('running'):
            return 'Уже подключаю камеры, подожди'
        items = []
        for x in (d.get('items') or [])[:64]:
            ip = str((x or {}).get('ip') or '').strip()
            if re.fullmatch(r'\d{1,3}(\.\d{1,3}){3}', ip) and discover.private_ip(ip) and ip not in [i['ip'] for i in items]:
                items.append({'ip': ip, 'brand': str(x.get('brand') or '')[:40], 'family': str(x.get('family') or '')[:20],
                              'model': str(x.get('model') or '')[:60], 'state': 'wait', 'text': ''})
        if not items:
            return 'Выбери камеры'
        self.bulk = {'running': True, 'items': items, 'started': int(time.time())}
        threading.Thread(target=self._bulk_run, args=(d,), daemon=True).start()
        return None

    def _bulk_run(self, d):
        login = {k: d.get(k) for k in ('credId', 'user', 'password')}

        def one(it):
            it['state'] = 'work'
            try:
                if it['ip'] in {self.host(c) for c in self.cfg.cameras}:
                    it.update(state='skip', text='уже подключена')
                    return
                r = self.identify(it['ip'], dict(login, brand=it['brand'], family=it['family']))
                if not r.get('ok'):
                    it.update(state='error', text=r.get('error') or 'не получилось')
                    return
                streams = r['streams']
                main = streams[0]
                rest = [s for s in streams[1:] if s['url'] != main['url']]
                sub = min(rest, key=lambda s: (s['width'] * s['height']) or 1e12) if rest else None
                user, pw = self.login_of(dict(login, credId=r.get('credId') or login.get('credId')))
                dev = r.get('device') or {}
                title = ' '.join(x for x in [brands.clean(dev.get('manufacturer')) or it['brand'], dev.get('model') or it['model']] if x) or 'Камера'
                with self.cfg.lock:
                    cam = camera_fields({'name': self.unique_name(f'{title} ({it["ip"]})'), 'url': main['url'],
                                         'sub': sub['url'] if sub else '', 'user': user, 'password': pw}, None)
                    cam.update(id=secrets.token_hex(4), created=int(time.time()),
                               **{k: main[k] for k in ('codec', 'width', 'height', 'fps') if main.get(k)})
                    if len(self.cfg.cameras) >= 64:
                        raise ValueError('Слишком много камер')
                    self.cfg.cameras.append(cam)
                    self.cfg.save()
                if r.get('credId'):
                    self.creds.used(r['credId'])
                elif user and d.get('remember', True):
                    self.creds.add(user, pw)
                self.changed()
                it.update(state='ok', text=cam['name'], camId=cam['id'])
            except Exception as e:
                it.update(state='error', text=str(e)[:160] if isinstance(e, ValueError) else 'внутренняя ошибка')
        try:
            with ThreadPoolExecutor(max_workers=3) as ex:
                list(ex.map(one, self.bulk['items']))
        finally:
            self.bulk['running'] = False
            self.bulk['finished'] = int(time.time())

    # ---- camera helpers
    def host(self, c):
        return urllib.parse.urlsplit(c['url']).hostname or ''

    def public(self, c):
        st = self.status.get(c['id'], {})
        return {'id': c['id'], 'recorderId': recorders.identity(self.cfg, c), 'name': c['name'], 'url': c['url'], 'host': '' if ff.is_demo(c) else self.host(c), 'sub': c.get('sub', ''), 'user': c.get('user', ''), 'hasPassword': bool(c.get('password')),
                'transport': c.get('transport', 'tcp'), 'enabled': c.get('enabled', True), 'demo': ff.is_demo(c),
                'codec': c.get('codec'), 'width': c.get('width'), 'height': c.get('height'), 'fps': c.get('fps'),
                'hasSub': bool(c.get('sub')), 'hasAudio': bool(c.get('audio')), 'audioRec': bool(c.get('audio_rec')), 'quotaGb': c.get('quota_gb'),
                'preRec': c.get('pre_rec', 10), 'postRec': c.get('post_rec', 20),
                'online': st.get('online'), 'checked': st.get('checked'), 'error': st.get('error', ''),
                'record': c.get('record', 'off'), 'rec': self.recorder.status().get(c['id'], {}),
                'schedule': c.get('schedule'), 'scheduleText': schedule_text(c.get('schedule')),
                'motion': c.get('motion') or {'source': 'off', 'sens': 5}, 'motionState': self.alarms.status().get(c['id'], {}),
                'guard': c.get('guard', 'off'), 'zones': c.get('zones') or [], 'light': c.get('light'),
                'live': self.live.running(c['id'])}

    def _poll(self):
        pool = ThreadPoolExecutor(max_workers=8)
        while True:
            cams = list(self.cfg.cameras)

            def one(c):
                ok, err = ff.tcp_check(c)
                prev = self.status.get(c['id']) or {}
                since = None if ok else (prev.get('offline_since') if prev.get('online') is False and prev.get('offline_since') else int(time.time()))
                self.status[c['id']] = {'online': ok, 'checked': int(time.time()), 'error': err, 'offline_since': since}
                if getattr(self, 'alarms', None):
                    self.alarms.camera_state(c, ok, err)
            list(pool.map(one, [c for c in cams if c.get('enabled', True)]))
            time.sleep(45)

    def snapshot(self, c, preview=False):
        """a preview frame of the camera.
        Not more than two ffmpeg at a time (the NAS has no spare cores), and a saved frame is
        given away as long as the camera is alive: the archive must not wait for every camera."""
        lock = self.snap_locks.setdefault(c['id'], threading.Lock())
        path = os.path.join(self.snapdir, c['id'] + '.jpg')
        with lock:
            try:
                age = time.time() - os.path.getmtime(path)
            except OSError:
                age = float('inf')
            alive = self.live.running(c['id']) or bool(self.status.get(c['id'], {}).get('online'))
            # A preview may be cached for minutes. An alarm needs a current picture.
            ttl = (SNAP_MAX_AGE if alive else SNAP_TTL) if preview else 2
            if 0 <= age < ttl:
                try:
                    return open(path, 'rb').read()
                except OSError:
                    pass
            try:
                with self.snap_sem:
                    jpg = None
                    if c.get('record', 'off') != 'off':
                        jpg = snapgrab.latest(self.recorder, c['id'], width=1280, max_age=3)
                    if not jpg:
                        jpg = ff.snapshot(dict(c, url=c['sub']) if c.get('sub') else c, timeout=SNAP_TIMEOUT)
            except ff.FFError as e:
                self.status[c['id']] = {'online': False, 'checked': int(time.time()), 'error': str(e)}
                raise
            self.status[c['id']] = {'online': True, 'checked': int(time.time()), 'error': ''}
            try:
                with open(path, 'wb') as f:
                    f.write(jpg)
            except OSError:
                pass
            return jpg

    def disk(self):
        try:
            u = shutil.disk_usage(REC)
            return {'total': u.total, 'free': u.free}
        except OSError:
            return None

    def throttle(self, ip):
        now = time.time()
        if len(self.fails) >= 2048 and ip not in self.fails:
            self.fails = {key: times for key, times in self.fails.items() if times and now - times[-1] < 300}
            if len(self.fails) >= 2048:
                return True
        recent = [t for t in self.fails.get(ip, []) if now - t < 300]
        if recent:
            self.fails[ip] = recent
        else:
            self.fails.pop(ip, None)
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
    timeout = 60
    server_version = 'RackRec'

    def log_message(self, fmt, *a):
        pass

    # ---- plumbing
    def ip(self):
        return identity.client_ip(self)

    def viewer_key(self):
        # Only an ephemeral in-process identity, never keep the session cookie in Live.
        return hash((self.cookie(), self.ip()))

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
        if identity.https_request(self) and identity.pinned_origin():
            self.send_header('Strict-Transport-Security', 'max-age=86400')
        if self.close_connection:
            self.send_header('Connection', 'close')
        for k, v in h.items():
            if k.lower() == 'set-cookie' and isinstance(v, list):
                for cookie in v:
                    self.send_header(k, cookie)
            else:
                self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def err(self, code, text):
        self.send(code, {'error': text}, headers={'Cache-Control': 'no-store'})

    def read_payload(self, method, path):
        # Consume even an unused JSON body (logout, stop, denied requests) before
        # reusing this connection. Large raw backups are restricted to admins.
        lengths = self.headers.get_all('Content-Length', [])
        value = lengths[0].strip() if lengths else '0'
        if ('Transfer-Encoding' in self.headers or len(lengths) > 1
                or not re.fullmatch(r'[0-9]{1,10}', value)):
            self.close_connection = True
            raise ValueError('Неверная длина запроса')
        n = int(value)
        if n > 65536:
            backup = method == 'POST' and path in ('/api/backup/preview', '/api/backup/restore')
            hub = getattr(APP, 'hub', None)
            relay = (method == 'POST' and hub and hub.allow_payload(self, path, n))
            if not relay and (not backup or n > 10 * 1024 * 1024 or not self.admin()):
                self.close_connection = True
                raise ValueError('Слишком большой запрос')
        raw = self.rfile.read(n) if n else b''
        if len(raw) != n:
            self.close_connection = True
            raise ValueError('Запрос получен не полностью')
        return raw

    def body(self):
        if not self.payload:
            return {}
        d = json.loads(self.payload.decode('utf-8'))
        if not isinstance(d, dict):
            raise ValueError('object expected')
        return d

    def cookie(self):
        for part in (self.headers.get('Cookie') or '').split(';'):
            k, _, v = part.strip().partition('=')
            if k == COOKIE:
                return v
        return ''

    def current_user(self):
        """{name, role, cams} of this request's session, or None. Computed per request: a keep-alive connection reuses the handler."""
        if self._u is False:
            self._u = None
            t = auth.token_user(APP.cfg, self.cookie())
            rec = APP.user_rec(t[0]) if t else None
            if rec and int(rec.get('epoch', 1)) == t[1] and rec.get('auth'):
                self._u = {'name': rec['name'], 'role': rec['role'], 'cams': rec.get('cams')}
        return self._u

    def authed(self):
        return self.current_user() is not None

    def admin(self):
        u = self.current_user()
        return bool(u) and u['role'] == 'admin'

    def may(self, cid, action='view'):
        """may this session do `action` with the camera: view (live, events), archive (records), manage (turn, light)"""
        u = self.current_user()
        return bool(u) and APP.users.can(u, action, cid)

    def rights(self, cid=None):
        """the rights of this session for the camera (or for all of them)"""
        u = self.current_user()
        return sorted(APP.users.rights_of(u, cid)) if u else []

    def confirm(self, d=None, what=''):
        """Dual authentication: a dangerous action asks for the password once more.
        The password comes in the body ('password') or in the header 'X-RR-Confirm'.
        Returns True when the action is refused — the answer has already been sent."""
        if not APP.cfg.data['settings'].get('dualAuth'):
            return False
        u = self.current_user()
        rec = APP.user_rec(u['name']) if u else None
        pw = str((d or {}).get('password') or self.headers.get('X-RR-Confirm') or '')
        if rec and pw and auth.check_password(pw, rec.get('auth')):
            return False
        self.send(403, {'error': 'Подтверди действие паролем' + (': ' + what if what else ''),
                        'needPassword': True}, headers={'Cache-Control': 'no-store'})
        return True

    def session_headers(self, rec):
        secure = '; Secure' if identity.https_request(self) else ''
        return {'Set-Cookie': f'{COOKIE}={auth.make_token(APP.cfg, rec)}; Path=/; HttpOnly; SameSite=Lax; Max-Age={auth.SESSION_DAYS * 86400}{secure}',
                'Cache-Control': 'no-store'}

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
        self._u = False
        try:
            self.payload = b''
            if identity.gateway_redirect(self):
                return
            path = urllib.parse.urlsplit(self.path).path
            self.payload = self.read_payload(method, path)
            if method != 'GET':
                origin = self.headers.get('Origin')
                if origin and urllib.parse.urlsplit(origin).netloc != self.headers.get('Host'):
                    return self.err(403, 'Запрос с чужого сайта')
            if path.startswith('/api/'):
                return self.api(method, path[5:])
            if path.startswith('/live/'):
                return self.hls(path[6:])
            if path.startswith('/rec/') and method == 'GET':
                return self.rec_file(path[5:])
            if path.startswith('/s/') and method == 'GET':
                return self.shared(path[3:])
            if method == 'GET':
                return self.static(path)
            return self.err(404, 'Не найдено')
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except ValueError as e:
            self.err(400, str(e))
        except Exception:
            traceback.print_exc()
            try:
                self.err(500, 'Внутренняя ошибка')
            except Exception:
                pass
        finally:
            self.payload = b''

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

    # ---- archive files (Range: a browser seeks inside a 5-minute file by asking for parts of it)
    def send_file(self, full, ctype, name=None, memory_fd=None):
        size = os.fstat(memory_fd).st_size if memory_fd is not None else os.path.getsize(full)
        start, end, code = 0, size - 1, 200
        m = re.fullmatch(r'bytes=(\d*)-(\d*)', (self.headers.get('Range') or '').strip())
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
            else:
                start = max(0, size - int(m.group(2)))
            if start >= size or start > end:
                self.send_response(416)
                self.send_header('Content-Range', f'bytes */{size}')
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
            code = 206
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(end - start + 1))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Cache-Control', 'no-store')
        if code == 206:
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        if name:
            self.send_header('Content-Disposition', f'attachment; filename="{name}"')
        self.end_headers()
        if self.command == 'HEAD':
            return
        if memory_fd is not None:
            pos = start
            while pos <= end:
                chunk = os.pread(memory_fd, min(262144, end - pos + 1), pos)
                if not chunk:
                    break
                self.wfile.write(chunk)
                pos += len(chunk)
        else:
            with open(full, 'rb') as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(262144, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)

    def rec_file(self, rel):
        if not self.authed():
            return self.err(401, 'Нужен вход')
        rel = urllib.parse.unquote(rel)
        if not self.may(rel[:8], 'archive'):
            return self.err(403, 'Нет доступа к записям этой камеры')
        full = APP.recorder.path(rel) if re.fullmatch(r'[0-9a-f]{8}/\d{4}-\d{2}-\d{2}/\d{2}-\d{2}-\d{2}\.mp4', rel) else None
        if not full or not os.path.isfile(full):
            return self.err(404, 'Нет такой записи')
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        fd = APP.fast_archive.open(full) if query.get('fast') == ['1'] else None
        try:
            self.send_file(full, 'video/mp4', memory_fd=fd)
        finally:
            if fd is not None:
                os.close(fd)

    # ---- a clip shared by a signed link: no login, only that piece of that camera, until it expires
    def shared(self, rest):
        m = re.fullmatch(r'([0-9a-f]{12}\.[0-9a-f]{64})(/clip\.mp4)?', rest)
        row = APP.shares.check(m.group(1)) if m else None
        if not row:
            return self.send(404, '<!doctype html><meta charset="utf-8"><title>Rack Rec</title><body style="font:16px sans-serif;background:#111;color:#ddd;padding:40px">Ссылка не найдена или её срок истёк.</body>',
                             'text/html; charset=utf-8')
        if m.group(2):
            out = os.path.join(DATA, 'tmp', f'share-{row["id"]}.mp4')
            with APP.share_lock:
                if not os.path.exists(out):
                    os.makedirs(os.path.dirname(out), exist_ok=True)
                    try:
                        archive.export_clip(APP.recorder, row['cam'], row['from'], row['to'], out)
                    except ValueError as e:
                        return self.err(410, str(e))
            name = time.strftime('%Y-%m-%d_%H-%M-%S', time.localtime(row['from']))
            return self.send_file(out, 'video/mp4', f'clip_{name}.mp4' if 'download' in self.path else None)
        cam = APP.cfg.camera(row['cam']) or {}
        title = html.escape(cam.get('name', 'Камера'))
        when = time.strftime('%d.%m.%Y %H:%M:%S', time.localtime(row['from']))
        till = time.strftime('%d.%m.%Y %H:%M', time.localtime(row['expires']))
        page = f'''<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} — запись</title><style>body{{margin:0;background:#090a0b;color:#eceef1;font:15px -apple-system,Segoe UI,Roboto,sans-serif}}
main{{max-width:960px;margin:0 auto;padding:16px}}video{{width:100%;background:#000;border-radius:12px}}a{{color:#3d8bff}}
.m{{font:12px ui-monospace,Menlo,monospace;color:#9aa1aa;letter-spacing:.06em;text-transform:uppercase}}</style></head>
<body><main><div class="m">Rack Rec · запись</div><h2 style="margin:6px 0 4px">{title}</h2><div class="m">{when} · {int(row["to"] - row["from"])} с</div>
<p><video src="{m.group(1)}/clip.mp4" controls playsinline preload="metadata"></video></p>
<p><a href="{m.group(1)}/clip.mp4?download=1">Скачать MP4</a></p><p class="m">Ссылка действует до {till}</p></main></body></html>'''
        self.send(200, page, 'text/html; charset=utf-8', {'Cache-Control': 'no-store', 'Content-Security-Policy': "default-src 'self'; style-src 'unsafe-inline'; media-src 'self'",
                                                        'Referrer-Policy': 'no-referrer'})

    # ---- HLS files
    def hls(self, rest):
        if not self.authed():
            return self.err(401, 'Нужен вход')
        m = re.fullmatch(r'([0-9a-f]{8}(?:-s)?)/(index\.m3u8|seg\d{5,12}\.ts)', rest)
        if not m:
            return self.err(404, 'Не найдено')
        cid, name = m.groups()
        if not self.may(cid[:8]):
            return self.err(403, 'Нет доступа к этой камере')
        full = os.path.join(APP.live.folder(cid), name)
        try:
            with open(full, 'rb') as f:
                data = f.read()
        except OSError:
            return self.err(404, 'Нет такого куска потока')
        APP.live.touch(cid, self.viewer_key())
        self.send(200, data, 'application/vnd.apple.mpegurl' if name.endswith('.m3u8') else 'video/mp2t',
                  {'Cache-Control': 'no-store'})

    # ---- API
    def api(self, method, p):
        cfg = APP.cfg
        ip = self.ip()
        if p == 'state' and method == 'GET':
            out = {'version': VERSION, 'setupNeeded': not cfg.data['users'], 'authed': self.authed()}
            if out['authed']:
                u = self.current_user()
                if getattr(APP, 'hub', None):
                    out['hub'] = APP.hub.summary(self)
                mine = [c for c in cfg.cameras if self.may(c['id']) or self.may(c['id'], 'archive')]
                out.update({'recorders': recorders.list_for(cfg, mine), 'liveLimit': APP.live.limit, 'user': {'name': u['name'], 'role': u['role'],
                                     'rights': sorted(APP.users.rights_of(u))},
                            'cameras': [dict(APP.public(c), rights=sorted(APP.users.rights_of(u, c['id']))) for c in mine],
                            'ffmpeg': {'ok': ff.available(), 'version': ff.version()}, 'disk': APP.disk(),
                            'uptime': int(time.time() - APP.started), 'templates': brands.templates(),
                            'problems': [x for x in APP.problems() if (x['cam'] and self.may(x['cam'])) or (not x['cam'] and self.admin())],
                            'settings': {'name': cfg.data['settings'].get('name', ''),
                                         'searchNets': cfg.data['settings'].get('searchNets', []),
                                         'keepDays': int(cfg.data['settings'].get('keepDays', 14)),
                                         'minFreePct': int(cfg.data['settings'].get('minFreePct', 10)),
                                         'eventDays': int(cfg.data['settings'].get('eventDays', 30)),
                                         'dualAuth': bool(cfg.data['settings'].get('dualAuth')),
                                         'arm': APP.alarms.arm_mode(),
                                         'telegram': telegram_public(cfg.data['settings'].get('telegram') or {}),
                                         'notify': dict(alarms.DEFAULT_NOTIFY, **(cfg.data['settings'].get('notify') or {}))}})
                if self.admin():
                    out['demoRecorders'] = os.environ.get('RR_DEMO_RECORDERS') == '1'
                    out['publicOrigin'] = identity.pinned_origin() or cfg.data.get('identity', {}).get('origin', '')
                    for row, cam in zip(out['cameras'], mine):
                        endpoint = recorders.endpoint(cam)
                        if endpoint:
                            row['nvrPort'] = endpoint[1]
                            row['nvrFamily'] = cam['nvr'].get('family')
                            row['nvrChannel'] = cam['nvr'].get('ordinal')
                    out['settings']['preferCopy'] = cfg.data['settings'].get('preferCopy', True)
                    out['settings']['publicUrl'] = cfg.data.get('rackAgent', {}).get('publicUrl', '')
                if not self.admin():
                    # Viewers use the recorder's own streams, never the camera connection details.
                    for camera in out['cameras']:
                        for field in ('url', 'sub', 'user', 'hasPassword', 'transport', 'host'):
                            camera.pop(field, None)
                    for field in ('searchNets', 'telegram', 'notify'):
                        out['settings'].pop(field, None)
            return self.send(200, out, headers={'Cache-Control': 'no-store'})

        if p == 'setup' and method == 'POST':
            if cfg.data['users']:
                return self.err(409, 'Пароль уже задан')
            if not is_private(ip):
                return self.err(403, 'Первый пароль можно задать только из домашней сети')
            pw = str(self.body().get('password') or '')
            if len(pw) < 8:
                return self.err(400, 'Пароль не короче 8 знаков')
            APP.users.add('admin', pw, 'admin')
            return self.send(200, {'ok': True}, headers=identity.clear_flow(self, APP, self.session_headers(APP.user_rec('admin'))))

        if p == 'login' and method == 'POST':
            d = self.body()
            name = str(d.get('name') or 'admin').strip()
            pw = str(d.get('password') or '')
            code = str(d.get('code') or '')
            # A TOTP or recovery code is the second factor, never a stand-alone password.
            with APP.auth_lock, cfg.lock:
                rec = APP.user_rec(name) or identity.verified_user(APP, name.lower())
                account_key = 'account:' + rec['name'].casefold() if rec else None
                if APP.throttle(ip) or (account_key and APP.throttle(account_key)):
                    return self.err(429, 'Слишком много попыток, подожди несколько минут')
                # Also perform the password check for an unknown name or address.
                password_record = rec.get('auth') if rec else None
                matched = auth.check_password(pw, password_record or {'salt': 'unknown', 'hash': '0' * 64})
                valid = bool(password_record and matched)
                if valid and rec.get('mfa'):
                    if not code:
                        return self.send(200, {'ok': False, 'needCode': True}, headers=identity.NO_STORE)
                    valid = identity.verify_factor(cfg, rec, code)
                if not valid:
                    now = time.time()
                    APP.fails.setdefault(ip, []).append(now)
                    if account_key:
                        APP.fails.setdefault(account_key, []).append(now)
                    return self.err(401, 'Неверное имя, пароль или код')
                headers = identity.clear_flow(self, APP, self.session_headers(rec))
                APP.fails.pop(account_key, None)
            journal = getattr(APP, 'journal', None)
            if journal is not None:
                journal.add('user', 'Вход: ' + str(rec.get('name') or ''), level='info')
            return self.send(200, {'ok': True}, headers=headers)

        if p == 'logout' and method == 'POST':
            secure = '; Secure' if identity.https_request(self) else ''
            headers = {'Set-Cookie': f'{COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0{secure}',
                       'Cache-Control': 'no-store'}
            return self.send(200, {'ok': True}, headers=identity.clear_flow(self, APP, headers))

        fn, m, _ = ext.find(method, p, True)              # public extension routes
        if fn:
            return fn(self, APP, m)

        if not self.authed():
            return self.err(401, 'Нужен вход')
        if not self.admin() and not self.viewer_may(method, p):
            return self.err(403, 'Это может только администратор')

        if p == 'clientlog' and method == 'POST':
            # the browser reports that a tap was delivered to another element than the one under the finger
            d = self.body()
            journal = getattr(APP, 'journal', None)
            if journal is not None:
                journal.add('system', 'Клиент: ' + str(d.get('msg') or '')[:200], level='warn',
                            data={'x': d.get('x'), 'y': d.get('y'), 'where': str(d.get('where') or '')[:80]})
            return self.send(200, {'ok': True})

        if p == 'ext' and method == 'GET':
            return self.send(200, {'loaded': ext.LOADED, 'failed': ext.FAILED, 'routes': [f'{a} /api/{b.pattern} ({r})' for a, b, _, _, r in ext.ROUTES]})

        if p == 'mfa' and method == 'GET':
            rec = APP.user_rec(self.current_user()['name'])
            with cfg.lock:
                factor = rec.get('mfa') or {}
                return self.send(200, {'enabled': bool(factor.get('secret')), 'remaining': len(factor.get('recovery') or [])},
                                 headers={'Cache-Control': 'no-store'})

        if p == 'mfa/start' and method == 'POST':
            d = self.body()
            rec = APP.user_rec(self.current_user()['name'])
            with APP.auth_lock:
                if APP.throttle(ip):
                    return self.err(429, 'Слишком много попыток, подожди несколько минут')
                with cfg.lock:
                    if not auth.check_password(str(d.get('password') or ''), rec.get('auth')):
                        APP.fails.setdefault(ip, []).append(time.time())
                        return self.err(403, 'Неверный пароль')
                    if rec.get('mfa'):
                        return self.err(409, 'Защита уже включена')
                    secret = mfa.secret_new()
                    APP.mfa_pending = {k: v for k, v in APP.mfa_pending.items() if time.time() - v['at'] < 300}
                    APP.mfa_pending[self.cookie()] = {'secret': secret, 'name': rec['name'], 'at': time.time()}
                return self.send(200, {'secret': secret, 'uri': mfa.uri(secret, rec['name'])}, headers={'Cache-Control': 'no-store'})

        if p == 'mfa/confirm' and method == 'POST':
            d = self.body()
            with APP.auth_lock:
                if APP.throttle(ip):
                    return self.err(429, 'Слишком много попыток, подожди несколько минут')
                pending = APP.mfa_pending.get(self.cookie())
                rec = APP.user_rec(self.current_user()['name'])
                if not pending or pending['name'] != rec['name'] or time.time() - pending['at'] >= 300:
                    return self.err(400, 'Настройка устарела, начни заново')
                step = mfa.match_step(pending['secret'], d.get('code'))
                if step is None:
                    APP.fails.setdefault(ip, []).append(time.time())
                    return self.err(400, 'Неверный код')
                plain, hashes = mfa.recovery_new()
                with cfg.lock:
                    if rec.get('mfa'):
                        return self.err(409, 'Защита уже включена')
                    previous_epoch = int(rec.get('epoch', 1))
                    rec['mfa'] = {'secret': pending['secret'], 'last': step, 'recovery': hashes}
                    rec['epoch'] = previous_epoch + 1
                    try:
                        cfg.save()
                    except Exception:
                        rec.pop('mfa', None)
                        rec['epoch'] = previous_epoch
                        raise
                    headers = self.session_headers(rec)
                APP.mfa_pending.pop(self.cookie(), None)
                headers['Cache-Control'] = 'no-store'
                return self.send(200, {'ok': True, 'recovery': plain}, headers=headers)

        if p == 'mfa/disable' and method == 'POST':
            d = self.body()
            with APP.auth_lock:
                if APP.throttle(ip):
                    return self.err(429, 'Слишком много попыток, подожди несколько минут')
                with cfg.lock:
                    rec = APP.user_rec(self.current_user()['name'])
                    if not auth.check_password(str(d.get('password') or ''), rec.get('auth')):
                        APP.fails.setdefault(ip, []).append(time.time())
                        return self.err(403, 'Неверный пароль')
                    factor = rec.get('mfa')
                    factor_before = dict(factor, recovery=list(factor.get('recovery') or [])) if factor else None
                    if not factor or not mfa.verify(factor, d.get('code')):
                        APP.fails.setdefault(ip, []).append(time.time())
                        return self.err(403, 'Неверный код')
                    previous_epoch = int(rec.get('epoch', 1))
                    rec.pop('mfa')
                    rec['epoch'] = previous_epoch + 1
                    try:
                        cfg.save()
                    except Exception:
                        rec['mfa'] = factor_before
                        rec['epoch'] = previous_epoch
                        raise
                    headers = self.session_headers(rec)
                return self.send(200, {'ok': True}, headers=headers)

        if p == 'password' and method == 'POST':
            d = self.body()
            with APP.auth_lock, cfg.lock:
                if not isinstance(d.get('password'), str) or len(d['password']) < 8:
                    return self.err(400, 'Пароль должен содержать хотя бы 8 символов')
                try:
                    rec = identity.confirm(self, APP, {'password': d.get('old'), 'code': d.get('code')})
                except identity.Rejection as e:
                    return self.err(e.status, str(e))
                if not rec:
                    return self.send(200, identity.FACTOR, headers=identity.NO_STORE)
                with identity.change(cfg, rec):
                    rec['auth'] = users.Users._password(d['password'])
                    identity.bump(rec)
                identity_mail.notify(APP, self, rec, 'Пароль Viora изменён. На других устройствах выполнен выход.')
                headers = identity.clear_flow(self, APP, self.session_headers(rec))
            return self.send(200, {'ok': True}, headers=headers)

        if p == 'users' and method == 'GET':
            return self.send(200, {'users': APP.users.list()})
        if p == 'users' and method == 'POST':
            d = self.body()
            try:
                u = APP.users.add(str(d.get('name') or '').strip(), str(d.get('password') or ''), str(d.get('role') or 'viewer'),
                                  self.cams_of(d), self.perms_of(d))
            except ValueError as e:
                return self.err(400, str(e))
            return self.send(200, {'ok': True, 'user': u})
        m = re.fullmatch(r'users/([^/]{2,384})', p)
        if m and method in ('PUT', 'DELETE'):
            name = urllib.parse.unquote(m.group(1))
            rec = APP.user_rec(name)
            if not rec:
                return self.err(404, 'Пользователь не найден')
            if method == 'DELETE':
                if rec['name'] == self.current_user()['name']:
                    return self.err(400, 'Себя удалить нельзя')
                need = self.confirm(self.body(), 'удаление пользователя')
                if need:
                    return
                APP.users.remove(rec['name'])
                return self.send(200, {'ok': True})
            d = self.body()
            try:
                if 'perms' in d:
                    d['perms'] = self.perms_of(d)
                elif 'cams' in d:
                    d['cams'] = self.cams_of(d)
                APP.users.edit(rec['name'], d)
            except ValueError as e:
                return self.err(400, str(e))
            return self.send(200, {'ok': True, 'users': APP.users.list()})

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
            if 'name' in d:
                cfg.data['settings']['name'] = re.sub(r'\s+', ' ', str(d.get('name') or '')).strip()[:40]
                if d.get('syncLocalName') is True:
                    cfg.data['settings'].pop('localRecorderName', None)
            if 'dualAuth' in d:
                cfg.data['settings']['dualAuth'] = bool(d.get('dualAuth'))
            if 'searchNets' in d:
                nets, err = discover.parse_cidrs(d.get('searchNets') or [])
                if err:
                    return self.send(200, {'ok': False, 'error': err})
                cfg.data['settings']['searchNets'] = [str(n) for n in nets]
            if 'keepDays' in d:
                v = int(d['keepDays'])
                if not 1 <= v <= 365:
                    return self.send(200, {'ok': False, 'error': 'Срок хранения: от 1 до 365 дней'})
                cfg.data['settings']['keepDays'] = v
            if 'eventDays' in d:
                v = int(d['eventDays'])
                if not 1 <= v <= 365:
                    return self.send(200, {'ok': False, 'error': 'Хранить события: от 1 до 365 дней'})
                cfg.data['settings']['eventDays'] = v
            if 'journalDays' in d:
                v = int(d['journalDays'])
                if not 1 <= v <= 365:
                    return self.send(200, {'ok': False, 'error': 'Хранить журнал: от 1 до 365 дней'})
                cfg.data['settings']['journalDays'] = v
            if 'journalMaxMb' in d:
                v = int(d['journalMaxMb'])
                if not 1 <= v <= 2048:
                    return self.send(200, {'ok': False, 'error': 'Предел журнала: от 1 до 2048 МБ'})
                cfg.data['settings']['journalMaxMb'] = v
            journal = getattr(APP, 'journal', None)
            if journal is not None:
                try:
                    journal.cleanup(keep_days=int(cfg.data['settings'].get('journalDays', 30)),
                                    max_mb=int(cfg.data['settings'].get('journalMaxMb', 64)))
                except Exception:
                    pass
            if 'telegram' in d:
                tg, err = telegram_fields(d['telegram'], cfg.data['settings'].get('telegram') or {})
                if err:
                    return self.send(200, {'ok': False, 'error': err})
                cfg.data['settings']['telegram'] = tg
            if 'notify' in d:
                n = d['notify'] if isinstance(d['notify'], dict) else {}
                quiet = []
                for q in (n.get('quiet') or [])[:4]:
                    if isinstance(q, list) and len(q) == 2 and all(isinstance(x, (int, float)) and 0 <= x <= 24 for x in q):
                        quiet.append([q[0], q[1]])
                old_notify = cfg.data['settings'].get('notify') or {}
                cfg.data['settings']['notify'] = {'motion': bool(n.get('motion')), 'offline': bool(n.get('offline')), 'system': bool(n.get('system', True)), 'object': bool(n.get('object', True)), 'quiet': quiet}
                if isinstance(old_notify.get('rules'), dict):        # the per-channel rules are set in another place
                    cfg.data['settings']['notify']['rules'] = old_notify['rules']
            if 'minFreePct' in d:
                v = int(d['minFreePct'])
                if not 3 <= v <= 50:
                    return self.send(200, {'ok': False, 'error': 'Запас места: от 3 до 50 %'})
                cfg.data['settings']['minFreePct'] = v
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
            return self.send(200, APP.identify(ip, d))
        if p == 'telegram/test' and method == 'POST':
            d = self.body()
            tg, err = telegram_fields(d, cfg.data['settings'].get('telegram') or {})
            if err:
                return self.send(200, {'ok': False, 'error': err})
            if not tg.get('token'):
                return self.send(200, {'ok': False, 'error': 'Впиши токен бота'})
            bot = notify.Telegram(tg['token'], tg.get('chats') or [])
            ok, text = bot.test()
            if ok and tg.get('chats'):
                ok = bot.send('Rack Rec: проверка уведомлений. Если ты это видишь — всё настроено.')
                text = 'Тестовое сообщение отправлено' if ok else 'Бот на связи, но написать в чат не смог: проверь ID чата и что ты нажал /start у бота'
            elif ok:
                text += '. Теперь впиши ID чата'
            return self.send(200, {'ok': ok, 'text': text})
        if p == 'events' and method == 'GET':
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            num = lambda k: float(q[k][0]) if q.get(k) and re.fullmatch(r'\d+(\.\d+)?', q[k][0]) else None
            kinds = [k for k in (q.get('kinds', [''])[0]).split(',') if k] or None
            evs = [e for e in APP.alarms.events.query(num('from'), num('to'), (q.get('cam') or [None])[0], kinds, min(int(num('limit') or 200), 1000))
                   if self.admin() or (e.get('cam') and self.may(e['cam']))]
            return self.send(200, {'events': evs}, headers={'Cache-Control': 'no-store'})
        m = re.fullmatch(r'events/([0-9a-f]{12})/snap\.jpg', p)
        if m and method == 'GET':
            sp = APP.alarms.events.snapshot_path(m.group(1))
            if not sp:
                return self.err(404, 'Нет снимка')
            with open(sp, 'rb') as fh:
                return self.send(200, fh.read(), 'image/jpeg', {'Cache-Control': 'private, max-age=86400'})
        if p == 'system' and method == 'GET':
            return self.send(200, {'health': APP.sys.get('health'), 'forecast': APP.sys.get('forecast'), 'measured': APP.sys.get('t'),
                                   'usage': storage.usage(APP.recorder), 'problems': APP.problems()}, headers={'Cache-Control': 'no-store'})
        if p == 'locks' and method == 'GET':
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            return self.send(200, {'locks': APP.locks.list((q.get('cam') or [None])[0])}, headers={'Cache-Control': 'no-store'})
        if p == 'locks' and method == 'POST':
            d = self.body()
            if not cfg.camera(str(d.get('cam') or '')):
                return self.err(404, 'Камера не найдена')
            lk = APP.locks.add(str(d['cam']), float(d.get('from') or 0), float(d.get('to') or 0), str(d.get('note') or '')[:200])
            return self.send(200, {'ok': True, 'lock': lk})
        m = re.fullmatch(r'(locks|shares)/([0-9a-f]+)', p)
        if m and method == 'DELETE':
            (APP.locks.remove if m.group(1) == 'locks' else APP.shares.revoke)(m.group(2))
            return self.send(200, {'ok': True})
        if p == 'shares' and method == 'GET':
            return self.send(200, {'shares': [dict(r, url='/s/' + r['id'] + '.' + APP.shares._sign(r)) for r in APP.shares.list()]}, headers={'Cache-Control': 'no-store'})
        if p == 'shares' and method == 'POST':
            d = self.body()
            if not cfg.camera(str(d.get('cam') or '')):
                return self.err(404, 'Камера не найдена')
            if not self.may(str(d['cam']), 'archive'):
                return self.err(403, 'Нет доступа к записям этой камеры')
            r = APP.shares.create(str(d['cam']), d.get('from'), d.get('to'), d.get('hours', 24), str(d.get('note') or ''))
            origin = cfg.data.get('rackAgent', {}).get('publicUrl', '')
            return self.send(200, {'ok': True, 'url': '/s/' + r['token'], 'publicUrl': origin, 'expires': r['expires']},
                             headers={'Cache-Control': 'no-store'})
        if p == 'creds' and method == 'GET':
            return self.send(200, {'creds': APP.creds.public()})
        if p == 'creds' and method == 'POST':
            d = self.body()
            c = APP.creds.add(d.get('user'), d.get('password'), d.get('label'))
            return self.send(200, {'ok': True, 'id': c['id'], 'creds': APP.creds.public()})
        m = re.fullmatch(r'creds/([0-9a-f]{8})', p)
        if m and method == 'DELETE':
            APP.creds.remove(m.group(1))
            return self.send(200, {'ok': True, 'creds': APP.creds.public()})
        if p == 'cameras/bulk' and method == 'POST':
            err = APP.bulk_start(self.body())
            return self.send(200, {'ok': not err, 'error': err or ''})
        if p == 'cameras/bulk' and method == 'GET':
            return self.send(200, APP.bulk, headers={'Cache-Control': 'no-store'})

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
            if d.get('credId'):
                if not APP.creds.get(str(d['credId'])):
                    return self.send(200, {'ok': False, 'error': 'Сохранённый пароль не найден'})
                d['user'], d['password'] = APP.login_of(d)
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
            APP.changed()
            if d.get('credId'):
                APP.creds.used(str(d['credId']))
            elif cam.get('user') and d.get('remember'):
                APP.creds.add(cam['user'], cam.get('password', ''))
            return self.send(200, {'ok': True, 'camera': APP.public(cam)})

        m = re.fullmatch(r'archive/([0-9a-f]{8})(?:/(days|clip))?', p)
        if m and method == 'GET':
            cid, sub = m.groups()
            if not self.may(cid, 'archive'):
                return self.err(403, 'Нет доступа к записям этой камеры')
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            if sub == 'days':
                return self.send(200, {'days': APP.recorder.days(cid)}, headers={'Cache-Control': 'no-store'})
            if sub == 'clip':
                try:
                    t_from, t_to = float(q.get('from', [''])[0]), float(q.get('to', [''])[0])
                except ValueError:
                    return self.err(400, 'Неверное время отрезка')
                tmp = os.path.join(DATA, 'tmp')
                os.makedirs(tmp, exist_ok=True)
                out = os.path.join(tmp, f'clip-{secrets.token_hex(6)}.mp4')
                try:
                    archive.export_clip(APP.recorder, cid, t_from, t_to, out)
                    cam = cfg.camera(cid)
                    label = re.sub(r'[^\w.-]+', '_', (cam or {}).get('name', cid), flags=re.A).strip('_') or cid
                    return self.send_file(out, 'video/mp4', f'{label}_{time.strftime("%Y-%m-%d_%H-%M-%S", time.localtime(t_from))}.mp4')
                except ValueError as e:
                    return self.err(400, str(e))
                finally:
                    try:
                        os.remove(out)
                    except OSError:
                        pass
            day = (q.get('day') or [time.strftime('%Y-%m-%d')])[0]
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day):
                return self.err(400, 'Неверная дата')
            d0 = time.mktime(time.strptime(day, '%Y-%m-%d'))
            segs = APP.recorder.segments(cid, day)
            evs = APP.alarms.events.query(d0, d0 + 86400, cid, ['motion'], 1000)
            return self.send(200, {'day': day, 'start': d0, 'end': d0 + 86400, 'segments': segs, 'events': evs,
                                   'timeline': archive.timeline(segs, d0, d0 + 86400), 'rec': APP.recorder.status().get(cid, {})},
                             headers={'Cache-Control': 'no-store'})

        m = re.fullmatch(r'cameras/([0-9a-f]{8})/ptz', p)
        if m:
            cam = cfg.camera(m.group(1))
            if not cam:
                return self.err(404, 'Камера не найдена')
            if method != 'GET' and not self.may(cam['id'], 'manage'):
                return self.err(403, 'Нет права управлять этой камерой')
            if ff.is_demo(cam):
                return self.send(200, {'ptz': False})
            host, user, pw = APP.host(cam), cam.get('user', ''), cam.get('password', '')
            try:
                if method == 'GET':
                    c = APP.ptz_cache.get(cam['id'])
                    if not c or time.time() - c[0] > 600:
                        c = (time.time(), ptz.ptz_info(host, user, pw))
                        APP.ptz_cache[cam['id']] = c
                    return self.send(200, c[1])
                d = self.body()
                info = (APP.ptz_cache.get(cam['id']) or (0, {}))[1]
                if not info.get('ptz'):
                    return self.send(200, {'ok': False, 'error': 'Камера не поворотная'})
                if d.get('op') == 'zoom_status' and info.get('zoom_range'):
                    return self.send(200, {'ok': True, 'position': ptz.zoom_status(host, user, pw, info['token'], info['zoom_range'])})
                if d.get('op') == 'zoom_absolute' and info.get('zoom_range'):
                    ptz.zoom_absolute(host, user, pw, info['token'], info['zoom_range'], d.get('position'))
                elif d.get('op') == 'move':
                    ptz.move(host, user, pw, info['token'], d.get('x', 0), d.get('y', 0), d.get('zoom', 0), d.get('seconds', .4))
                elif d.get('op') == 'goto':
                    ptz.goto_preset(host, user, pw, info['token'], str(d.get('preset') or ''))
                elif d.get('op') == 'save':
                    ptz.set_preset(host, user, pw, info['token'], str(d.get('name') or ''))
                    APP.ptz_cache.pop(cam['id'], None)
                else:
                    return self.err(400, 'Неизвестная команда')
                return self.send(200, {'ok': True})
            except (ptz.PTZError, onvif_error()) as e:
                return self.send(200, {'ok': False, 'ptz': False, 'error': str(e)})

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
                    if new['url'] != cam['url']:
                        cam.pop('nvr', None)
                    cam.update(new)
                    if 'schedule' not in new:
                        cam.pop('schedule', None)
                    if changed:
                        cam.pop('codec', None)
                        cam.pop('sub_codec', None)
                    if changed or not cam['enabled']:
                        APP.live.stop_camera(cid)
                        APP.status.pop(cid, None)
                        try:
                            os.remove(os.path.join(APP.snapdir, cid + '.jpg'))
                        except OSError:
                            pass
                    cfg.save()
                APP.changed()
                return self.send(200, {'ok': True, 'camera': APP.public(cam)})
            if sub is None and method == 'DELETE':
                need = self.confirm(self.body(), 'удаление камеры')
                if need:
                    return
                APP.retention.prepare_camera_removal(cid)
                try:
                    bridge = getattr(APP, 'analytics', None)
                    with (bridge.lock if bridge else cfg.lock), cfg.lock:
                        prior = cfg.cameras
                        old_ai = cfg.data.get('frigate')
                        cfg.data['cameras'] = [c for c in prior if c['id'] != cid]
                        try:
                            if old_ai:
                                from .analytics import without_camera
                                cfg.data['frigate'] = without_camera(old_ai, cid)
                            cfg.save()
                        except Exception:
                            cfg.data['cameras'] = prior
                            if old_ai:
                                cfg.data['frigate'] = old_ai
                            raise
                        if bridge:
                            bridge.forget(cid)
                except Exception:
                    if cfg.camera(cid):
                        APP.retention.cancel_camera_removal(cid)
                    raise
                APP.live.stop_camera(cid)
                APP.changed()
                APP.status.pop(cid, None)
                try:
                    os.remove(os.path.join(APP.snapdir, cid + '.jpg'))
                except OSError:
                    pass
                try:
                    APP.alarms.camera_removed(cid, APP.retention)
                except OSError:
                    return self.err(503, 'Камера удалена. Очистка аналитики отложена до восстановления доступа к диску')
                return self.send(200, {'ok': True})
            if sub in ('snapshot.jpg', 'live') and not cam.get('enabled', True):
                return self.err(409, 'Камера выключена')
            if sub == 'snapshot.jpg' and method == 'GET':
                try:
                    jpg = APP.snapshot(cam, preview=True)
                except ff.FFError as e:
                    return self.err(502, str(e))
                return self.send(200, jpg, 'image/jpeg', {'Cache-Control': 'no-store'})
            if sub == 'live' and method == 'POST':
                # quality 'sub' = the camera's light stream (the multi-view grid): its own HLS session «<id>-s»
                request = self.body()
                light = request.get('quality') == 'sub' and cam.get('sub') and not ff.is_demo(cam)
                # A low-resolution HEVC stream requires software transcoding.
                # Prefer the original H.264 stream when Viora can pass it through.
                if light and request.get('preferCopy', cfg.data['settings'].get('preferCopy', True)) and cam.get('sub_codec') in ('hevc', 'h265') and cam.get('codec') == 'h264':
                    light = False
                key, src = (cid + '-s', dict(cam, id=cid + '-s', url=cam['sub'])) if light else (cid, cam)
                try:
                    codec = cam.get('sub_codec' if light else 'codec')
                    if not codec and not ff.is_demo(cam):
                        info = ff.probe(src)
                        with cfg.lock:
                            if light:
                                cam['sub_codec'] = info['codec']
                            else:
                                cam.update(info)
                            cfg.save()
                        codec = info['codec']
                    APP.live.start(src, codec or 'h264', self.viewer_key())
                except ff.FFError as e:
                    return self.err(502, str(e))
                return self.send(200, {'ok': True, 'url': f'/live/{key}/index.m3u8', 'quality': 'sub' if light else 'main'})
            if sub == 'reboot' and method == 'POST':
                if ff.is_demo(cam):
                    return self.send(200, {'ok': False, 'error': 'Демо-камеру перезагружать незачем'})
                try:
                    discover.reboot(APP.host(cam), cam.get('user', ''), cam.get('password', ''))
                except discover.CamError as e:
                    return self.send(200, {'ok': False, 'error': str(e)})
                APP.live.stop_camera(cid)
                return self.send(200, {'ok': True})
            if sub == 'live/stop' and method == 'POST':
                APP.live.stop_camera(cid, self.viewer_key())
                return self.send(200, {'ok': True})
        fn, m, role = ext.find(method, p, False)          # extension routes (rackrec/api_*.py)
        if fn:
            if role == 'admin' and not self.admin():
                return self.err(403, 'Это может только администратор')
            return fn(self, APP, m)
        return self.err(404, 'Не найдено')

    # what a viewer may do: (method, route, right) — the right is checked for the camera in the route
    VIEWER_ROUTES = [
        ('GET', r'events', 'view'), ('GET', r'events/([0-9a-f]{12})/snap\.jpg', 'view'), ('POST', r'password', None),
        ('GET', r'archive/([0-9a-f]{8})(?:/(?:days|clip))?', 'archive'), ('POST', r'shares', 'archive'),
        ('GET', r'cameras/([0-9a-f]{8})/snapshot\.jpg', 'view'), ('POST', r'cameras/([0-9a-f]{8})/live(?:/stop)?', 'view'),
        ('GET', r'cameras/([0-9a-f]{8})/ptz', 'view'), ('POST', r'cameras/([0-9a-f]{8})/ptz', 'manage'),
        ('POST', r'clientlog', None),
        ('GET', r'mfa', None), ('POST', r'mfa/(?:start|confirm|disable)', None),
    ]

    def viewer_may(self, method, p):
        """a viewer: own password, and only what his rights allow (live, archive, events, sharing a piece)"""
        if ext.find(method, p, False)[2] == 'viewer':
            return True
        for meth, rx, right in self.VIEWER_ROUTES:
            m = re.fullmatch(rx, p) if meth == method else None
            if m:
                if right is None:
                    return True
                if m.groups() and m.group(1) and len(m.group(1)) == 8:
                    return self.may(m.group(1), right)
                if p.startswith('events/'):
                    ev = APP.alarms.events.get(m.group(1))
                    return bool(ev) and self.may(ev.get('cam'), right)
                return True
        return False

    def cams_of(self, d):
        cams = d.get('cams')
        if cams is None:
            return None
        if not isinstance(cams, list):
            raise ValueError('Камеры передаются списком')
        return [c for c in cams if isinstance(c, str) and APP.cfg.camera(c)]

    def perms_of(self, d):
        """{camera id (or '*'): ['view','archive','manage']} from a request; unknown cameras are dropped"""
        if 'perms' not in d:
            return None
        perms = users.Users._perms(d['perms']) or {}
        return {cid: rights for cid, rights in perms.items() if cid == users.ALL_CAMS or APP.cfg.camera(cid)}

    def cam_from(self, d, old):
        return camera_fields(d, old)


RECORD_MODES = ('off', 'continuous', 'motion', 'schedule')


def camera_fields(d, old):
    """Validate camera fields from a request. old=existing camera: fields missing from the request keep their value, empty password keeps the saved one."""
    old = old or {}
    name = str(d.get('name') or old.get('name') or '').strip()[:60]
    raw_user = str(d['user']) if 'user' in d else old.get('user', '')
    url, user, pw = ff.normalize(str(d.get('url') or old.get('url') or ''), raw_user, str(d.get('password') or ''))
    if old and not pw and user == old.get('user', ''):
        pw = old.get('password', '')               # password field left blank = keep the saved one
    if not name:
        raise ValueError('Дай камере имя')
    transport = 'udp' if d.get('transport', old.get('transport')) == 'udp' else 'tcp'
    sub = ''
    raw_sub = str(d['sub']).strip() if 'sub' in d else old.get('sub', '')
    if raw_sub:
        sub = ff.normalize(raw_sub)[0]
    record = d.get('record', old.get('record', 'off'))
    if record not in RECORD_MODES:
        raise ValueError('Неизвестный режим записи')
    mo = d.get('motion', old.get('motion'))
    if mo in (None, 'off') or (isinstance(mo, dict) and mo.get('source') in (None, 'off')):
        mo = None
    elif isinstance(mo, dict) and mo.get('source') in ('video', 'camera'):
        try:
            sens = max(1, min(10, int(mo.get('sens', 5))))
        except (TypeError, ValueError):
            raise ValueError('Чувствительность: от 1 до 10')
        mask = []
        for r in (mo.get('mask') or [])[:8]:             # areas where motion does not count: [x, y, w, h] as parts of the frame
            if not (isinstance(r, list) and len(r) == 4 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in r)):
                raise ValueError('Маска: прямоугольники [x, y, ширина, высота] в долях кадра')
            x, y, w, h = (max(0.0, min(1.0, float(v))) for v in r)
            if w > 0.005 and h > 0.005:
                mask.append([round(x, 4), round(y, 4), round(min(w, 1 - x), 4), round(min(h, 1 - y), 4)])
        mo = {'source': mo['source'], 'sens': sens, 'mask': mask}
    else:
        raise ValueError('Неизвестный детектор движения')
    sch = None
    if record == 'schedule':                          # weekly plan: {default, rules: [{days 0..6 (Mon=0), from 'HH:MM', to 'HH:MM', mode}]}
        raw = d.get('schedule', old.get('schedule'))
        if not isinstance(raw, dict):
            raise ValueError('Задай расписание записи')
        modes = ('off', 'continuous', 'motion')
        default = raw.get('default', 'off')
        if default not in modes:
            raise ValueError('Неизвестный режим в расписании')
        rules = []
        for r in (raw.get('rules') or [])[:12]:
            ok = isinstance(r, dict) and r.get('mode') in modes and isinstance(r.get('days'), list) and r['days'] \
                and all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 6 for x in r['days']) \
                and all(isinstance(r.get(k), str) and re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', r[k]) for k in ('from', 'to'))
            if not ok:
                raise ValueError('Правило расписания: дни, время «ЧЧ:ММ» с/по и режим')
            rules.append({'days': sorted(set(r['days'])), 'from': r['from'], 'to': r['to'], 'mode': r['mode']})
        sch = {'default': default, 'rules': rules}
    out = {'name': name, 'url': url, 'sub': sub, 'user': user[:80], 'password': pw[:120], 'transport': transport,
           'enabled': bool(d.get('enabled', old.get('enabled', True))), 'record': record, 'motion': mo}
    if sch:
        out['schedule'] = sch
    # write sound with the video (Surveillance Station keeps this per camera too)
    out['audio_rec'] = bool(d.get('audio_rec', old.get('audio_rec', False)))
    # archive quota for this camera in GB (None = the global retention rules only)
    quota_gb = d.get('quota_gb', old.get('quota_gb'))
    if quota_gb in ('', None):
        out['quota_gb'] = None
    else:
        try:
            q = float(quota_gb)
        except (TypeError, ValueError):
            raise ValueError('Квота архива: число в ГБ или пусто')
        if not (0 < q <= 100000):
            raise ValueError('Квота архива: от 0.1 до 100000 ГБ')
        out['quota_gb'] = round(q, 2)
    # how much of the recording around an event is kept (Surveillance Station: pre_rec_time / post_rec_time)
    raw_pre = d.get('pre_rec', old.get('pre_rec', 10))
    raw_post = d.get('post_rec', old.get('post_rec', 20))
    if isinstance(raw_pre, bool) or isinstance(raw_post, bool):
        raise ValueError('Запись по событию: до и после события — число секунд')
    try:
        pre_rec = int(raw_pre)
        post_rec = int(raw_post)
    except (TypeError, ValueError):
        raise ValueError('Запись по событию: до и после события — число секунд')
    if not (0 <= pre_rec <= 120 and 0 <= post_rec <= 600):
        raise ValueError('Запись по событию: до события 0–120 с, после события 0–600 с')
    out['pre_rec'], out['post_rec'] = pre_rec, post_rec
    # guard: which arm modes watch this camera (perimeter = «Дома» and «Ушёл», inside = only «Ушёл») and the zones where motion counts
    guard = d.get('guard', old.get('guard', 'off'))
    if guard not in ('off', 'perimeter', 'inside'):
        raise ValueError('Охрана камеры: off | perimeter | inside')
    out['guard'] = guard
    zones = []
    for z in (d.get('zones', old.get('zones')) or [])[:4]:
        pts = z.get('pts') if isinstance(z, dict) else None
        if not (isinstance(pts, list) and 3 <= len(pts) <= 16 and all(isinstance(p, list) and len(p) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in p) for p in pts)):
            raise ValueError('Зона охраны: от 3 до 16 точек [x, y] в долях кадра')
        zones.append({'name': str(z.get('name') or 'Зона %d' % (len(zones) + 1))[:30], 'on': bool(z.get('on', True)),
                      'pts': [[round(max(0.0, min(1.0, float(x))), 4), round(max(0.0, min(1.0, float(y))), 4)] for x, y in pts]})
    out['zones'] = zones
    lt = d.get('light', old.get('light'))
    if lt:
        if not (isinstance(lt, dict) and lt.get('mode') in ('off', 'always', 'motion', 'night')):
            raise ValueError('Свет: режим off | always | motion | night')
        kind = lt.get('kind') if lt.get('kind') in ('aux', 'relay') else 'aux'
        out['light'] = {'mode': lt['mode'], 'kind': kind, 'on': str(lt.get('on') or '')[:64], 'off': str(lt.get('off') or '')[:64],
                        'token': str(lt.get('token') or '')[:64], 'hold': max(5, min(600, int(lt.get('hold') or 30) if str(lt.get('hold') or '30').isdigit() else 30))}
    return out


def schedule_text(sch):
    if not sch:
        return ''
    try:
        from .schedule import describe
        return describe(sch)
    except Exception:
        return ''


def onvif_error():
    from .onvif import OnvifError
    return OnvifError


def telegram_public(tg):
    return {'enabled': bool(tg.get('enabled')), 'chats': list(tg.get('chats') or []), 'hasToken': bool(tg.get('token'))}


def telegram_fields(d, old):
    """-> (settings, error). An empty token keeps the saved one; the token never goes back to the browser."""
    if not isinstance(d, dict):
        return None, 'Неверные настройки Telegram'
    token = str(d.get('token') or '').strip() or old.get('token', '')
    if token and not re.fullmatch(r'\d{5,}:[A-Za-z0-9_-]{20,}', token):
        return None, 'Токен бота выглядит так: 123456789:AAE… (его даёт @BotFather)'
    raw = d.get('chats', old.get('chats') or [])
    if isinstance(raw, str):
        raw = re.split(r'[,\s;]+', raw)
    chats = [str(c).strip() for c in raw if str(c).strip()][:5]
    if any(not re.fullmatch(r'-?\d{3,20}|@[A-Za-z0-9_]{4,40}', c) for c in chats):
        return None, 'ID чата — число (его покажет бот @userinfobot) или @имя канала'
    return {'token': token, 'chats': chats, 'enabled': bool(d.get('enabled', old.get('enabled', False)))}, None

class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64

    def handle_error(self, request, client_address):
        """a client that closed the connection is not an error worth a traceback in the log"""
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def main():
    global APP
    APP = App()
    ext.load(APP)
    if ext.FAILED:
        print('extensions failed:', ', '.join(ext.FAILED), flush=True)
    srv = Server((os.environ.get('RR_BIND', '0.0.0.0'), PORT), Handler)
    from . import update_boot
    update_boot.mark_healthy()

    def bye(*_):
        ext.stop()
        APP.live.stop_all()
        APP.recorder.stop_all()
        APP.alarms.stop_all()
        APP.cfg.save()
        threading.Thread(target=srv.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)
    print(f'Rack Rec {VERSION} on :{PORT}, data {DATA}, ffmpeg {ff.version() or "NOT FOUND"}', flush=True)
    srv.serve_forever()
    APP.live.stop_all()
