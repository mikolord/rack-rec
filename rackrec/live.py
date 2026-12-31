"""Live view: one ffmpeg -> HLS process per camera, started on demand and stopped when nobody asks for it for IDLE seconds."""
from collections import deque
import os, shutil, subprocess, threading, time
from . import ff

IDLE = 30
MAX_STREAMS = 8
RESTARTS = 10                      # quick restarts in a row (the stream died again within a minute) before giving up


class Live:
    def __init__(self, root, limit=MAX_STREAMS):
        self.limit = limit if type(limit) is int and 1 <= limit <= 25 else MAX_STREAMS
        self.root = root
        os.makedirs(root, exist_ok=True)
        self.s = {}                       # camera id -> {proc, last, dir, codec}
        self.lock = threading.Lock()
        threading.Thread(target=self._reaper, daemon=True).start()

    def running(self, cid):
        with self.lock:
            return any(key in self.s and self.s[key]['proc'].poll() is None for key in (cid, cid + '-s'))

    @staticmethod
    def _touch(session, viewer):
        now = time.time()
        session['last'] = now
        viewers = session['viewers']
        for key in list(viewers):
            if now - viewers[key] > IDLE:
                del viewers[key]
        viewers[viewer] = now

    def touch(self, cid, viewer=None):
        with self.lock:
            if cid in self.s:
                self._touch(self.s[cid], viewer)

    def folder(self, cid):
        return os.path.join(self.root, cid)

    def start(self, cam, codec, viewer=None):
        cid = cam['id']
        with self.lock:
            s = self.s.get(cid)
            if not s or s['proc'].poll() is not None:
                if s:
                    self._drop(cid)
                if sum(1 for x in self.s.values() if x['proc'].poll() is None) >= self.limit:
                    raise ff.FFError(f'Уже идёт {self.limit} живых потоков, закрой лишние')
                d = self.folder(cid)
                shutil.rmtree(d, ignore_errors=True)
                os.makedirs(d, exist_ok=True)
                cmd = ff.live_cmd(cam, d, codec)
                proc, err = self._launch(cmd)
                self.s[cid] = {'proc': proc, 'last': time.time(), 'dir': d, 'codec': codec, 'err': err, 'cmd': cmd,
                               'started': time.time(), 'restarts': 0, 'viewers': {}}
            self._touch(self.s[cid], viewer)
        self._wait_ready(cam)

    def _wait_ready(self, cam):
        cid = cam['id']
        pl = os.path.join(self.folder(cid), 'index.m3u8')
        end = time.time() + 20
        while time.time() < end:
            with self.lock:
                s = self.s.get(cid)
                dead = (s is None) or (s['proc'].poll() is not None)
            if dead:
                raise ff.FFError(ff.friendly(self._err_text(cid), cam))
            try:
                if '.ts' in open(pl, encoding='utf-8', errors='replace').read():
                    return
            except OSError:
                pass
            time.sleep(0.25)
        self.stop(cid)
        raise ff.FFError('Поток не успел запуститься: камера отвечает слишком долго')

    @staticmethod
    def _launch(cmd):
        # FFmpeg may echo a credential-bearing URL. Keep only a short in-memory tail.
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE, start_new_session=True)
        tail = deque(maxlen=8)

        def drain():
            with proc.stderr as pipe:
                for block in iter(lambda: pipe.read1(512), b''):
                    tail.append(block)

        threading.Thread(target=drain, daemon=True).start()
        return proc, tail

    def _err_text(self, cid):
        with self.lock:
            tail = self.s.get(cid, {}).get('err')
            return b''.join(list(tail or ())).decode(errors='replace')

    def _drop(self, cid):
        s = self.s.pop(cid, None)
        if not s:
            return
        try:
            if s['proc'].poll() is None:
                s['proc'].terminate()
                try:
                    s['proc'].wait(3)
                except subprocess.TimeoutExpired:
                    s['proc'].kill()
        except Exception:
            pass
        shutil.rmtree(s['dir'], ignore_errors=True)

    def stop(self, cid):
        with self.lock:
            self._drop(cid)

    def stop_camera(self, cid, viewer=None):
        # A camera has a main and a grid stream. A configuration change stops
        # both, but closing one viewer must not interrupt another session.
        with self.lock:
            for key in (cid, cid + '-s'):
                session = self.s.get(key)
                if session is None:
                    continue
                if viewer is not None:
                    session['viewers'].pop(viewer, None)
                    if any(time.time() - seen <= IDLE for seen in session['viewers'].values()):
                        continue
                self._drop(key)

    def stop_all(self):
        with self.lock:
            for cid in list(self.s):
                self._drop(cid)

    def _reaper(self):
        while True:
            time.sleep(5)
            now = time.time()
            with self.lock:
                for cid, s in list(self.s.items()):
                    dead = s['proc'].poll() is not None
                    if now - s['last'] > IDLE or (dead and s.get('restarts', 0) >= RESTARTS):
                        self._drop(cid)
                    elif dead and s.get('cmd') and now - s.get('started', 0) > 3:
                        # the camera dropped the stream while someone watches: start ffmpeg again in the same folder,
                        # segment numbers go on (epoch), the player sees a discontinuity and keeps playing
                        s['restarts'] = 0 if now - s.get('started', 0) > 60 else s.get('restarts', 0) + 1
                        try:
                            s['proc'], s['err'] = self._launch(s['cmd'])
                            s['started'] = now
                        except OSError:
                            self._drop(cid)
