"""Low-resolution motion detection with illumination compensation."""
from collections import deque
import math
import subprocess
import threading
import time

from . import ff


def score(prev, cur, threshold=18):
    if len(prev) != len(cur):
        raise ValueError('Размеры кадров не совпадают')
    return sum(abs(a-b) > threshold for a, b in zip(prev, cur)) / len(cur) if cur else 0.0


def inside(x, y, poly):
    """point in polygon (even-odd rule); poly = [[x, y], ...] in fractions of the frame"""
    hit = False
    try:
        n = len(poly)
        for i in range(n):
            x1, y1 = map(float, poly[i])
            x2, y2 = map(float, poly[(i + 1) % n])
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                hit = not hit
    except (TypeError, ValueError, ZeroDivisionError):
        return False
    return hit


class FrameDetector:
    """Pure frame/time state machine. feed -> (level, 'start'|'end'|None)."""
    def __init__(self, w=96, h=54, sens=5, mask=None, zones=None):
        self.w, self.h = int(w), int(h)
        sens = max(1, min(10, int(sens)))
        self.fraction = .20 - (sens-1) * .02
        excluded = set()
        polys = [z for z in (zones or []) if isinstance(z, (list, tuple)) and len(z) >= 3]
        if polys:                                  # guard zones: only motion inside them counts
            for yy in range(self.h):
                for xx in range(self.w):
                    if not any(inside((xx + .5) / self.w, (yy + .5) / self.h, p) for p in polys):
                        excluded.add(yy*self.w+xx)
        for rect in mask or []:
            try:
                x, y, width, height = map(float, rect)
                if not all(math.isfinite(n) for n in (x, y, width, height)) or width <= 0 or height <= 0:
                    continue
                x0, x1 = max(0, math.floor(x*self.w)), min(self.w, math.ceil((x+width)*self.w))
                y0, y1 = max(0, math.floor(y*self.h)), min(self.h, math.ceil((y+height)*self.h))
                excluded.update(yy*self.w+xx for yy in range(y0, y1) for xx in range(x0, x1))
            except (TypeError, ValueError, OverflowError):
                continue
        self.indices = [i for i in range(self.w*self.h) if i not in excluded]
        self.prev = None
        self.active, self.hits, self.last_hot = False, 0, 0

    def feed(self, frame, now):
        if len(frame) != self.w*self.h:
            raise ValueError('Неверный размер кадра')
        previous, self.prev = self.prev, bytes(frame)
        if previous is None or not self.indices:
            level = 0.0
        else:
            differences = [frame[i]-previous[i] for i in self.indices]
            # A median shift removes uniform lighting changes without hiding a small moving patch.
            shift = sorted(differences)[len(differences)//2]
            level = sum(abs(d-shift) > 18 for d in differences) / len(differences)
        if level > self.fraction:
            self.last_hot = now
            self.hits += 1
            if not self.active and self.hits >= 2:
                self.active = True
                return level, 'start'
        else:
            self.hits = 0
            if self.active and now - self.last_hot >= 5:
                self.active = False
                return level, 'end'
        return level, None


class MotionWatch:
    def __init__(self, get_cameras, on_event, log=print, fps=2, w=96, h=54):
        self.get_cameras, self.on_event, self.log = get_cameras, on_event, log
        self.fps, self.w, self.h = float(fps), int(w), int(h)
        if not math.isfinite(self.fps) or self.fps <= 0 or self.w < 1 or self.h < 1:
            raise ValueError('Неверный размер или частота кадров')
        self.lock, self._ops = threading.RLock(), threading.RLock()
        self._entries = {}
        self._stop = threading.Event()
        self._thread = None

    def _command(self, cam):
        source = dict(cam)
        if cam.get('sub'):
            source['url'] = cam['sub']
        return [ff.FFMPEG, '-hide_banner', '-loglevel', 'warning', '-nostdin'] + ff.input_args(source) + [
            '-map', '0:v:0', '-an', '-vf', f'fps={self.fps:g},scale={self.w}:{self.h},format=gray',
            '-f', 'rawvideo', '-pix_fmt', 'gray', 'pipe:1']

    def _emit(self, cid, phase, level):
        try:
            self.on_event(cid, phase, {'score': level, 'jpeg': None})
        except Exception:
            self._log('Движение: не удалось обработать событие')

    def _log(self, text):
        try:
            self.log(text)
        except Exception:
            pass

    @staticmethod
    def _stderr(pipe, tail, lock):
        try:
            while True:
                chunk = pipe.read(1024)
                if not chunk:
                    break
                with lock:
                    tail.append(chunk)
        except (OSError, ValueError):
            pass
        finally:
            pipe.close()

    def _worker(self, entry):
        cam, proc = entry['cam'], entry['proc']
        detector = entry['detector']
        try:
            while not entry['stop'].is_set():
                frame = bytearray()
                while len(frame) < self.w*self.h:
                    chunk = proc.stdout.read(self.w*self.h-len(frame))
                    if not chunk:
                        break
                    frame.extend(chunk)
                if len(frame) != self.w*self.h or entry['stop'].is_set():
                    break
                level, phase = detector.feed(frame, time.monotonic())
                with entry['lock']:
                    entry['level'] = level
                if phase:
                    self._emit(cam['id'], phase, level)
        except (OSError, ValueError):
            pass
        finally:
            proc.stdout.close()
            if detector.active:
                self._emit(cam['id'], 'end', 0.0)
            # An EOF can happen before ffmpeg exits; stop it before scheduling a replacement.
            self._terminate(proc)
            entry['reader'].join(timeout=2)
            if not entry['stop'].is_set():
                with entry['lock']:
                    text = b''.join(entry['tail']).decode(errors='replace')
                self._fail(entry, text)

    @staticmethod
    def _terminate(proc):
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
            except ProcessLookupError:
                pass

    def _fail(self, entry, text):
        error = ff.friendly(text, entry['cam'])
        with entry['lock']:
            entry.update(state='error', error=error, retry=time.monotonic()+entry['delay'])
            entry['delay'] = min(60, entry['delay']*2)
        self._log('Движение: ' + error)

    def _launch(self, entry):
        try:
            if not ff.FFMPEG:
                raise OSError('В системе нет ffmpeg')
            settings = entry['cam'].get('motion')
            settings = settings if isinstance(settings, dict) else {}
            entry['detector'] = FrameDetector(self.w, self.h, settings.get('sens', 5), settings.get('mask'), settings.get('zones'))
            entry['stop'].clear()
            proc = subprocess.Popen(self._command(entry['cam']), stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
            entry.update(proc=proc, tail=deque(maxlen=8))
            entry['reader'] = threading.Thread(target=self._stderr,
                                               args=(proc.stderr, entry['tail'], entry['lock']), daemon=True)
            entry['worker'] = threading.Thread(target=self._worker, args=(entry,), daemon=True)
            with entry['lock']:
                entry.update(state='watching', error='', level=0.0)
            entry['reader'].start()
            entry['worker'].start()
        except (OSError, ValueError) as exc:
            self._fail(entry, str(exc))

    def _drop(self, entry):
        entry['stop'].set()
        self._terminate(entry.get('proc'))
        worker = entry.get('worker')
        if worker and worker is not threading.current_thread():
            worker.join(timeout=5)

    def sync(self):
        with self._ops:
            if self._stop.is_set():
                return
            cams = {c['id']: dict(c) for c in self.get_cameras()}
            dropped, launch = [], []
            with self.lock:
                for cid in list(self._entries):
                    if cid not in cams:
                        dropped.append(self._entries.pop(cid))
                for cid, cam in cams.items():
                    wanted = bool(cam.get('enabled', True) and cam.get('motion'))
                    key = (ff.full_url(cam), cam.get('sub'), cam.get('transport'), repr(cam.get('motion')))
                    entry = self._entries.get(cid)
                    if entry is None or entry['key'] != key or not wanted:
                        if entry:
                            dropped.append(entry)
                        entry = dict(cam=cam, key=key, state='off', error='', level=0.0,
                                     retry=0, delay=5, lock=threading.RLock(), stop=threading.Event())
                        self._entries[cid] = entry
                    if wanted:
                        worker = entry.get('worker')
                        if (worker is None or not worker.is_alive()) and time.monotonic() >= entry['retry']:
                            launch.append(entry)
            for entry in dropped:
                self._drop(entry)
            for entry in launch:
                self._launch(entry)

    def status(self):
        with self.lock:
            result = {}
            for cid, entry in self._entries.items():
                with entry['lock']:
                    result[cid] = {k: entry[k] for k in ('state', 'level', 'error')}
            return result

    def start(self):
        with self.lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def _run(self):
        while not self._stop.is_set():
            try:
                self.sync()
            except Exception:
                self._log('Движение: не удалось обновить состояние')
            self._stop.wait(1)

    def stop_all(self):
        self._stop.set()
        with self._ops:
            with self.lock:
                entries = list(self._entries.values())
            for entry in entries:
                self._drop(entry)
                with entry['lock']:
                    entry.update(state='off', level=0.0, error='')
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=5)
