"""Outbound-only connector for a Viora recorder. No generic proxy or URL dispatch."""
import base64
import http.client
import json
import queue
import random
import re
import secrets
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit

from . import hub_admin, hub_media, identity
from .hub import ADMIN, ARCHIVE, CAM, JOB, OPERATIONS, PART, POLL_TIME, SITE, digest, label, pair_key, selection
from .identity import Rejection, require

WORKERS = 4
FAILURE = 'Hub не ответил. Проверь адрес, сертификат и соединение.'
NET_ERRORS = (OSError, http.client.HTTPException, ValueError, RecursionError, UnicodeError)


def packet(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')


class Revoked(Rejection):
    """Only our own authenticated endpoint can explicitly revoke a connection."""


class Client:
    """One origin and one owner thread per HTTP connection. Never follow redirects."""
    def __init__(self, origin, authorization='', timeout=12, context=None):
        target = urlsplit(identity.origin_of(origin))
        self.conn = http.client.HTTPSConnection(target.hostname, target.port or 443, timeout=timeout,
                                                context=context or ssl.create_default_context())
        self.authorization = authorization
        self.timeout, self.deadline, self.last_used = timeout, 0, 0

    def interrupt(self):
        # The owner thread cleans up the connection in its own finally block.
        active = self.conn.sock
        if active:
            try:
                active.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def close(self):
        self.conn.close()

    def post(self, endpoint, payload, result=None):
        headers = {'Content-Type': 'application/json', 'Accept-Encoding': 'identity'}
        if self.authorization:
            headers['Authorization'] = 'Bearer ' + self.authorization
        if result is not None:
            headers['X-Viora-Result'] = base64.b64encode(packet(result)).decode('ascii')
            headers['Content-Type'] = 'application/octet-stream'
        if time.monotonic() - self.last_used > 20:
            self.close()
        self.deadline = time.monotonic() + self.timeout + 1
        watchdog = None
        if endpoint in ('enroll', 'leave'):
            watchdog = threading.Timer(self.timeout + 1, self.interrupt)
            watchdog.daemon = True
            watchdog.start()
        try:
            self.conn.request('POST', '/api/hub/agent/' + endpoint, payload, headers)
            reply = self.conn.getresponse()
            raw = reply.read(65537)
            if reply.status == 401 and len(raw) <= 1024 and reply.headers.get_content_type() == 'application/json':
                value = json.loads(raw)
                if isinstance(value, dict) and value.get('agent') == 'revoked':
                    raise Revoked(401, 'Подключение отозвано.')
            if reply.status != 200 or len(raw) > 65536:
                raise Rejection(reply.status if reply.status in (401, 403, 410, 429, 503) else 502, FAILURE)
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError
            return data
        except Exception:
            self.close()
            raise
        finally:
            self.deadline = 0
            self.last_used = time.monotonic()
            if watchdog:
                watchdog.cancel()


def enroll(origin, pair_code):
    token = secrets.token_urlsafe(32)
    client = Client(origin)
    try:
        try:
            data = client.post('enroll', packet(dict(pairCode=pair_code, digest=digest(token))))
        except Rejection as e:
            if e.status in (401, 403):
                raise Rejection(400, 'Код не подходит. Проверь адрес и создай новый код на Hub.') from None
            if e.status == 429:
                raise Rejection(429, 'Слишком много попыток. Попробуй позже.') from None
            raise Rejection(502, FAILURE) from None
        require(data.get('ok') is True and isinstance(data.get('id'), str) and re.fullmatch(SITE, data['id']),
                FAILURE, 502)
        return dict(id=data['id'], name=label(data.get('name')), token=token, origin=origin)
    except NET_ERRORS:
        raise Rejection(502, FAILURE) from None
    finally:
        client.close()


def leave(connection):
    client = Client(connection['origin'], connection['id'] + '.' + connection['token'], timeout=5)
    try:
        client.post('leave', b'{}')
    except (Rejection, *NET_ERRORS):
        # Local revocation is immediate even if the Hub is unreachable.
        pass
    finally:
        client.close()


def start(hub):
    """Call under cfg.lock, after the new connection has been saved."""
    if hub.connector:
        hub.connector.stop()
    hub.connector = None
    hub.status = None
    saved = hub.data.get('connection')
    if saved and not hub.stopped:
        connector = Connector(hub, saved)
        hub.connector = connector
        connector.start()


def connect(hub, h, body, actor):
    """Never hold authentication or configuration locks over an outbound request."""
    with hub.cfg.lock:
        require(not hub.joining and not hub.data.get('connection'), 'Объект уже подключён или подключается.', 409)
        origin = identity.origin_of(body.get('origin'))
        code = body.get('pairCode')
        key = pair_key(code)
        require(origin and origin != hub.origin and not any(inv.get('digest') == key for inv in hub.pending.values()),
                'Нужен адрес другого сервера Viora Hub.')
        cameras = selection(body.get('cameras', []), {c['id'] for c in hub.cfg.cameras})
        archive = body.get('archive')
        require(isinstance(archive, bool), 'Выбери доступ к архиву.')
        require(body.get('revision', '') == hub.revision, 'Настройки изменились. Обнови раздел.', 409)
        hub.joining = True
    new = None
    committed = False
    try:
        new = enroll(origin, code)
        with hub.cfg.lock:
            current = identity.current(h, hub.app)
            require(current['role'] == 'admin' and current['name'] == actor and not hub.stopped
                    and not hub.data.get('connection') and hub.revision == body.get('revision', ''),
                    'Настройки изменились во время подключения. Создай новый код.', 409)
            with hub.edit() as data:
                data['connection'] = dict(new, cameras=cameras, archive=archive)
            committed = True
            start(hub)
    finally:
        with hub.cfg.lock:
            hub.joining = False
        if new and not committed:
            leave(new)


def scope(hub, body):
    """Apply a new local ceiling without issuing a new Hub credential."""
    saved = hub.data.get('connection')
    require(saved, 'Сначала подключи объект.', 409)
    cameras = selection(body.get('cameras', []), {c['id'] for c in hub.cfg.cameras})
    archive = body.get('archive')
    require(isinstance(archive, bool), 'Выбери доступ к архиву.')
    manage = body.get('manage', False)
    require(type(manage) is bool and (not manage or cameras is None),
            'Управление доступно только при доступе ко всем камерам.')
    with hub.edit() as data:
        data['connection'].update(cameras=cameras, archive=archive, manage=manage)
    start(hub)


def disconnect(hub):
    connection = hub.data.get('connection')
    require(connection, 'Объект уже отключён.', 409)
    with hub.edit() as data:
        data.pop('connection')
    start(hub)
    threading.Thread(target=leave, args=(connection,), daemon=True, name='hub-leave').start()


class Connector:
    def __init__(self, hub, connection):
        self.hub = hub
        self.config = connection
        self.auth = connection['id'] + '.' + connection['token']
        self.run_id = secrets.token_hex(8)
        self.context = ssl.create_default_context()
        self.stopping = threading.Event()
        self.clients = []
        self.client_lock = threading.Lock()
        self.work = queue.Queue(maxsize=WORKERS)
        self.slots = threading.BoundedSemaphore(WORKERS)

    def start(self):
        threading.Thread(target=self.guard, name='hub-deadlines', daemon=True).start()
        for i in range(WORKERS):
            threading.Thread(target=self.worker, name='hub-media-' + str(i), daemon=True).start()
        threading.Thread(target=self.run, name='hub-connector', daemon=True).start()

    def stop(self):
        self.stopping.set()
        with self.client_lock:
            for client in self.clients:
                client.interrupt()

    def guard(self):
        while not self.stopping.wait(1):
            now = time.monotonic()
            with self.client_lock:
                for client in self.clients:
                    if client.deadline and now > client.deadline:
                        client.interrupt()

    def client(self, timeout=12):
        client = Client(self.config['origin'], self.auth, timeout, self.context)
        with self.client_lock:
            self.clients.append(client)
        return client

    def active(self):
        return not self.stopping.is_set() and self.hub.connector is self

    def state(self, status, name=None):
        with self.hub.cfg.lock:
            if self.stopping.is_set() or self.hub.connector is not self:
                return
            last = int(time.time()) if status == 'online' else (self.hub.status or {}).get('lastSeen', 0)
            self.hub.status = dict(status=status, lastSeen=last, online=status == 'online')
            if name:
                self.hub.status['name'] = label(name)

    def permitted(self, cid, op):
        allowed = self.config['cameras']
        if isinstance(op, str) and op in ADMIN:
            return cid is None and allowed is None and self.config.get('manage') is True
        return (isinstance(cid, str) and re.fullmatch(CAM, cid) and (allowed is None or cid in allowed)
                and isinstance(op, str) and op in OPERATIONS and (op not in ARCHIVE or self.config['archive']))

    def worker(self):
        client = self.client()
        try:
            while not self.stopping.is_set():
                try:
                    job = self.work.get(timeout=1)
                except queue.Empty:
                    continue
                try:
                    if not self.active():
                        return
                    key = job['id']
                    if not self.permitted(job.get('cid'), job.get('op')):
                        status, meta, body = 403, {}, b''
                    elif job['op'] in ADMIN:
                        try:
                            result = hub_admin.execute(self, job['op'], job.get('args'))
                            status, meta, body = 200, {}, packet(result)
                        except Rejection as exc:
                            status, meta, body = exc.status, {}, b''
                        except Exception:
                            status, meta, body = 502, {}, b''
                    else:
                        try:
                            status, meta, body = hub_media.execute(self.hub.app, job['op'], job['cid'], job.get('args'))
                        except Exception:
                            # Never forward an exception (upstream URLs can include credentials).
                            status, meta, body = 502, {}, b''
                    for pos in range(0, max(1, len(body)), PART):
                        if not self.active():
                            break
                        client.post('result/' + key, body[pos:pos + PART],
                                    dict(status=status, meta=meta, total=len(body), offset=pos, run=self.run_id))
                except Revoked:
                    self.state('revoked')
                    self.stop()
                except (Rejection, *NET_ERRORS):
                    client.close()
                finally:
                    self.slots.release()
                    self.work.task_done()
        finally:
            client.close()

    def run(self):
        client = self.client(POLL_TIME + 12)
        retry, refresh, hello = 1, 0, True
        try:
            while not self.stopping.is_set():
                if not self.slots.acquire(timeout=1):
                    continue
                available = 1
                while available < WORKERS and self.slots.acquire(blocking=False):
                    available += 1
                try:
                    body = dict(slots=available, hello=hello, run=self.run_id)
                    if time.monotonic() >= refresh:
                        body.update(cameras=[c for c in hub_media.catalog(self.hub.app)
                                             if self.permitted(c['id'], 'snapshot')], archive=self.config['archive'],
                                    manage=self.permitted(None, 'admin_read'))
                        refresh = time.monotonic() + 15
                    reply = client.post('poll', packet(body))
                    if self.stopping.is_set():
                        return
                    if reply.get('refresh'):
                        refresh, hello = 0, True
                        self.stopping.wait(.12)
                        continue
                    jobs = reply.get('jobs')
                    if (not isinstance(jobs, list) or len(jobs) > available
                            or any(not isinstance(j, dict) or not isinstance(j.get('id'), str)
                                   or not re.fullmatch(JOB, j['id']) for j in jobs)):
                        raise ValueError
                    self.state('online', reply.get('name'))
                    hello, retry = False, 1
                    for job in jobs:
                        self.work.put_nowait(job)
                        available -= 1
                    if not jobs:
                        self.stopping.wait(.12)
                    continue
                except (Rejection, *NET_ERRORS) as exc:
                    if isinstance(exc, Revoked):
                        self.state('revoked')
                        self.stop()
                        break
                    self.state('offline')
                    refresh, hello = 0, True
                    client.close()
                finally:
                    for _ in range(available):
                        self.slots.release()
                self.stopping.wait(retry + random.uniform(0, retry / 3))
                retry = min(45, retry * 2)
        finally:
            client.close()
