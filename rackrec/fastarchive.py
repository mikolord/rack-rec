"""Make seekable fast-start MP4 copies in anonymous memory, without changing recordings."""
from collections import OrderedDict
import os
import subprocess
import threading
import time

from . import ff

MAX_BYTES = 128 * 1024 * 1024
MAX_FILE = 96 * 1024 * 1024
CACHED_FOR = 90
GROWING_FOR = 10


class FastArchive:
    def __init__(self, max_bytes=MAX_BYTES, max_file=MAX_FILE):
        self.max_bytes = max_bytes
        self.max_file = max_file
        self.entries = OrderedDict()
        self.lock = threading.Lock()
        self.stopped = threading.Event()
        threading.Thread(target=self._reap, daemon=True).start()

    def _reap(self):
        while not self.stopped.wait(30):
            with self.lock:
                now = time.monotonic()
                for key, entry in list(self.entries.items()):
                    if now - entry['created'] > CACHED_FOR:
                        self._drop(key)

    def _drop(self, key):
        entry = self.entries.pop(key)
        os.close(entry['fd'])

    def open(self, path):
        """Return a duplicated fd, or None when fast-start remux is unavailable."""
        if not hasattr(os, 'memfd_create') or not hasattr(os, 'pread') or not ff.FFMPEG:
            return None
        with self.lock:
            now = time.monotonic()
            for key, entry in list(self.entries.items()):
                if now - entry['created'] > CACHED_FOR:
                    self._drop(key)
            try:
                st = os.stat(path)
            except OSError:
                return None
            if not 0 < st.st_size <= self.max_file:
                return None
            signature = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
            entry = self.entries.get(path)
            if entry:
                # While the recorder is writing, keep one consistent snapshot for range requests.
                growing = time.time() - st.st_mtime < GROWING_FOR
                same_snapshot = growing and now - entry['created'] < GROWING_FOR and signature[:2] == entry['signature'][:2]
                if signature == entry['signature'] or same_snapshot:
                    self.entries.move_to_end(path)
                    return os.dup(entry['fd'])
                self._drop(path)
            # Evict before allocating the next snapshot to keep idle memory bounded.
            while self.entries and sum(e['size'] for e in self.entries.values()) + st.st_size > self.max_bytes:
                self._drop(next(iter(self.entries)))
            try:
                fd = os.memfd_create('rackrec-archive', flags=0)
            except OSError:
                return None
            try:
                cmd = [ff.FFMPEG, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-i', path,
                       '-map', '0:v:0', '-map', '0:a:0?', '-c', 'copy', '-movflags', '+faststart',
                       '-f', 'mp4', '/proc/self/fd/' + str(fd)]
                result = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL, pass_fds=(fd,), timeout=30)
                size = os.fstat(fd).st_size
                if result.returncode or not 0 < size <= self.max_file or size > self.max_bytes:
                    os.close(fd)
                    return None
                while self.entries and sum(e['size'] for e in self.entries.values()) + size > self.max_bytes:
                    self._drop(next(iter(self.entries)))
                self.entries[path] = {'fd': fd, 'size': size, 'signature': signature, 'created': time.monotonic()}
                return os.dup(fd)
            except (OSError, subprocess.SubprocessError):
                os.close(fd)
                return None

    def close(self):
        self.stopped.set()
        with self.lock:
            for key in list(self.entries):
                self._drop(key)
