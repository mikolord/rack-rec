"""Viora sends a private H.264/H.265 stream, never camera credentials, to
an optional, networkless Frigate process. Control and video use separate local
Unix sockets. The sidecar expires its lease if Viora stops or is replaced.
"""
import base64
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import threading

from . import ff

MAX_CAMERAS = 16
ID = re.compile(r'[0-9a-f]{8}')


def folder(app):
    return Path(app.cfg.folder) / 'ai-frigate'


def installed(app):
    try:
        path = folder(app) / 'control.sock'
        return (hasattr(socket, 'AF_UNIX') and not path.parent.is_symlink() and
                not path.is_symlink() and path.is_socket() and not path.parent.stat().st_mode & 0o077)
    except (AttributeError, OSError):
        return False


def request(app, op, **args):
    if not installed(app):
        raise ValueError('Модуль Frigate не подключён к Viora на этом сервере')
    try:
        data = json.dumps(dict(op=op, **args), allow_nan=False, separators=(',', ':')).encode() + b'\n'
        if len(data) > 192 * 1024:
            raise ValueError()
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(6)
            sock.connect(str(folder(app) / 'control.sock'))
            sock.sendall(data)
            with sock.makefile('rb') as stream:
                raw = stream.readline(3_000_001)
            if not raw.endswith(b'\n') or len(raw) > 3_000_000:
                raise ValueError()
            value = json.loads(raw)['result']
            if op == 'snapshot':
                value = base64.b64decode(value, validate=True)
                if not value.startswith(b'\xff\xd8') or not value.endswith(b'\xff\xd9') or len(value) > 2_000_000:
                    raise ValueError()
            return value
    except (KeyError, TypeError, OSError, ValueError, RecursionError):
        raise ValueError('Модуль Frigate не ответил. Проверь его состояние и повтори попытку') from None


def ready(app):
    info = request(app, 'hello')
    if not isinstance(info, dict) or info.get('protocol') != 1 or info.get('maxCameras') != MAX_CAMERAS:
        raise ValueError('Требуется обновить модуль Frigate')


def zones(items):
    if not isinstance(items, list) or len(items) > 4:
        raise ValueError('Допустимо до четырёх зон для камеры')
    clean = []
    for z in items:
        if not isinstance(z, dict) or not isinstance(z.get('name', ''), str) or type(z.get('on', True)) is not bool:
            raise ValueError('Проверь название и состояние зоны')
        pts = z.get('pts')
        if not isinstance(pts, list) or not 3 <= len(pts) <= 16:
            raise ValueError('В каждой зоне должно быть от 3 до 16 точек')
        for p in pts:
            if not isinstance(p, list) or len(p) != 2 or not all(type(v) in (float, int) and 0 <= v <= 1 for v in p):
                raise ValueError('Точки зоны должны находиться внутри кадра')
        area = sum(p[0] * q[1] - p[1] * q[0] for p, q in zip(pts, pts[1:] + pts[:1]))
        if abs(area) < .0002 or len(set(map(tuple, pts))) != len(pts):
            raise ValueError('Зона слишком мала или в ней есть совпадающие точки')
        title = ' '.join(z.get('name', '').split())[:30] or 'Зона %d' % (len(clean) + 1)
        clean.append(dict(name=title, pts=pts, on=z.get('on', True)))
    return clean


def validate(c, cameras, labels):
    selected, rules = c['videoCameras'], c['rules']
    if not isinstance(selected, list) or not all(isinstance(k, str) and k in cameras and ID.fullmatch(k) for k in selected):
        raise ValueError('Проверь камеры для Frigate')
    if len(selected) > MAX_CAMERAS:
        raise ValueError('Для встроенного Frigate можно выбрать до 16 камер')
    if type(c['fps']) is not int or c['fps'] not in (2, 5, 8):
        raise ValueError('Выбери скорость анализа 2, 5 или 8 кадров в секунду')
    if not isinstance(rules, dict) or set(rules) - cameras:
        raise ValueError('Проверь правила для выбранных камер')
    c['videoCameras'] = list(dict.fromkeys(selected))
    clean = {}
    for cid, r in rules.items():
        if not isinstance(r, dict) or r.get('stream', 'sub') not in ('main', 'sub'):
            raise ValueError('Выбери основной или дополнительный поток')
        rule = dict(stream=r.get('stream', 'sub'), zones=zones(r.get('zones', [])))
        if 'labels' in r:
            items = r['labels']
            if not isinstance(items, list) or not items or not all(isinstance(k, str) and k in labels for k in items):
                raise ValueError('Выбери объекты для каждой камеры')
            rule['labels'] = list(dict.fromkeys(items))
        if 'minScore' in r:
            if type(r['minScore']) is not int or not 0 <= r['minScore'] <= 100:
                raise ValueError('Проверь порог уверенности для камеры')
            rule['minScore'] = r['minScore']
        clean[cid] = rule
    c['rules'] = clean
    if c['enabled'] and c['source'] == 'managed' and not (selected and c['labels']):
        raise ValueError('Выбери камеры и типы объектов для Frigate')


def rule(cfg, cid):
    custom = cfg['rules'].get(cid, {})
    return dict(id=cid, labels=custom.get('labels', cfg['labels']), minScore=custom.get('minScore', cfg['minScore']),
                fps=cfg['fps'], zones=[z['pts'] for z in custom.get('zones', []) if z.get('on', True)])


def stream_camera(cam, cfg):
    use_sub = cfg['rules'].get(cam['id'], {}).get('stream', 'sub') == 'sub' and cam.get('sub') and not ff.is_demo(cam)
    return dict(url=cam['sub'] if use_sub else cam['url'], user=cam.get('user', ''), password=cam.get('password', ''),
                transport=cam.get('transport', 'tcp'), codec=cam.get('sub_codec' if use_sub else 'codec'))


def command(cam):
    codec = ['-c:v', 'copy']
    if ff.is_demo(cam) or cam.get('codec') in ('mjpeg', 'jpeg', 'rawvideo', 'mpeg4'):
        codec = ['-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'zerolatency', '-threads', '1',
                 '-vf', 'scale=640:360,fps=8', '-g', '16', '-pix_fmt', 'yuv420p']
    return [ff.FFMPEG, '-v', 'error', '-nostdin'] + ff.input_args(cam) + ['-map', '0:v:0', '-an'] + codec + [
        '-f', 'mpegts', '-muxdelay', '0', '-flush_packets', '1', 'pipe:1']


class Video:
    """One pull-only relay per selected camera. No disk spool, audio or logs."""
    def __init__(self, path, camera):
        self.path, self.camera = path, camera
        self.stop = threading.Event()
        if path.is_socket() and not path.is_symlink():
            path.unlink()
        self.sock = socket.socket(socket.AF_UNIX)
        try:
            self.sock.bind(str(path))
            os.chmod(path, 0o600)
            if os.geteuid() == 0:
                info = path.parent.stat()
                os.chown(path, info.st_uid, info.st_gid)
            self.sock.settimeout(.5)
            self.sock.listen(1)
        except Exception:
            self.sock.close()
            raise
        self.thread = threading.Thread(target=self.run, name='ai-video', daemon=True)
        self.thread.start()

    def run(self):
        while not self.stop.is_set():
            try:
                client, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            with client:
                try:
                    client.setblocking(True)
                    proc = subprocess.Popen(command(self.camera), stdin=subprocess.DEVNULL,
                                            stdout=client, stderr=subprocess.DEVNULL, close_fds=True)
                    while proc.poll() is None and not self.stop.wait(.3):
                        pass
                    if proc.poll() is None:
                        proc.terminate()
                        try:
                            proc.wait(timeout=2)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            proc.wait(timeout=2)
                except (OSError, ValueError, subprocess.SubprocessError):
                    pass
            self.stop.wait(.5)

    def close(self):
        self.stop.set()
        self.sock.close()
        self.path.unlink(missing_ok=True)

    def join(self):
        self.thread.join(timeout=5)


class Managed:
    def __init__(self, app):
        self.app, self.video = app, {}
        self.lock = threading.RLock()
        self.generation = 0
        self.running = False

    def _relays(self, desired):
        old = [self.video.pop(cid) for cid in list(self.video) if desired.get(cid) != self.video[cid].camera]
        for relay in old:
            relay.close()
        for relay in old:
            relay.join()
        for cid, camera in desired.items():
            if cid not in self.video:
                if not ID.fullmatch(cid):
                    raise ValueError('Неверный идентификатор камеры')
                self.video[cid] = Video(folder(self.app) / ('video-' + cid + '.sock'), camera)

    def deactivate(self, force=False):
        with self.lock:
            self._relays({})
            if (self.running or force) and installed(self.app):
                try:
                    request(self.app, 'sync', cameras=[])
                except ValueError:
                    return  # Keep the flag for a retry. The other end has a lease.
            self.running = False

    def sync(self, cfg):
        with self.lock:
            try:
                ready(self.app)
                with self.app.cfg.lock:
                    cams = {c['id']: stream_camera(c, cfg) for c in self.app.cfg.cameras
                            if c.get('enabled', True) and c['id'] in cfg['videoCameras']}
                self._relays(cams)
                self.running = bool(cams)
                answer = request(self.app, 'sync', cameras=[rule(cfg, cid) for cid in sorted(cams)])
                self.generation = answer.get('generation', 0)
                return answer
            except Exception:
                self._relays({})
                raise

    def get(self, op, **args):
        return request(self.app, op, generation=self.generation, **args)
