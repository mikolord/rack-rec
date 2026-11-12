"""Live view: one ffmpeg -> HLS process per camera, started on demand and stopped when nobody asks for it for IDLE seconds."""
import os, shutil, subprocess, threading, time
from . import ff

IDLE = 30
MAX_STREAMS = 8
RESTARTS = 10                      # quick restarts in a row (the stream died again within a minute) before giving up


class Live:
    def __init__(self, root):
        self.root = root
        os.makedirs(root, exist_ok=True)
        self.s = {}                       # camera id -> {proc, last, dir, codec}
        self.lock = threading.Lock()
        threading.Thread(target=self._reaper, daemon=True).start()

    def running(self, cid):
        with self.lock:
            s = self.s.get(cid)
            return bool(s and s['proc'].poll() is None)

    def touch(self, cid):
        with self.lock:
            if cid in self.s:
                self.s[cid]['last'] = time.time()

    def folder(self, cid):
        return os.path.join(self.root, cid)

    def start(self, cam, codec):
        cid = cam['id']
        with self.lock:
            s = self.s.get(cid)
            if s and s['proc'].poll() is None:
                s['last'] = time.time()
            else:
                if s:
                    self._drop(cid)
                if sum(1 for x in self.s.values() if x['proc'].poll() is None) >= MAX_STREAMS:
                    raise ff.FFError(f'Уже идёт {MAX_STREAMS} живых потоков, закрой лишние')
                d = self.folder(cid)
                shutil.rmtree(d, ignore_errors=True)
                os.makedirs(d, exist_ok=True)
                err = open(os.path.join(d, 'err.log'), 'wb')
                cmd = ff.live_cmd(cam, d, codec)
                proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err, start_new_session=True)
                self.s[cid] = {'proc': proc, 'last': time.time(), 'dir': d, 'codec': codec, 'err': err, 'cmd': cmd,
                               'started': time.time(), 'restarts': 0}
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

    def _err_text(self, cid):
        try:
            with open(os.path.join(self.folder(cid), 'err.log'), 'rb') as f:
                return f.read()[-3000:].decode(errors='replace')
        except OSError:
            return ''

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
            s['err'].close()
        except Exception:
            pass
        shutil.rmtree(s['dir'], ignore_errors=True)

    def stop(self, cid):
        with self.lock:
            self._drop(cid)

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
                            s['proc'] = subprocess.Popen(s['cmd'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                                         stderr=s['err'], start_new_session=True)
                            s['started'] = now
                        except OSError:
                            self._drop(cid)
