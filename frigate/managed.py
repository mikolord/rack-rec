"""Viora's private Frigate controller. Run only inside the isolated, tmpfs-only
Frigate service (see compose). No Docker API, network, user endpoints or RTSP
credentials. The only persisted objects in the exchange directory are sockets.
"""
import base64
import http.client
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import time

EXCHANGE = Path('/exchange')
CONTROL = EXCHANGE / 'control.sock'
ROOTS = ('/config', '/media/frigate', '/tmp', '/dev/shm')
LABELS = {'person', 'cat', 'dog', 'car', 'motorcycle', 'bus', 'truck'}
ID = re.compile(r'[0-9a-f]{8}')
EID = re.compile(r'[0-9]{6,14}\.[0-9]{1,9}-[a-zA-Z0-9_-]{1,64}')
LIMIT = 192 * 1024
LEASE = 75
MAX_CAMERAS = 16


def require(condition):
    if not condition:
        raise ValueError('invalid private request')


def configuration(items):
    """Build the whole detector config here, never accept paths or commands."""
    require(isinstance(items, list) and 1 <= len(items) <= MAX_CAMERAS)
    cams = {}
    for item in items:
        cid = item['id']
        labels = item['labels']
        score = item['minScore']
        fps = item['fps']
        require(ID.fullmatch(cid) and 'cam_' + cid not in cams)
        require(type(score) is int and 0 <= score <= 100 and type(fps) is int and fps in (2, 5, 8))
        require(isinstance(labels, list) and 1 <= len(labels) <= len(LABELS) and set(labels) <= LABELS)
        require(isinstance(item['zones'], list) and len(item['zones']) <= 4)
        zones = {}
        for i, points in enumerate(item['zones']):
            require(isinstance(points, list) and 3 <= len(points) <= 16)
            for point in points:
                require(isinstance(point, list) and len(point) == 2 and
                        all(type(k) in (float, int) and math.isfinite(k) and 0 <= k <= 1 for k in point))
            zones['area_' + str(i)] = dict(coordinates=','.join('%.5f' % k for pair in points for k in pair),
                                           inertia=2)
        filters = {k: dict(min_score=round(min(.5, score / 140), 4), threshold=score / 100) for k in labels}
        source = dict(path='unix:/exchange/video-' + cid + '.sock',
                      input_args='-hide_banner -loglevel warning -fflags +genpts+discardcorrupt -analyzeduration 1500000 -probesize 2000000 -f mpegts',
                      roles=['detect'])
        cams['cam_' + cid] = dict(enabled=True, ffmpeg={'inputs': [source]},
                                  detect=dict(enabled=True, width=640, height=360, fps=fps),
                                  objects=dict(track=labels, filters=filters), zones=zones,
                                  snapshots=dict(enabled=True, required_zones=list(zones),
                                                 retain={'default': 1}),
                                  review=dict(alerts=dict(labels=labels, required_zones=list(zones))))
    return dict(version='0.18-0', mqtt={'enabled': False}, auth={'enabled': False}, tls={'enabled': False},
                telemetry={'version_check': False}, detectors={'ov': dict(type='openvino', device='CPU')},
                model=dict(width=300, height=300, input_tensor='nhwc', input_pixel_format='bgr',
                           path='/openvino-model/ssdlite_mobilenet_v2.xml',
                           labelmap_path='/openvino-model/coco_91cl_bkgr.txt', labelmap={8: 'truck'}),
                record={'enabled': False}, cameras=cams)


def api(path, body=None, jpeg=False):
    # This process is the only proxy, inside the same networkless namespace.
    connection = http.client.HTTPConnection('127.0.0.1', 5001, timeout=3)
    try:
        headers = {'Remote-User': 'viora', 'Remote-Role': 'admin', 'Content-Type': 'application/json'}
        connection.request('GET' if body is None else 'DELETE', '/' + path,
                           None if body is None else json.dumps(body).encode(), headers=headers)
        r = connection.getresponse()
        data = r.read(2_000_001)
        require(r.status == 200 and len(data) <= 2_000_000)
        if jpeg:
            require(data.startswith(b'\xff\xd8'))
            return base64.b64encode(data).decode('ascii')
        return json.loads(data)
    finally:
        connection.close()


def check_sandbox():
    """Never start Frigate or perform a cleanup on persistent storage."""
    mounts = {p[1]: p[2] for p in (line.split() for line in Path('/proc/mounts').read_text().splitlines())}
    require(os.geteuid() != 0 and all(mounts.get(p) == 'tmpfs' for p in ROOTS))
    # Synology exposes a disabled kernel sit0 tunnel even in a 'none' namespace.
    require({name for _, name in socket.if_nameindex()} <= {'lo', 'sit0'})
    require(not Path('/proc/net/route').read_text().splitlines()[1:])
    require(EXCHANGE.is_dir() and not EXCHANGE.is_symlink() and (EXCHANGE.stat().st_mode & 0o077) == 0)


def discard():
    check_sandbox()
    for folder in ROOTS:
        for p in Path(folder).iterdir():
            if p.is_symlink() or not p.is_dir():
                p.unlink(missing_ok=True)
            else:
                shutil.rmtree(p)


def pressure():
    return any(shutil.disk_usage(path).free < shutil.disk_usage(path).total / 8
               for path in ('/config', '/media/frigate', '/tmp'))


class Controller:
    def __init__(self):
        self.target = None
        self.current = None
        self.child = None
        self.lease = 0
        self.started = self.stopping = self.retry = 0
        self.finished = False
        self.ready = False
        self.generation = 0

    def stop(self, *_):
        self.finished = True
        self.target = None

    def tick(self):
        now = time.monotonic()
        if now >= self.lease or self.finished:
            self.target = None
        if self.child is not None:
            ended = self.child.poll() is not None
            if ended or self.stopping and now - self.stopping > 12:
                # Any helpers left over from an abnormal exit are our own group.
                try:
                    os.killpg(self.child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                self.child.wait(timeout=5)
                if not self.stopping:
                    self.retry = now + 30
                self.child = self.current = None
                self.stopping = 0
                self.ready = False
                discard()
            elif not self.stopping and (self.target != self.current or pressure() or
                                        not self.ready and now - self.started > 200):
                self.stopping = now
                if self.target == self.current:
                    self.retry = now + 20
                self.child.terminate()
        if not self.child:
            try:
                while os.waitpid(-1, os.WNOHANG)[0]:
                    pass
            except ChildProcessError:
                pass
            if self.target and now >= self.retry:
                discard()
                Path('/config/config.yml').write_text(self.target, encoding='utf-8')
                self.child = subprocess.Popen([sys.executable, '-B', '-u', '-m', 'frigate'], cwd='/opt/frigate',
                                              start_new_session=True, stdin=subprocess.DEVNULL)
                self.started, self.current = now, self.target
                self.generation += 1

    def command(self, data):
        op = data['op']
        if op == 'hello':
            return dict(protocol=1, maxCameras=MAX_CAMERAS)
        if op == 'sync':
            cfg = configuration(data['cameras']) if data['cameras'] else None
            target = json.dumps(cfg, sort_keys=True, indent=2) if cfg else None
            if self.target != target:
                self.retry = 0
            self.target, self.lease = target, time.monotonic() + LEASE
            self.tick()
            if not self.target:
                return dict(phase='off')
            if not self.child or self.stopping or self.current != self.target:
                return dict(phase='retry' if self.retry > time.monotonic() else 'starting')
            try:
                stats = api('stats')
                if set(stats.get('cameras', {})) != {'cam_' + c['id'] for c in data['cameras']}:
                    self.ready = False
                    return dict(phase='invalid')
                self.ready = True
            except (OSError, ValueError, http.client.HTTPException):
                self.ready = False
                return dict(phase='starting')
            cameras = {k: {n: v.get(n, 0) for n in ('camera_fps', 'process_fps', 'skipped_fps', 'detection_fps')}
                       for k, v in stats.get('cameras', {}).items()}
            detectors = {k: {'inference_speed': v.get('inference_speed', 0)}
                         for k, v in stats.get('detectors', {}).items()}
            return dict(phase='running', generation=self.generation, stats=dict(cameras=cameras, detectors=detectors))
        require(self.ready and self.child and not self.stopping and self.target == self.current and
                self.generation == data['generation'])
        if op == 'events':
            return api('events?limit=100&include_thumbnails=0')
        if op in ('event', 'snapshot'):
            require(EID.fullmatch(data['id']))
            path = 'events/' + data['id']
            return api(path + '/snapshot.jpg', jpeg=True) if op == 'snapshot' else api(path)
        if op == 'ack':
            ids = data['ids']
            require(isinstance(ids, list) and 1 <= len(ids) <= 100 and all(EID.fullmatch(i) for i in ids))
            api('events/', {'event_ids': ids})
            return True
        raise ValueError('unknown request')


def main():
    check_sandbox()
    os.umask(0o077)
    os.nice(7)
    controller = Controller()
    signal.signal(signal.SIGTERM, controller.stop)
    signal.signal(signal.SIGINT, controller.stop)
    if CONTROL.is_socket() and not CONTROL.is_symlink():
        CONTROL.unlink()
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(str(CONTROL))
        server.listen(4)
        server.settimeout(.75)
        try:
            while not controller.finished or controller.child:
                controller.tick()
                try:
                    client, _ = server.accept()
                except socket.timeout:
                    continue
                with client:
                    client.settimeout(4)
                    try:
                        with client.makefile('rb') as stream:
                            raw = stream.readline(LIMIT + 1)
                        require(raw.endswith(b'\n') and len(raw) <= LIMIT)
                        result = controller.command(json.loads(raw))
                        response = json.dumps({'result': result}, allow_nan=False, separators=(',', ':')).encode()
                    except Exception:
                        response = b'{"error":true}'
                    try:
                        client.sendall(response + b'\n')
                    except OSError:
                        pass
        finally:
            CONTROL.unlink(missing_ok=True)


if __name__ == '__main__':
    if sys.argv[1:] == ['--health']:
        with socket.socket(socket.AF_UNIX) as probe:
            probe.settimeout(4)
            probe.connect(str(CONTROL))
            probe.sendall(b'{"op":"hello"}\n')
            require(json.loads(probe.makefile('rb').readline(200))['result']['protocol'] == 1)
    else:
        main()
