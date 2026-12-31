"""Self-hosted Hub. The recorder opens all connections; media only lives in RAM."""
import base64
import collections
import copy
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from contextlib import contextmanager

from . import hub_media, identity
from .identity import Rejection, require

SITE = r'[0-9a-f]{16}'
CAM = r'[0-9a-f]{8}'
JOB = r'[0-9a-f]{32}'
TOKEN = r'[A-Za-z0-9_-]{43}'
MAX_SITES = 128
MAX_CAMERAS = 256
PAIR_TTL = 600
POLL_TIME = 16
FRESH = 50
JOB_TTL = 23
PART = 512 * 1024
MAX_JOBS = 192
MAX_BUFFER = 64 * 1024 * 1024
NVR = {'nvr_cap', 'nvr_start', 'nvr_status', 'nvr_stop', 'nvr_video'}
ARCHIVE = {'days', 'archive', 'recording'} | NVR
LIVE = {'live', 'stop', 'playlist', 'segment'}
ADMIN = {'admin_read', 'admin_write'}
OPERATIONS = ARCHIVE | LIVE | {'events', 'snapshot'}
UNAVAILABLE = 'Объект не на связи. Проверь подключение на объекте.'
DENIED = 'Нет доступа к этому объекту или камере.'
INVALID_CODE = 'Код не подходит или уже истёк. Создай новый код на Hub.'
STALE = 'Настройки изменились. Обнови раздел и повтори действие.'
BUSY = 'Много запросов к объекту. Повтори через несколько секунд.'


def digest(value):
    return hashlib.sha256(value.encode('ascii')).hexdigest()


def pair_key(value):
    require(isinstance(value, str) and len(value) <= 64 and value.isascii(), INVALID_CODE)
    key = value.strip().replace('-', '').replace(' ', '').upper()
    require(re.fullmatch(r'[A-Z2-7]{24}', key), INVALID_CODE)
    return digest(key)


def label(value):
    require(isinstance(value, str) and 1 <= len(value.strip()) <= 60
            and not re.search(r'[\x00-\x1f\x7f]', value), 'Дай объекту название до 60 знаков.')
    return value.strip()


def selection(value, valid_ids):
    if value is None:
        return None
    require(isinstance(value, list) and 1 <= len(value) <= MAX_CAMERAS
            and all(isinstance(c, str) and c in valid_ids for c in value),
            'Выбери доступные камеры или разреши все камеры.')
    return sorted(set(value))


def parse_catalog(rows):
    require(isinstance(rows, list) and len(rows) <= MAX_CAMERAS, 'Неверный список камер.')
    result = {}
    for c in rows:
        require(isinstance(c, dict) and isinstance(c.get('id'), str) and re.fullmatch(CAM, c['id'])
                and c['id'] not in result and isinstance(c.get('name'), str) and len(c['name']) <= 96,
                'Неверные данные камеры.')
        name = c['name'].strip()
        if not name or re.search(r'[\x00-\x1f\x7f]|://|@|(?:[0-9]{1,3}\.){3}[0-9]{1,3}', name):
            name = 'Камера'
        result[c['id']] = dict(id=c['id'], name=name, online=(c['online'] if type(c.get('online')) is bool else None),
                               recording=c.get('recording') is True, hasSub=c.get('hasSub') is True,
                               hasAudio=c.get('hasAudio') is True)
    return result


class Job:
    def __init__(self, site, op, cid, args, owner):
        self.owner = owner
        self.site = site
        self.key = secrets.token_hex(16)
        self.command = dict(id=self.key, op=op, cid=cid, args=args)
        self.done = threading.Event()
        self.sent = False
        self.status = 0
        self.meta = {}
        self.body = bytearray()
        self.total = None

    def cancel(self):
        self.status = 0
        self.done.set()


class Hub:
    def __init__(self, app):
        self.app, self.cfg = app, app.cfg
        # Only wake the site's own long poll, even if a large Hub is busy.
        self.waiting = {}
        self.pending = {}
        self.catalogs = {}
        self.managed = set()
        self.seen = {}
        self.queue = collections.defaultdict(collections.deque)
        self.polling = collections.Counter()
        self.runs = {}
        self.jobs = {}
        self.buffered = 0
        self.stopped = False
        self.joining = False
        self.connector = None
        self.status = None
        if os.environ.get('RR_HUB_ENABLED') == '1' and 'enabled' not in self.data:
            require(self.origin, 'Для Hub нужен HTTPS-адрес.')
            with self.edit() as hub:
                hub['enabled'] = True

    @property
    def data(self):
        return self.cfg.data.get('hub', {})

    @property
    def origin(self):
        return self.cfg.data.get('identity', {}).get('origin', '')

    @property
    def enabled(self):
        return bool(self.origin and self.data.get('enabled'))

    @property
    def sites(self):
        return self.data.get('sites', {})

    @property
    def revision(self):
        return self.data.get('revision', '')

    @contextmanager
    def edit(self, grants=False, origin=False):
        """One atomic save, also when a site and all its user grants change."""
        with self.cfg.lock:
            old = self.cfg.data.get('hub')
            previous = self.cfg.data.get('identity')
            users = [(u, u.get('hubAccess')) for u in self.cfg.data['users']] if grants else []
            hub = copy.deepcopy(old or {})
            self.cfg.data['hub'] = hub
            if origin:
                self.cfg.data['identity'] = copy.deepcopy(previous or {})
            try:
                yield hub
                hub['revision'] = secrets.token_hex(12)
                self.cfg.save()
            except Exception:
                for d, key, value in [(self.cfg.data, 'hub', old), (self.cfg.data, 'identity', previous)] + [
                        (u, 'hubAccess', v) for u, v in users]:
                    if value is None:
                        d.pop(key, None)
                    else:
                        d[key] = value
                raise

    def expire(self):
        for sid, inv in list(self.pending.items()):
            u = self.app.user_rec(inv['actor'])
            if (inv['deadline'] <= time.monotonic() or not u or u.get('role') != 'admin'
                    or inv['epoch'] != u.get('epoch', 1) or inv['origin'] != self.origin):
                self.pending.pop(sid, None)

    def is_fresh(self, sid):
        return sid in self.seen and time.monotonic() - self.seen[sid][0] < FRESH

    @staticmethod
    def grant(rec, sid):
        if rec.get('role') == 'admin':
            return dict(cameras=None, archive=True)
        return rec.get('hubAccess', {}).get(sid)

    def site(self, rec, sid, detail=False, admin=False):
        row = self.sites.get(sid)
        access = self.grant(rec, sid)
        require(row and access and (self.enabled or admin), DENIED, 403)
        online = self.enabled and self.is_fresh(sid)
        catalog, archive = self.catalogs.get(sid, ({}, False))
        ids = access['cameras']
        rights = ['view', 'archive'] if archive and access['archive'] else ['view']
        cams = [c for c in catalog.values() if ids is None or c['id'] in ids]
        result = dict(id=sid, name=row['name'], online=online, lastSeen=self.seen.get(sid, (0, 0))[1],
                      total=len(cams), recording=sum(int(c['recording']) for c in cams) if online else 0)
        if rec['role'] == 'admin':
            result['manage'] = sid in self.managed
        if detail:
            result.update(cameras=[dict(c, rights=rights, online=online and c['online'],
                                        recording=online and c['recording']) for c in cams],
                          archive=archive and access['archive'])
        if admin:
            result.update(pending=False, expires=0, grants=[
                dict(name=u['name'], **copy.deepcopy(u['hubAccess'][sid])) for u in self.cfg.data['users']
                if u['role'] == 'viewer' and sid in u.get('hubAccess', {})])
        return result

    def summary(self, h):
        with self.cfg.lock:
            try:
                rec = identity.current(h, self.app)
            except Rejection:
                return dict(enabled=False, sites=[])
            sites = ([self.site(rec, sid) for sid in self.sites if self.grant(rec, sid)]
                     if self.enabled and rec else [])
            return dict(enabled=self.enabled, sites=sites)

    def config(self, h):
        with self.cfg.lock:
            self.expire()
            rec = identity.current(h, self.app)
            require(rec['role'] == 'admin', DENIED, 403)
            if not identity.request_origin(h):
                return dict(secure=False, origin=self.origin)
            sites = [self.site(rec, sid, True, True) for sid in self.sites]
            sites.extend(dict(id=sid, name=invite['name'], online=False, pending=True,
                              expires=invite['expires'], total=0, recording=0, lastSeen=0, cameras=[], grants=[])
                         for sid, invite in self.pending.items())
            viewers = [u['name'] for u in self.cfg.data['users'] if u['role'] == 'viewer' and u.get('auth')]
            conn = self.data.get('connection')
            public = None
            if conn:
                public = {k: copy.deepcopy(conn[k]) for k in ('id', 'name', 'origin', 'archive', 'cameras')}
                public['manage'] = conn.get('manage') is True and conn['cameras'] is None
                public.update(self.status or dict(online=False, lastSeen=0, status='connecting'))
            current_origin = identity.request_origin(h)
            return dict(enabled=self.enabled, origin=self.origin or (current_origin if current_origin.startswith('https:') else ''),
                        secure=bool(current_origin), revision=self.revision, sites=sites, viewers=viewers,
                        connection=public, fixed=bool(identity.pinned_origin()))

    def configure(self, body):
        enabled = body.get('enabled')
        require(isinstance(enabled, bool), 'Выбери состояние Hub.')
        origin = identity.origin_of(body.get('origin', ''))
        require(origin or not enabled, 'Для Hub укажи защищённый адрес этого сервера.')
        require(not self.origin or origin == self.origin,
                'Здесь нужен адрес из раздела «Вход и восстановление».', 409)
        with self.edit(origin=bool(origin and not self.origin)) as data:
            if origin and not self.origin:
                self.cfg.data['identity'].update(origin=origin, revision=secrets.token_hex(12))
            data['enabled'] = enabled
        if not enabled:
            self.pending.clear()
            for sid in self.sites:
                self.cancel(sid)
            self.seen.clear()
        for condition in self.waiting.values():
            condition.notify_all()

    def invite(self, actor, value):
        self.expire()
        require(self.enabled, 'Сначала включи Hub.', 409)
        require(len(self.sites) + len(self.pending) < MAX_SITES, 'Достигнут предел объектов.', 409)
        name = label(value)
        require(not any(row['name'].casefold() == name.casefold()
                        for row in [*self.sites.values(), *self.pending.values()]),
                'Такой объект уже есть. Дай ему другое название.', 409)
        sid = secrets.token_hex(8)
        code = base64.b32encode(secrets.token_bytes(15)).decode('ascii')
        expires = int(time.time()) + PAIR_TTL
        self.pending[sid] = dict(name=name, digest=pair_key(code), actor=actor['name'],
                                 epoch=actor.get('epoch', 1), origin=self.origin,
                                 expires=expires, deadline=time.monotonic() + PAIR_TTL)
        return dict(ok=True, origin=self.origin, id=sid, expires=expires,
                    pairCode='-'.join(code[i:i+4] for i in range(0, len(code), 4)))

    def enroll(self, body):
        key = pair_key(body.get('pairCode'))
        token = body.get('digest')
        require(isinstance(token, str) and re.fullmatch('[a-f0-9]{64}', token), INVALID_CODE)
        with self.cfg.lock:
            self.expire()
            item = next(((s, inv) for s, inv in self.pending.items()
                         if hmac.compare_digest(key, inv.get('digest', ''))), None)
            require(self.enabled and item, INVALID_CODE, 403)
            sid, inv = item
            # Consume the invitation immediately but persist no phantom site if
            # this response gets lost before the recorder has saved its key.
            inv.pop('digest')
            inv['handshake'] = token
            inv['deadline'] = max(inv['deadline'], time.monotonic() + 60)
            return dict(ok=True, name=inv['name'], id=sid)

    def access(self, h, sid, op, cid):
        rec = identity.current(h, self.app)
        self.check_grant(rec, sid, op, cid)
        return rec['name'], rec.get('epoch', 1), self.cfg.data.get('epoch', 1)

    def valid_job(self, job):
        name, epoch, server_epoch = job.owner
        user = self.app.user_rec(name)
        try:
            require(user and user.get('auth') and user.get('epoch', 1) == epoch and
                    self.cfg.data.get('epoch', 1) == server_epoch, DENIED, 403)
            self.check_grant(user, job.site, job.command['op'], job.command['cid'])
            return True
        except Rejection:
            job.cancel()
            return False

    def check_grant(self, rec, sid, op, cid):
        if op in ADMIN:
            require(self.enabled and sid in self.sites and rec['role'] == 'admin'
                    and sid in self.managed and cid is None, DENIED, 403)
            require(self.is_fresh(sid), UNAVAILABLE, 503)
            return
        grant = self.grant(rec, sid)
        require(self.enabled and sid in self.sites and grant and op in OPERATIONS, DENIED, 403)
        require(grant['cameras'] is None or cid in grant['cameras'], DENIED, 403)
        require(op not in ARCHIVE or grant['archive'], DENIED, 403)
        require(self.is_fresh(sid), UNAVAILABLE, 503)
        catalog, archive = self.catalogs[sid]
        require(cid in catalog and (op not in ARCHIVE or archive), DENIED, 403)

    def update(self, sid, body):
        require(sid in self.sites, 'Нет такого объекта.', 404)
        name = label(body.get('name'))
        require(not any(k != sid and row['name'].casefold() == name.casefold()
                        for k, row in {**self.sites, **self.pending}.items()),
                'Такой объект уже есть.', 409)
        grants = body.get('grants')
        require(isinstance(grants, list) and len(grants) <= 1024, 'Проверь список пользователей.')
        parsed = {}
        catalog = self.catalogs.get(sid, ({}, False))[0]
        for g in grants:
            require(isinstance(g, dict) and isinstance(g.get('name'), str) and
                    isinstance(g.get('archive'), bool), 'Проверь доступ к камерам.')
            rec = self.app.user_rec(g['name'])
            require(rec and rec['role'] == 'viewer' and rec.get('auth') and g['name'] == rec['name'] and g['name'] not in parsed,
                    'Проверь список пользователей.')
            existing = (rec.get('hubAccess', {}).get(sid) or {}).get('cameras') or []
            parsed[g['name']] = dict(archive=g['archive'],
                                     cameras=selection(g.get('cameras', []), set(catalog) | set(existing)))
        with self.edit(grants=True) as data:
            data['sites'][sid]['name'] = name
            self.set_grants(sid, parsed)
        for job in self.jobs.values():
            if job.site == sid:
                self.valid_job(job)

    def set_grants(self, sid, grants):
        for rec in self.cfg.data['users']:
            updated = dict(rec.get('hubAccess', {}))
            updated.pop(sid, None)
            if rec['name'] in grants:
                updated[sid] = grants[rec['name']]
            if updated:
                rec['hubAccess'] = updated
            else:
                rec.pop('hubAccess', None)

    def remove(self, sid):
        if self.pending.pop(sid, None):
            return
        require(sid in self.sites, 'Объект уже отключён.', 404)
        with self.edit(grants=True) as data:
            del data['sites'][sid]
            self.set_grants(sid, {})
        self.cancel(sid)
        self.catalogs.pop(sid, None)
        self.seen.pop(sid, None)

    def cancel(self, sid):
        condition = self.waiting.pop(sid, None)
        if condition:
            condition.notify_all()
        self.queue.pop(sid, None)
        self.managed.discard(sid)
        self.runs.pop(sid, None)
        for job in self.jobs.values():
            if job.site == sid:
                job.cancel()

    def stop(self):
        with self.cfg.lock:
            self.stopped = True
            for sid in self.sites:
                self.cancel(sid)
            if self.connector:
                self.connector.stop()

    def authorize_agent(self, h, handshake=False):
        require(identity.configured(self.cfg, h) and identity.https_request(h), 'Нужен адрес Hub по HTTPS.', 403)
        values = h.headers.get_all('Authorization', [])
        m = re.fullmatch(r'Bearer (' + SITE + r')\.(' + TOKEN + ')', values[0]) if len(values) == 1 else None
        row = self.sites.get(m[1]) if m else None
        expected = row.get('digest') if row else None
        if not expected and m and handshake:
            self.expire()
            expected = self.pending.get(m[1], {}).get('handshake')
        require(m and expected and hmac.compare_digest(expected, digest(m[2])),
                'Подключение отозвано.', 401)
        require(self.enabled and not self.stopped, 'Hub выключен.', 503)
        return m[1]

    def allow_payload(self, h, path, length):
        poll = path == '/api/hub/agent/poll'
        reply = re.fullmatch(r'/api/hub/agent/result/(' + JOB + ')', path)
        if not ((poll and length <= 192 * 1024) or (reply and length <= PART)):
            return False
        with self.cfg.lock:
            try:
                sid = self.authorize_agent(h, handshake=poll)
                if reply:
                    job = self.jobs.get(reply[1])
                    return bool(job and job.sent and job.site == sid and not job.done.is_set())
                return True
            except Rejection:
                return False

    def request(self, h, site, op, cid, args, *, confirmed=None):
        """One typed operation. Recheck the live user and camera after waiting."""
        with self.cfg.lock:
            owner = self.access(h, site, op, cid)
            require(op != 'admin_write' or owner == confirmed, DENIED, 403)
            require(not self.stopped and len(self.jobs) < MAX_JOBS
                    and sum(j.site == site for j in self.jobs.values()) < 36, BUSY, 429)
            if op in LIVE or op in NVR:
                args = dict(args, viewer=identity.fingerprint(self.cfg, 'hub-stream', site, h.cookie())[:24])
            job = Job(site, op, cid, args, owner)
            self.jobs[job.key] = job
            self.queue[site].append(job.key)
            if site in self.waiting:
                self.waiting[site].notify()
        try:
            completed = job.done.wait(JOB_TTL)
            with self.cfg.lock:
                require(self.access(h, site, op, cid) == owner, DENIED, 403)
                require(completed and job.status, 'Объект не успел ответить.', 504)
                return job.status, job.meta, bytes(job.body)
        finally:
            with self.cfg.lock:
                self.jobs.pop(job.key, None)
                self.buffered -= len(job.body)
                if not job.sent and self.queue.get(site):
                    try:
                        self.queue[site].remove(job.key)
                    except ValueError:
                        pass

    def poll(self, h, body):
        slots, run = body.get('slots'), body.get('run')
        require(isinstance(run, str) and re.fullmatch(SITE, run), 'Неверный сеанс объекта.')
        require(type(slots) is int and 1 <= slots <= 6, 'Проверь число потоков.')
        with self.cfg.lock:
            sid = self.authorize_agent(h, handshake=True)
            if self.runs.get(sid) != run:
                if body.get('hello') is not True:
                    return dict(refresh=True, jobs=[])
                require('cameras' in body, 'Нет списка камер.')
                if sid in self.runs:
                    self.cancel(sid)
                self.runs[sid] = run
            require(self.polling[sid, run] < 2, BUSY, 429)
            if 'cameras' in body:
                catalog = parse_catalog(body['cameras'])
                if sid not in self.sites:
                    inv = self.pending[sid]
                    with self.edit() as data:
                        data.setdefault('sites', {})[sid] = dict(name=inv['name'], digest=inv['handshake'])
                    del self.pending[sid]
                self.catalogs[sid] = catalog, body.get('archive') is True
                if body.get('manage') is True:
                    self.managed.add(sid)
                else:
                    self.managed.discard(sid)
            if sid not in self.catalogs:
                return dict(refresh=True, jobs=[])
            self.seen[sid] = (time.monotonic(), int(time.time()))
            self.polling[sid, run] += 1
            try:
                deadline = time.monotonic() + POLL_TIME
                while body.get('hello') is not True and not self.queue.get(sid) and deadline > time.monotonic():
                    if sid not in self.waiting:
                        self.waiting[sid] = threading.Condition(self.cfg.lock)
                    self.waiting[sid].wait(max(0, deadline - time.monotonic()))
                    self.authorize_agent(h)
                    if self.runs.get(sid) != run:
                        return dict(jobs=[])
                jobs = []
                while self.queue.get(sid) and len(jobs) < slots:
                    key = self.queue[sid].popleft()
                    job = self.jobs.get(key)
                    if job and not job.done.is_set() and self.valid_job(job):
                        job.sent = True
                        jobs.append(job.command)
                return dict(name=self.sites[sid]['name'], jobs=jobs)
            finally:
                self.polling[sid, run] -= 1
                if not self.polling[sid, run]:
                    del self.polling[sid, run]

    def result(self, h, key):
        with self.cfg.lock:
            sid = self.authorize_agent(h)
            job = self.jobs.get(key)
            require(job and job.site == sid and job.sent and not job.done.is_set() and self.valid_job(job),
                    'Запрос уже завершён.', 410)
            headers = h.headers.get_all('X-Viora-Result', [])
            msg = 'Некорректный блок данных.'
            require(len(headers) == 1 and len(headers[0]) <= 3072 and len(h.payload) <= PART, msg)
            try:
                spec = json.loads(base64.b64decode(headers[0], validate=True))
            except (ValueError, RecursionError):
                raise Rejection(400, msg) from None
            require(isinstance(spec, dict), msg)
            require(spec.get('run') == self.runs.get(sid), 'Сеанс уже завершён.', 410)
            total, offset = spec.get('total'), spec.get('offset')
            code, meta = spec.get('status'), spec.get('meta')
            require(type(total) is int and 0 <= total <= hub_media.MAX_BODY
                    and type(offset) is int and offset == len(job.body)
                    and offset + len(h.payload) <= total and (not total or h.payload)
                    and type(code) is int and code in (200, 206, 400, 403, 404, 409, 410, 413, 416, 429, 500, 502, 503, 504)
                    and isinstance(meta, dict), msg)
            if job.total is None:
                job.total, job.status, job.meta = total, code, meta
            require((job.total, job.status, job.meta) == (total, code, meta), msg)
            if self.buffered + len(h.payload) > MAX_BUFFER:
                job.cancel()
                raise Rejection(429, BUSY)
            job.body.extend(h.payload)
            self.buffered += len(h.payload)
            if len(job.body) == total:
                job.done.set()
