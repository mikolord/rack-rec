"""Minute-keyed archive JPEG cache with at most two decoders."""
from datetime import datetime, timedelta
import hashlib
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import weakref
from . import archive, ff


class Thumbs:
    def __init__(self, recorder, cache_dir, width=320):
        self.recorder, self.width = recorder, int(width)
        if not 16 <= self.width <= 1920:
            raise ValueError('Ширина миниатюры: от 16 до 1920')
        self.cache_dir = Path(cache_dir).resolve()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._semaphore = threading.BoundedSemaphore(2)
        self._lock = threading.RLock()
        self._keys = weakref.WeakValueDictionary()

    def _key(self, cam_id, t):
        t = float(t)
        if not math.isfinite(t):
            raise ValueError('Неверное время')
        digest = hashlib.sha256((str(cam_id)+'|'+str(self.width)).encode()).hexdigest()[:24]
        return f'{digest}-{math.floor(t/60)}.jpg'

    def path(self, key):
        if not isinstance(key, str) or not re.fullmatch(r'[0-9a-f]{24}--?\d+\.jpg', key):
            return None
        path = self.cache_dir/key
        if path.is_symlink() or not path.resolve().is_relative_to(self.cache_dir):
            return None
        return str(path)

    def at(self, cam_id, t):
        try:
            key = self._key(cam_id, t)
            path = self.path(key)
            if not path:
                return None
            with self._lock:
                lock = self._keys.get(key)
                if lock is None:
                    lock = threading.Lock()
                    self._keys[key] = lock
            with lock:
                cached = Path(path)
                if cached.is_file():
                    data = cached.read_bytes()
                    if data.startswith(b'\xff\xd8'):
                        return data
                day = datetime.fromtimestamp(float(t)).strftime('%Y-%m-%d')
                segment, offset = archive.find(self.recorder.segments(cam_id, day), t)
                if segment is None or segment['start'] > float(t) or not ff.FFMPEG:
                    return None
                source = self.recorder.path(segment['file'])
                if not source or not Path(source).is_file():
                    return None
                with self._semaphore:
                    result = subprocess.run([ff.FFMPEG, '-v', 'error', '-nostdin', '-ss', str(offset),
                                             '-i', source, '-frames:v', '1', '-vf', f'scale={self.width}:-2',
                                             '-c:v', 'mjpeg', '-f', 'image2pipe', 'pipe:1'],
                                            stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
                if result.returncode or not result.stdout.startswith(b'\xff\xd8'):
                    return None
                fd, temporary = tempfile.mkstemp(prefix='.thumb-', dir=self.cache_dir)
                try:
                    with os.fdopen(fd, 'wb') as stream:
                        stream.write(result.stdout)
                    os.replace(temporary, cached)
                finally:
                    if os.path.exists(temporary): os.unlink(temporary)
                return result.stdout
        except (OSError, ValueError, OverflowError, subprocess.SubprocessError):
            return None

    def strip(self, cam_id, day, step=600):
        dt = datetime.strptime(day, '%Y-%m-%d')
        if dt.strftime('%Y-%m-%d') != day or not math.isfinite(float(step)) or step < 1:
            raise ValueError('Неверный день или шаг')
        left, right = dt.timestamp(), (dt+timedelta(days=1)).timestamp()
        points = {}
        for s in self.recorder.segments(cam_id, day):
            t, end = max(left, s['start']), min(right, s['end'])
            while t < end:
                key = self._key(cam_id, t)
                points.setdefault(key, {'t': t, 'url_key': key})
                t += step
        return sorted(points.values(), key=lambda p:p['t'])

    def cleanup(self, max_bytes=200*1024*1024):
        with self._lock:
            files = []
            for p in self.cache_dir.glob('*.jpg'):
                if self.path(p.name) is not None:
                    try:
                        st = p.stat()
                        files.append((st.st_mtime, p, st.st_size))
                    except FileNotFoundError:
                        pass
            total = sum(size for _, _, size in files)
            for _, path, size in sorted(files):
                if total <= max(0, max_bytes):
                    break
                path.unlink(missing_ok=True)
                total -= size
