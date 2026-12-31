"""Continuous, clock-aligned recording and a filesystem-backed archive."""
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path, PureWindowsPath
import os
import re
import math
import shutil
import subprocess
import threading
import time

from . import ff


class Recorder:
    def __init__(self, root, get_cameras, log=print, segment_time=300, stall=60):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.get_cameras = get_cameras
        self.log = log
        self.segment_time = int(segment_time)
        self.stall = float(stall)
        if not math.isfinite(self.stall) or self.stall <= 0:
            raise ValueError('Время ожидания видео должно быть больше нуля')
        if self.segment_time < 1:
            raise ValueError('Длина сегмента должна быть больше нуля')
        self.lock = threading.RLock()
        self._entries = {}
        self._stop = threading.Event()
        self._thread = None

    def path(self, rel):
        if not isinstance(rel, str) or not rel or '\x00' in rel:
            return None
        # Reject Windows syntax on Linux too, before resolving symlinks.
        win = PureWindowsPath(rel)
        if win.drive or win.root or '\\' in rel or '..' in Path(rel).parts:
            return None
        try:
            p = (self.root / rel).resolve()
            if p == self.root or not p.is_relative_to(self.root):
                return None
            return str(p)
        except (OSError, ValueError, RuntimeError):
            return None

    @staticmethod
    def _valid_id(cid):
        return isinstance(cid, str) and re.fullmatch(r'[A-Za-z0-9_-]+', cid) is not None

    @staticmethod
    def _valid_day(day):
        try:
            return datetime.strptime(day, '%Y-%m-%d').strftime('%Y-%m-%d') == day
        except (TypeError, ValueError):
            return False

    def _folder(self, cid, day):
        return self.path(f'{cid}/{day}') if self._valid_id(cid) and self._valid_day(day) else None

    def _prepare(self, cid):
        for offset in (0, 1):
            day = (datetime.now() + timedelta(days=offset)).strftime('%Y-%m-%d')
            folder = self._folder(cid, day)
            if folder is None:
                raise ValueError('Неверная папка камеры')
            Path(folder).mkdir(parents=True, exist_ok=True)

    def _command(self, cam):
        video = ['-c:v', 'copy']
        segment = int(cam.get('segment_time') or self.segment_time)
        if ff.is_demo(cam):
            video = ['-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p',
                     '-g', str(min(30, 15 * segment)), '-sc_threshold', '0']
        audio = ['-an']
        if cam.get('audio_rec') and cam.get('audio'):
            # 'audio' holds the audio codec name found by the probe; AAC is copied, everything else is converted
            codec = str(cam.get('audio') or '').lower()
            audio = ['-map', '0:a:0?'] + (['-c:a', 'copy'] if codec in ('aac', 'mp4a') else
                    ['-c:a', 'aac', '-b:a', '64k', '-ar', '16000'])
        # Use a relative pattern and cwd: percent signs in root/id stay literal.
        return [ff.FFMPEG, '-hide_banner', '-loglevel', 'warning', '-nostdin', '-y'] + ff.input_args(cam) + [
            '-map', '0:v:0'] + audio + video + [
            '-f', 'segment', '-segment_time', str(segment), '-segment_atclocktime', '1',
            '-reset_timestamps', '1', '-strftime', '1', '-segment_format', 'mp4',
            # Flush the inner MP4 muxer so even low-bitrate fragments are readable before rollover.
            '-segment_format_options', 'movflags=+frag_keyframe+empty_moov+default_base_moof:flush_packets=1',
            '%Y-%m-%d/%H-%M-%S.mp4']

    @staticmethod
    def _read_errors(pipe, tail, tail_lock):
        try:
            while True:
                chunk = pipe.read(1024)
                if not chunk:
                    break
                with tail_lock:
                    tail.append(chunk)
        except (OSError, ValueError):
            pass
        finally:
            pipe.close()

    def _error(self, entry, text):
        error = ff.friendly(text, entry['cam'])
        entry.update(state='error', since=time.time(), error=error, bytes_per_s=0.0)
        entry['retry'] = time.monotonic() + entry['delay']
        entry['delay'] = min(60, entry['delay'] * 2)
        try:
            self.log('Запись: ' + error)
        except Exception:
            pass

    def _launch(self, entry):
        try:
            if not ff.FFMPEG:
                raise OSError('В системе нет ffmpeg')
            self._prepare(entry['cam']['id'])
            tail, tail_lock = deque(maxlen=8), threading.Lock()
            proc = subprocess.Popen(self._command(entry['cam']),
                                    cwd=self.path(entry['cam']['id']), stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                    start_new_session=True)
            reader = threading.Thread(target=self._read_errors, args=(proc.stderr, tail, tail_lock), daemon=True)
            entry.update(proc=proc, tail=tail, tail_lock=tail_lock, reader=reader,
                         state='recording', since=time.time(), error='', bytes_per_s=0.0)
            now = time.monotonic()
            entry.update(growth_file=self._file_size(entry['cam']['id']), growth_at=now,
                         growth_total=0, samples=deque([(now, 0)]))
            reader.start()
        except (OSError, ValueError) as exc:
            self._error(entry, str(exc))

    @staticmethod
    def _terminate(entry):
        proc = entry.get('proc')
        if proc is None:
            return
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
            except ProcessLookupError:
                pass
        entry['reader'].join(timeout=2)
        entry['proc'] = None

    def sync(self):
        with self.lock:
            if self._stop.is_set():
                return
            cameras = {c['id']: dict(c) for c in self.get_cameras() if self._valid_id(c.get('id'))}
            for cid in list(self._entries):
                if cid not in cameras:
                    self._terminate(self._entries.pop(cid))
            for cid, cam in cameras.items():
                key = (ff.full_url(cam), cam.get('transport', 'tcp'), cam.get('audio'), cam.get('audio_rec'),
                       int(cam.get('segment_time') or self.segment_time))
                wanted = cam.get('enabled', True) and cam.get('record', 'off') == 'continuous'
                entry = self._entries.get(cid)
                if entry is None or entry['key'] != key or not wanted:
                    if entry:
                        self._terminate(entry)
                    if entry is None or entry['key'] != key or entry['state'] != 'off':
                        entry = dict(cam=cam, key=key, proc=None, state='off', since=time.time(),
                                     error='', restarts=0, retry=0, delay=5, bytes_per_s=0.0)
                        self._entries[cid] = entry
                if not wanted:
                    continue
                proc = entry.get('proc')
                if proc is not None and proc.poll() is not None:
                    entry['reader'].join(timeout=2)
                    with entry['tail_lock']:
                        text = b''.join(entry['tail']).decode(errors='replace')
                    entry['proc'] = None
                    self._error(entry, text)
                if entry.get('proc') is None and time.monotonic() >= entry['retry']:
                    if entry['state'] == 'error':
                        entry['restarts'] += 1
                    self._launch(entry)
                elif entry.get('proc') is not None:
                    try:
                        self._prepare(cid)
                        self._measure(entry)
                    except OSError as exc:
                        self._terminate(entry)
                        self._error(entry, str(exc))

    def status(self):
        with self.lock:
            return {cid: {k: entry[k] for k in ('state', 'since', 'error', 'restarts', 'bytes_per_s')}
                    for cid, entry in self._entries.items()}

    def start(self):
        with self.lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def _run(self):
        next_cleanup = 0
        while not self._stop.is_set():
            try:
                self.sync()
                if time.monotonic() >= next_cleanup:
                    self.cleanup()
                    next_cleanup = time.monotonic() + 600
            except Exception:
                # Never expose exception arguments containing camera credentials.
                try:
                    self.log('Запись: не удалось обновить состояние')
                except Exception:
                    pass
            with self.lock:
                retries = [e['retry'] for e in self._entries.values() if e['state'] == 'error']
            delay = min([10] + [max(.1, t - time.monotonic()) for t in retries])
            self._stop.wait(delay)

    def stop_all(self):
        self._stop.set()
        with self.lock:
            for entry in self._entries.values():
                self._terminate(entry)
                entry.update(state='off', since=time.time(), error='', bytes_per_s=0.0)
            thread = self._thread
        if thread and thread is not threading.current_thread():
            thread.join(timeout=10)

    def days(self, cam_id):
        """the days with recordings. Cheap: we only look whether a day folder holds files at all —
        collecting every segment of every day (stat on each file) is too slow for the archive to open."""
        folder = self.path(cam_id) if self._valid_id(cam_id) else None
        if folder is None:
            return []
        try:
            days = [p for p in Path(folder).iterdir()
                    if not p.is_symlink() and p.is_dir() and self._valid_day(p.name)]
        except OSError:
            return []
        out = []
        for p in days:
            try:
                with os.scandir(p) as it:
                    if any(e.is_file() and e.name.endswith('.mp4') for e in it):
                        out.append(p.name)
            except OSError:
                pass
        return sorted(out)

    def segments(self, cam_id, day):
        folder = self._folder(cam_id, day)
        if folder is None:
            return []
        # the recorder's lock is not taken here: the archive must not wait for the recorder's sync
        entry = self._entries.get(cam_id)
        running = bool(entry and entry.get('proc') and entry['proc'].poll() is None)
        current = self._latest(cam_id) if running else None
        result = []
        try:
            files = list(Path(folder).iterdir())
        except OSError:
            return []
        for p in files:
            if p.is_symlink() or not re.fullmatch(r'\d{2}-\d{2}-\d{2}\.mp4', p.name):
                continue
            try:
                start = datetime.strptime(day + ' ' + p.stem, '%Y-%m-%d %H-%M-%S').timestamp()
                stat = p.stat()
                if not p.is_file() or stat.st_size < 1024:
                    continue
                result.append(dict(start=start, end=time.time() if p == current else stat.st_mtime,
                                   file=f'{cam_id}/{day}/{p.name}', size=stat.st_size))
            except (OSError, ValueError):
                continue
        return sorted(result, key=lambda s: s['start'])

    def _latest(self, cid):
        # Called every few seconds for each recorder. Do not stat the entire archive.
        folder = self.path(cid) if self._valid_id(cid) else None
        if not folder:
            return None
        try:
            with os.scandir(folder) as entries:
                days = sorted((e.name for e in entries if e.is_dir(follow_symlinks=False)
                               and self._valid_day(e.name)), reverse=True)
        except OSError:
            return None
        for day in days:
            try:
                with os.scandir(os.path.join(folder, day)) as entries:
                    name = max((e.name for e in entries if e.is_file(follow_symlinks=False)
                                and re.fullmatch(r'(?:[01]\d|2[0-3])-[0-5]\d-[0-5]\d\.mp4', e.name)), default=None)
                if name:
                    return Path(folder) / day / name
            except OSError:
                continue
        return None

    def latest_segment(self, cid):
        """Use actual file mtime for freshness, even if the encoder is still running."""
        path = self._latest(cid)
        if path is None:
            return None
        try:
            stat = path.stat()
            start = datetime.strptime(path.parent.name + ' ' + path.stem, '%Y-%m-%d %H-%M-%S').timestamp()
            return dict(file=f'{cid}/{path.parent.name}/{path.name}', start=start,
                        end=stat.st_mtime, size=stat.st_size)
        except (OSError, ValueError):
            return None

    def _file_size(self, cid):
        latest = self._latest(cid)
        try:
            return (str(latest), latest.stat().st_size) if latest else (None, 0)
        except OSError:
            return None, 0

    def _measure(self, entry):
        now = time.monotonic()
        current = self._file_size(entry['cam']['id'])
        previous = entry['growth_file']
        delta = max(0, current[1]-previous[1]) if current[0] == previous[0] else current[1]
        if delta:
            entry['growth_at'] = now
            entry['growth_total'] += delta
        entry['growth_file'] = current
        samples = entry['samples']
        samples.append((now, entry['growth_total']))
        while len(samples)>1 and samples[1][0] <= now-60:
            samples.popleft()
        elapsed = now-samples[0][0]
        entry['bytes_per_s'] = (entry['growth_total']-samples[0][1])/elapsed if elapsed>0 else 0.0
        if now-entry['growth_at'] >= self.stall:
            self._terminate(entry)
            self._error(entry, 'Камера перестала присылать видео')

    def _free_pct(self):
        usage = shutil.disk_usage(self.root)
        return usage.free * 100 / usage.total if usage.total else 100

    def cleanup(self, keep_days=14, min_free_pct=10, protected=None, on_removed=None):
        with self.lock:
            active_days = set()
            today = datetime.now().date()
            for cid, entry in self._entries.items():
                if entry.get('proc') and entry['proc'].poll() is None:
                    latest = self._latest(cid)
                    if latest:
                        active_days.add(latest.parent)
                    # Protect whole days to avoid racing a segment rollover.
                    for offset in (0, 1):
                        folder = self._folder(cid, (today + timedelta(days=offset)).isoformat())
                        if folder:
                            active_days.add(Path(folder))
            candidates = []
            for cam in self.root.iterdir():
                if cam.is_symlink() or not cam.is_dir() or not self._valid_id(cam.name):
                    continue
                for day in cam.iterdir():
                    if day.is_symlink() or not day.is_dir() or not self._valid_day(day.name):
                        continue
                    if day not in active_days:
                        candidates.append(day)
            cutoff = (today - timedelta(days=max(0, keep_days))).isoformat()
            owner = getattr(on_removed, '__self__', None)
            prepare = getattr(owner, 'prepare_recordings', None)
            for day in sorted(candidates, key=lambda p: (p.name, p.parent.name)):
                if day.name >= cutoff and self._free_pct() >= min_free_pct:
                    continue
                if protected is None and on_removed is None:
                    shutil.rmtree(day)
                    continue
                items = []
                for p in sorted(day.iterdir()):
                    if p.is_symlink() or not p.is_file() or not re.fullmatch(r'\d{2}-\d{2}-\d{2}\.mp4', p.name):
                        continue
                    try:
                        start = datetime.strptime(day.name+' '+p.stem, '%Y-%m-%d %H-%M-%S').timestamp()
                        end = max(start, p.stat().st_mtime)
                    except (OSError, ValueError):
                        continue
                    if protected is None or not protected(day.parent.name, start, end):
                        items.append((p, start, end))
                cid = day.parent.name
                if prepare is not None and items:
                    prepare(cid, [(str(p.relative_to(self.root)), start, end) for p, start, end in items])
                deleted = []
                for p, start, end in items:
                    try:
                        p.unlink()
                    except FileNotFoundError:
                        continue
                    deleted.append((start, end))
                try:
                    day.rmdir()
                except OSError:
                    pass
                if on_removed is not None and deleted:
                    on_removed(cid, deleted)
