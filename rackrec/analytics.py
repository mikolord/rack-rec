"""Viora analytics. Private Frigate, snapshot recognition or external read-only import."""
from collections import deque
from datetime import datetime
import copy
import http.client
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request

from . import ai_managed, ai_worker, ff, health, schedule

LABELS = {'person': 'human', 'car': 'vehicle', 'truck': 'vehicle', 'bus': 'vehicle',
          'motorcycle': 'vehicle', 'dog': 'animal', 'cat': 'animal'}
DEFAULT = dict(enabled=False, source='remote', videoCameras=[], rules={}, fps=5, localCameras=[], sensitivity=8, url='', mapping={}, labels=['person', 'car', 'dog', 'cat'],
               minScore=65, zones=[], token='')
CAM_NAME = re.compile(r'[a-zA-Z0-9_-]{1,80}')
EVENT_ID = re.compile(r'[a-zA-Z0-9_.-]{1,96}')


def endpoint(value):
    value = str(value).strip().rstrip('/')
    if not value:
        return ''
    try:
        p = urllib.parse.urlsplit(value)
        if p.scheme not in ('http', 'https') or not p.hostname or p.username is not None or p.password is not None:
            raise ValueError()
        if p.path or p.query or p.fragment or len(value) > 250 or '%' in value or any(ord(x) <= 32 for x in value):
            raise ValueError()
        host = p.hostname
        if p.port == 0:
            raise ValueError()
        if p.scheme == 'http':
            # Plain HTTP is for a trusted private network only. No DNS or redirects.
            addr = ipaddress.ip_address(host)
            if not (addr.is_loopback or any(addr in ipaddress.ip_network(n) for n in
                                           ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', 'fc00::/7'))):
                raise ValueError()
        elif not re.fullmatch(r'[A-Za-z0-9.:-]+', host):
            raise ValueError()
    except (ValueError, UnicodeError):
        raise ValueError('Укажите HTTPS-адрес Frigate или локальный HTTP-адрес по IP, без логина и пути') from None
    return value


def config(body, old, cameras):
    if not isinstance(body, dict):
        raise ValueError('Неверные настройки')
    c = {key: copy.deepcopy(body.get(key, old.get(key, default))) for key, default in DEFAULT.items()}
    c['url'] = endpoint(c['url'])
    if c['url'] != old.get('url') and 'token' not in body:
        c['token'] = ''
    token = c['token']
    if not isinstance(token, str) or (token and (not c['url'].startswith('https://') or
                                                not re.fullmatch('[!-~]{1,4096}', token))):
        raise ValueError('Для токена нужен защищённый адрес HTTPS')
    if type(c['enabled']) is not bool or type(c['minScore']) is not int or not 0 <= c['minScore'] <= 100:
        raise ValueError('Порог уверенности должен быть от 0 до 100%')
    for key in ('labels', 'zones'):
        values = c[key]
        if not isinstance(values, list) or len(values) > 50 or not all(isinstance(v, str) and CAM_NAME.fullmatch(v) for v in values):
            raise ValueError('Проверьте названия зон и объектов')
        c[key] = list(dict.fromkeys(values))
    if any(v not in LABELS for v in c['labels']):
        raise ValueError('Неизвестный тип объекта')
    if type(c['sensitivity']) is not int or not 1 <= c['sensitivity'] <= 10:
        raise ValueError('Чувствительность движения должна быть от 1 до 10')
    if c['source'] not in ('remote', 'local', 'managed'):
        raise ValueError('Неизвестный источник видеоаналитики')
    selected = c['localCameras']
    if (not isinstance(selected, list) or len(selected) > 64 or
            not all(isinstance(k, str) and k in cameras for k in selected)):
        raise ValueError('Проверьте выбранные камеры')
    c['localCameras'] = list(dict.fromkeys(selected))
    ai_managed.validate(c, set(cameras), LABELS)
    mapping = c['mapping']
    if not isinstance(mapping, dict) or any(k not in cameras or not isinstance(v, str) or not CAM_NAME.fullmatch(v)
                                            for k, v in mapping.items()):
        raise ValueError('Проверьте соответствие камер')
    if len(set(mapping.values())) != len(mapping):
        raise ValueError('Каждую камеру Frigate можно выбрать только один раз')
    if c['enabled'] and c['source'] == 'local' and not (selected and c['labels']):
        raise ValueError('Выберите камеры для анализа снимков и типы объектов')
    if c['enabled'] and c['source'] == 'remote' and not (c['url'] and mapping and c['labels']):
        raise ValueError('Укажите сервер, хотя бы одну камеру и тип объекта')
    return c


def without_camera(raw, cid):
    """Prune every mode, even one the user has not selected at the moment."""
    cfg = copy.deepcopy(raw)
    for field in ('localCameras', 'videoCameras'):
        if field in cfg:
            cfg[field] = [k for k in cfg[field] if k != cid]
    for field in ('mapping', 'rules'):
        if field in cfg:
            cfg[field].pop(cid, None)
    selected = {'remote': 'mapping', 'managed': 'videoCameras', 'local': 'localCameras'}.get(cfg.get('source', 'remote'))
    if not cfg.get(selected):
        cfg['enabled'] = False
    return cfg


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def get(c, path, jpeg=False):
    base = endpoint(c['url'])
    if not base:
        raise ValueError('Укажите адрес Frigate')
    headers = {'Accept': 'image/jpeg' if jpeg else 'application/json'}
    if c.get('token') and base.startswith('https://'):
        headers['Authorization'] = 'Bearer ' + c['token']
    client = urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({}))
    try:
        with client.open(urllib.request.Request(base + '/api/' + path, headers=headers), timeout=5) as res:
            data = res.read(2_000_001)
            if len(data) > 2_000_000:
                raise ValueError()
            if jpeg:
                return data if data.startswith(b'\xff\xd8') and data.endswith(b'\xff\xd9') else None
            return json.loads(data)
    except (OSError, ValueError, http.client.HTTPException, RecursionError) as e:
        if getattr(e, 'code', 0) in (401, 403):
            raise ValueError('Frigate отклонил доступ. Проверьте авторизацию') from None
        raise ValueError('Нет ответа API Frigate. Проверьте адрес, порт и доступ с сервера Viora') from None


def metric(v):
    return float(v) if type(v) in (int, float) and 0 <= v < 1e7 and math.isfinite(v) else 0.


def measure(stats, count, fps_target=5):
    if not isinstance(stats, dict) or not isinstance(stats.get('cameras'), dict) or not isinstance(stats.get('detectors'), dict):
        raise ValueError('Сервер не вернул статистику Frigate')
    names = [name for name in stats['cameras'] if CAM_NAME.fullmatch(name)]
    cams = [stats['cameras'][n] for n in names if isinstance(stats['cameras'][n], dict)]
    active = [cam for cam in cams if metric(cam.get('camera_fps')) > 0]
    speeds = [metric(x.get('inference_speed')) for x in stats['detectors'].values() if isinstance(x, dict)]
    capacity = sum(1000 / ms for ms in speeds if ms >= .01)
    fps = sum(metric(x.get('camera_fps')) for x in active)
    done = sum(metric(x.get('process_fps')) for x in active)
    lost = sum(metric(x.get('skipped_fps')) for x in active)
    # A comparative estimate for one region per frame. Actual motion can generate more.
    if not capacity or not active or not done:
        grade = 'Недостаточно данных. Запустите детектор и дождитесь видео'
    elif lost > fps * .05 or done < fps * .9:
        grade = 'Уже есть потери кадров. Снизьте нагрузку'
    elif count * fps_target > capacity * .8:
        grade = 'Малый запас детектора при активном движении'
    elif count > len(active):
        grade = 'Запас детектора есть. Дополнительные камеры требуют пробного запуска'
    else:
        grade = 'На текущей нагрузке справляется'
    return dict(names=names, active=len(active), inputFps=round(fps, 1), processedFps=round(done, 1),
                skippedFps=round(lost, 1), inferenceMs=[round(s, 2) for s in speeds if s],
                capacity=round(capacity, 1), grade=grade)


def local_check(count, fps_target=5):
    """Measure H.264 decoding separately. This does not claim to time a neural network."""
    mem = health.snapshot(sample_s=.35)
    cpus = len(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') else (os.cpu_count() or 1)
    available = mem['mem']['avail']
    try:
        limit = int(Path('/sys/fs/cgroup/memory.max').read_text())
        used = int(Path('/sys/fs/cgroup/memory.current').read_text())
        available = min(available or limit, max(0, limit-used))
    except (OSError, ValueError):
        pass
    try:
        limit, period = Path('/sys/fs/cgroup/cpu.max').read_text().split()
        cpus = min(cpus, max(.1, int(limit) / int(period)))
    except (OSError, ValueError, ZeroDivisionError):
        pass
    fps = None
    if ff.FFMPEG:
        try:
            cmd = [ff.FFMPEG, '-v', 'error', '-nostdin']
            clip = subprocess.run(cmd + ['-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=5', '-frames:v', '60',
                                  '-c:v', 'libx264', '-threads', '1', '-preset', 'ultrafast', '-f', 'h264', '-'],
                                  capture_output=True, check=True, timeout=6).stdout
            start = time.monotonic()
            subprocess.run(cmd + ['-threads', '1', '-f', 'h264', '-i', '-', '-vf', 'scale=320:320,format=rgb24',
                                   '-threads', '1', '-f', 'null', '-'], input=clip * 3, capture_output=True,
                           check=True, timeout=6)
            fps = round(180 / max(.001, time.monotonic() - start))
        except (OSError, subprocess.SubprocessError):
            pass
    cpu = mem['cpu']
    ram = round(available / 1048576) if available is not None else None
    grade_kind = 'ready'
    if fps is None or ram is None or cpu is None:
        grade_kind = 'unknown'
        grade = 'Неполный замер. Для оценки ИИ подключите Frigate'
    elif ram < 1024 + 128 * count or cpu > 80 or fps < count * fps_target * 1.25:
        grade_kind = 'limited'
        grade = 'Мало запаса для совместного запуска. Попробуйте меньше камер или отдельный сервер'
    else:
        grade = 'Для пробного запуска есть запас. Скорость ИИ проверяется отдельно на Frigate'
    return dict(cpus=cpus, cpu=round(cpu, 1) if cpu is not None else None, freeMb=ram,
                gpu=any(Path('/dev/dri').glob('renderD*')), decodeFps=fps, grade=grade, level=grade_kind, count=count)


def verdict(result, remote, fps_target=5):
    """Distinguish a running server from an isolated model benchmark."""
    local = result['local']
    if remote:
        r = result.get('remote')
        if not r or not r['active'] or not r['processedFps'] or not r['capacity']:
            return 'Недостаточно данных с сервера Frigate'
        if r['skippedFps'] > r['inputFps']*.05 or r['processedFps'] < r['inputFps']*.9:
            return 'Frigate теряет кадры при текущей нагрузке'
        if local['count'] * fps_target > r['capacity'] * .8:
            return 'При активном движении запаса детектора может не хватить'
        if local['count'] > r['active']:
            return 'У детектора есть запас. Проверьте остальные каналы на реальном видео'
        return 'Frigate справляется с текущим потоком'
    detector = result.get('detector')
    if local['level'] == 'limited' or (detector and detector['estimated'] < local['count']):
        return 'Для непрерывной аналитики мало запаса. Попробуйте снимки движения или меньше камер'
    if not detector or local['level'] != 'ready':
        return 'Для оценки непрерывной аналитики не хватает замеров'
    return 'Есть запас для пробного запуска. Проверьте нагрузку на реальных камерах'


class Bridge:
    def __init__(self, app):
        self.app = app
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.changed = threading.Event()
        self.status = {}
        self.since = time.time()
        self.testing = threading.Lock()
        self.revision = 0
        self.pending = deque(maxlen=8)
        self.active = {}
        self.managed = ai_managed.Managed(app)

    def active_event_ids(self):
        with self.lock:
            return {item[0] for item in self.active.values()}

    def forget(self, cid):
        """Called under both locks immediately after a camera was removed."""
        self.pending = deque((item for item in self.pending if item[0] != cid), maxlen=8)
        self.revision += 1
        self.status = {}
        self.changed.set()
        for key, (eid, _, _) in list(self.active.items()):
            ev = self.app.alarms.events.get(eid)
            if not ev or ev.get('cam') == cid:
                self.active.pop(key, None)

    def read(self):
        with self.app.cfg.lock:
            cfg = copy.deepcopy(self.app.cfg.data.get('frigate', {}))
            return {**copy.deepcopy(DEFAULT), **cfg}

    def public(self):
        with self.lock:
            cfg = self.read()
            installed = ai_worker.installed(self.app)
            managed = ai_managed.installed(self.app)
            if not self.app.cfg.data.get('frigate'):
                cfg['source'] = 'managed' if managed else 'local' if installed else 'remote'
            cfg['hasToken'] = bool(cfg.pop('token'))
            return dict(settings=cfg, status=copy.deepcopy(self.status), localAvailable=installed, managedAvailable=managed)

    def store(self, cfg):
        with self.lock, self.app.cfg.lock:
            old = self.app.cfg.data.get('frigate')
            ids = {c['id'] for c in self.app.cfg.cameras}
            if any(set(cfg.get(k, [])) - ids for k in ('videoCameras', 'localCameras', 'rules', 'mapping')):
                raise ValueError('Камеры изменились. Обнови настройки аналитики')
            self.app.cfg.data['frigate'] = cfg
            try:
                self.app.cfg.save()
            except Exception:
                if old is None:
                    self.app.cfg.data.pop('frigate', None)
                else:
                    self.app.cfg.data['frigate'] = old
                raise
            self.pending.clear()
            self.active.clear()
            self.revision += 1
            self.since = time.time()
            self.status = {'phase': 'starting'} if cfg['enabled'] and cfg['source'] == 'managed' else {}
            self.changed.set()

    def submit(self, cid, eid, jpeg):
        """Only queue an existing event snapshot. Never block a detector on inference."""
        with self.lock:
            c = self.app.cfg.data.get('frigate') or {}
            if not (c.get('enabled') and c.get('source') == 'local' and cid in c.get('localCameras', ())):
                return
            if not jpeg or len(jpeg) > 5_000_000:
                self.status['noImage'] = self.status.get('noImage', 0) + 1
                return
            if len(self.pending) == self.pending.maxlen:
                self.status['dropped'] = self.status.get('dropped', 0) + 1
            self.pending.append((cid, eid, jpeg))
            self.changed.set()

    def local(self, c, rev):
        with self.lock:
            if rev != self.revision:
                return
            item = self.pending.popleft() if self.pending else None
            if self.pending:
                self.changed.set()
        if item is None:
            ai_worker.ready(self.app)
        else:
            cid, eid, jpeg = item
            scores = ai_worker.detect(self.app, jpeg)
            alarms = self.app.alarms
            with self.lock:
                if rev != self.revision or self.stop.is_set():
                    return
                camera = self.app.cfg.camera(cid)
                if not camera or not camera.get('enabled', True):
                    return
                self.status['processed'] = self.status.get('processed', 0) + 1
                for label, score in sorted(scores.items(), key=lambda item: -item[1]):
                    if label not in c['labels'] or score * 100 < c['minScore']:
                        continue
                    kind = LABELS[label]
                    if not alarms.events.tag(eid, kind, confidence=score):
                        continue
                    text = alarms.OBJECT_TEXT[kind] + ' · OpenVINO'
                    alarms.hook('object', cid, text, dict(kind=kind, source='openvino', score=score))
                    alarms.notifier.event(dict(kind='object', cam=cid, text=text), camera.get('name', ''), jpeg)
                    self.status['lastEvent'] = int(time.time())
        with self.lock:
            if rev == self.revision:
                self.status.update(online=True, checked=int(time.time()), error='')

    def _streams(self, c, rev):
        state = self.managed.sync(c)
        phase = state.get('phase')
        report = dict(phase=phase, online=False, checked=int(time.time()), error='')
        mapping = {'cam_' + k: k for k in c['videoCameras']}
        if phase == 'running':
            probe = measure(state['stats'], len(mapping), c['fps'])
            streams = {}
            for key, cid in mapping.items():
                info = state['stats']['cameras'].get(key, {})
                streams[cid] = {'fps': round(metric(info.get('process_fps')), 1),
                                'skipped': round(metric(info.get('skipped_fps')), 1)}
            report.update(streams=streams, active=sum(bool(v['fps']) for v in streams.values()),
                          inferenceMs=probe['inferenceMs'], grade=probe['grade'])
            report['online'] = report['active'] == len(mapping) and bool(mapping)
            if not report['online']:
                report['phase'] = 'partial' if report['active'] else 'waiting'
        elif phase == 'off':
            report['error'] = 'Все выбранные камеры выключены'
        elif phase == 'invalid':
            report['error'] = 'Frigate не принял настройки камер. Проверь конфигурацию'
        elif phase == 'retry':
            report['error'] = 'Модуль перезапускается. Проверь доступную память и число камер'
        with self.lock:
            if rev != self.revision:
                return None
            self.status.update(report)
        return mapping if phase == 'running' else None

    def poll(self):
        with self.lock:
            c, rev, since = self.read(), self.revision, self.since
            active = dict(self.active)
        managed = c['source'] == 'managed'
        if not (c['enabled'] and managed):
            self.managed.deactivate()
        if not c['enabled']:
            return
        if c['source'] == 'local':
            return self.local(c, rev)
        now = time.time()
        cutoff = max(since, now - 300)
        if managed:
            mapping = self._streams(c, rev)
            if not mapping:
                return
            events = self.managed.get('events')
        else:
            mapping = {v: k for k, v in c['mapping'].items()}
            events = get(c, 'events?limit=100&include_thumbnails=0&after=%.3f' % cutoff)
        if not isinstance(events, list):
            raise ValueError('Frigate не вернул список событий')
        events = events[:100]
        listed = {e['id'] for e in events if isinstance(e, dict) and isinstance(e.get('id'), str)}
        missing = [k for k, item in active.items() if k not in listed and now - item[1] > 30]
        for key in sorted(missing, key=lambda k: active[k][1])[:3]:
            if self.stop.is_set() or rev != self.revision:
                return
            try:
                item = self.managed.get('event', id=key) if managed else get(c, 'events/' + key)
                if isinstance(item, dict) and item.get('id') == key:
                    events.append(item)
            except ValueError:
                pass
            with self.lock:
                if rev == self.revision and key in self.active:
                    identity, _, last = self.active[key]
                    if now - last > 600:
                        self.active.pop(key)
                    else:
                        self.active[key] = (identity, now, last)
        log = self.app.alarms.events
        completed = []
        for e in reversed(events):
            if self.stop.is_set() or rev != self.revision:
                return
            if not isinstance(e, dict) or not isinstance(e.get('id'), str) or not EVENT_ID.fullmatch(e['id']):
                continue
            key = e['id']
            if key in ('.', '..') or not isinstance(e.get('camera'), str) or not isinstance(e.get('label'), str):
                continue
            cid, label = mapping.get(e.get('camera')), e.get('label')
            start, end = e.get('start_time'), e.get('end_time')
            if type(start) not in (int, float) or not 0 < start <= now+10:
                continue
            if end is not None and (type(end) not in (int, float) or not start <= end <= now+10):
                continue
            # This queue is acknowledged only after the whole import committed.
            # Ignored private detections expire too. External Frigate is read-only.
            if managed and end is not None and len(completed) < 100:
                completed.append(key)
            cam = self.app.cfg.camera(cid) if cid else None
            if not cam or not cam.get('enabled', True) or e.get('false_positive'):
                continue
            rule = c['rules'].get(cid, {}) if managed else {}
            if label not in rule.get('labels', c['labels']):
                continue
            if start < (since if managed or key in active else cutoff):
                continue
            previous = log.external(cid, key)
            if previous and previous.get('t') != start:
                continue
            zones = e.get('zones') or []
            if not isinstance(zones, list) or not all(isinstance(z, str) for z in zones):
                continue
            if managed:
                names = [z['name'] for z in rule.get('zones', []) if z.get('on', True)]
                zones = [name for n, name in enumerate(names) if 'area_' + str(n) in zones]
                if names and not zones and not previous:
                    continue
            elif c['zones'] and not set(c['zones']).intersection(zones) and not previous:
                continue
            details = e.get('data') if isinstance(e.get('data'), dict) else {}
            score = metric(details.get('top_score') or e.get('top_score') or details.get('score'))
            if not previous and (score > 1 or score*100 < rule.get('minScore', c['minScore'])):
                continue
            jpeg = None
            if e.get('has_snapshot') and not (previous and previous.get('snap')):
                try:
                    jpeg = (self.managed.get('snapshot', id=key) if managed else
                            get(c, 'events/' + key + '/snapshot.jpg', jpeg=True))
                except ValueError:
                    # Keep the borrowed frame for another poll, within a short bound.
                    if managed and end is not None and end > now - 60 and key in completed:
                        completed.remove(key)
            with self.lock:
                if self.stop.is_set() or rev != self.revision:
                    return
                cam = self.app.cfg.camera(cid)
                if not cam or not cam.get('enabled', True):
                    continue
                if previous:
                    if jpeg:
                        log.attach(previous['id'], jpeg)
                    if end is not None and previous.get('end') != end or end is None and now - previous.get('end', 0) >= 30:
                        log.end(previous['id'], end if end is not None else max(start, now))
                    if end is None and (key in self.active or len(self.active) < 256):
                        self.active[key] = (previous['id'], now, now)
                    else:
                        self.active.pop(key, None)
                    continue
                kind = LABELS[label]
                text = self.app.alarms.OBJECT_TEXT[kind] + ' · Frigate'
                data = dict(source='frigate', objects=[kind], label=label, score=round(score, 3),
                            zones=[z[:80] for z in zones[:10]], frigateId=key)
                mode = 'archive' if schedule.needs_recording(cam, datetime.fromtimestamp(start)) else 'independent'
                ev = log.add('motion', cid, text, data, jpeg, started=start, retention=mode)
                log.end(ev['id'], end if end is not None else max(start, now))
                if end is None and len(self.active) < 256:
                    self.active[key] = (ev['id'], now, now)
                self.app.alarms.hook('object', cid, text, dict(data, kind=kind))
                self.app.alarms.notifier.event(dict(ev, kind='object'), cam.get('name', ''), jpeg)
                self.status['lastEvent'] = int(time.time())
        if completed and not self.stop.is_set() and rev == self.revision:
            self.managed.get('ack', ids=completed)
        with self.lock:
            if rev == self.revision and not managed:
                self.status.update(online=True, checked=int(time.time()), error='')

    def run(self):
        try:
            if not self.read()['enabled'] and ai_managed.installed(self.app):
                self.managed.deactivate(force=True)
            while not self.stop.is_set():
                self.changed.clear()
                rev = self.revision
                try:
                    self.poll()
                except Exception:
                    with self.lock:
                        if rev == self.revision:
                            error = 'Не удалось обработать события. Проверь подключение и настройки аналитики'
                            self.status.update(online=False, phase='error', error=error, checked=int(time.time()))
                state = self.read()
                wait = 4 if state['enabled'] and state['source'] == 'managed' else 6 if self.status.get('online') else 20
                self.changed.wait(wait)
        finally:
            self.managed.deactivate()
