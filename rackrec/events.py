"""Thread-safe daily JSONL event journal; repeated ids update an event."""
from datetime import datetime, timedelta
import copy
import json
import math
import os
from pathlib import Path
import re
import secrets
import threading
import tempfile
import time

KINDS = {'motion', 'offline', 'online', 'record_error', 'login', 'system'}
_ID = re.compile(r'[0-9a-f]{12}')


def _clean(value):
    if isinstance(value, dict):
        return {str(k): ('***' if re.search(r'password|passwd|token|secret|authorization|^pw$', str(k), re.I)
                         else _clean(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, str):
        value = re.sub(r'((?:rtsp|rtsps|https?)://)[^/\s@]+@', r'\1***@', value, flags=re.I)
        return re.sub(r'\b\d{5,}:[A-Za-z0-9_-]{20,}\b', '***', value)
    return value


class Events:
    def __init__(self, folder, keep_days=30):
        self.folder = Path(folder).resolve()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.snaps = self.folder / 'snaps'
        self.snaps.mkdir(exist_ok=True)
        if self.snaps.is_symlink():
            raise ValueError('Неверная папка снимков')
        self.keep_days = max(0, int(keep_days))
        self.lock = threading.RLock()
        self._index = self._read()
        self._frigate = {}
        for ev, _ in self._index.values():
            self._remember(ev)
        self._clean_orphans()

    def _remember(self, ev):
        data = ev.get('data')
        if isinstance(data, dict) and isinstance(data.get('frigateId'), str) and isinstance(ev.get('cam'), str):
            self._frigate[(ev['cam'], data['frigateId'])] = ev['id']

    def external(self, cid, key):
        """Lookup without re-reading all historical events on every poll."""
        with self.lock:
            return self.get(self._frigate.get((cid, key)))

    def attach(self, event_id, jpeg):
        """Frigate can report the object before its best frame is available."""
        if not isinstance(jpeg, bytes) or not jpeg.startswith(b'\xff\xd8') or len(jpeg) > 2_000_000:
            raise ValueError('Неверный снимок события')
        with self.lock:
            row = self._index.get(event_id)
            if not row or row[0].get('snap'):
                return
            ev = dict(row[0], snap=True)
            dest = self.snaps / (event_id + '.jpg')
            fd, temp = tempfile.mkstemp(prefix='.frame-', dir=self.snaps)
            try:
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(jpeg)
                os.replace(temp, dest)
                self._append(ev, row[1])
                self._index[event_id] = (ev, row[1])
            finally:
                Path(temp).unlink(missing_ok=True)

    def _files(self):
        return sorted(p for p in self.folder.glob('????-??-??.jsonl')
                      if not p.is_symlink() and self._day(p.stem))

    @staticmethod
    def _day(name):
        try:
            return datetime.strptime(name, '%Y-%m-%d').strftime('%Y-%m-%d') == name
        except ValueError:
            return False

    def _read(self):
        rows = {}
        for path in self._files():
            try:
                with path.open(encoding='utf-8', errors='replace') as stream:
                    for line in stream:
                        try:
                            ev = json.loads(line)
                            if (not isinstance(ev, dict) or not _ID.fullmatch(str(ev.get('id', '')))
                                    or ev.get('kind') not in KINDS or not isinstance(ev.get('t'), (float, int))
                                    or not math.isfinite(ev['t'])):
                                continue
                            rows[ev['id']] = (ev, path)
                        except (ValueError, TypeError):
                            continue
            except FileNotFoundError:
                continue
        return rows

    def _append(self, ev, path):
        if path.is_symlink():
            raise ValueError('Неверный файл журнала')
        encoded = json.dumps(ev, ensure_ascii=False, allow_nan=False) + '\n'
        with path.open('ab+') as stream:
            stream.seek(0, os.SEEK_END)
            if stream.tell():
                stream.seek(-1, os.SEEK_END)
                if stream.read(1) != b'\n':
                    stream.write(b'\n')
            stream.write(encoded.encode('utf-8'))
        os.chmod(path, 0o600)

    def add(self, kind, cam_id='', text='', data=None, snapshot=None, *, started=None, retention=None):
        if kind not in KINDS:
            raise ValueError('Неизвестный вид события')
        if snapshot is not None and not isinstance(snapshot, bytes):
            raise ValueError('Снимок должен быть JPEG в байтах')
        with self.lock:
            now = time.time() if started is None else float(started)
            existing = self._index
            eid = secrets.token_hex(6)
            while eid in existing or (self.snaps / (eid + '.jpg')).exists():
                eid = secrets.token_hex(6)
            ev = dict(id=eid, t=now, kind=kind, cam=_clean(str(cam_id)), text=_clean(str(text)),
                      data=_clean(data), snap=snapshot is not None)
            if retention in ('archive', 'independent') and kind == 'motion':
                ev['retention'] = retention
            # Validate serializability before writing either file.
            json.dumps(ev, allow_nan=False)
            path = self.folder / (datetime.fromtimestamp(now).strftime('%Y-%m-%d') + '.jsonl')
            snap = self.snaps / (eid + '.jpg')
            if snapshot is not None:
                with snap.open('xb') as stream:
                    stream.write(snapshot)
                os.chmod(snap, 0o600)
            try:
                self._append(ev, path)
            except Exception:
                if snapshot is not None:
                    snap.unlink(missing_ok=True)
                raise
            self._index[eid] = (copy.deepcopy(ev), path)
            self._remember(ev)
            return copy.deepcopy(ev)

    def end(self, event_id, t=None):
        if not isinstance(event_id, str) or not _ID.fullmatch(event_id):
            raise ValueError('Неверный номер события')
        with self.lock:
            row = self._index.get(event_id)
            if row is None:
                return
            original, path = row
            ev = copy.deepcopy(original)
            end = float(time.time() if t is None else t)
            if not math.isfinite(end) or end < ev['t']:
                raise ValueError('Неверное время окончания')
            ev['end'] = end
            self._append(ev, path)
            self._index[event_id] = (ev, path)

    def tag(self, event_id, obj, *, confidence=None):
        """add what the camera recognised (human | vehicle | animal) to an existing event"""
        if not isinstance(event_id, str) or not _ID.fullmatch(event_id) or obj not in ('human', 'vehicle', 'animal'):
            raise ValueError('Неверное событие или объект')
        with self.lock:
            row = self._index.get(event_id)
            if row is None:
                return False
            original, path = row
            ev = copy.deepcopy(original)
            data = ev.get('data') if isinstance(ev.get('data'), dict) else {}
            objs = list(data.get('objects') or [])
            if obj in objs:
                return False
            data['objects'] = objs + [obj]
            if confidence is not None:
                if type(confidence) not in (int, float) or not 0 <= confidence <= 1:
                    raise ValueError('Неверная уверенность детектора')
                data.setdefault('openvino', {})[obj] = round(confidence, 3)
            ev['data'] = data
            self._append(ev, path)
            self._index[event_id] = (ev, path)
            return True

    def query(self, t_from=None, t_to=None, cam=None, kinds=None, limit=200):
        kinds = {kinds} if isinstance(kinds, str) else set(kinds) if kinds is not None else None
        with self.lock:
            rows = [ev for ev, _ in self._index.values()
                    if (t_from is None or ev['t'] >= t_from) and (t_to is None or ev['t'] <= t_to)
                    and (cam is None or ev.get('cam') == cam) and (kinds is None or ev['kind'] in kinds)]
            return copy.deepcopy(sorted(rows, key=lambda ev: (ev['t'], ev['id']), reverse=True)[:max(0, int(limit))])

    def get(self, event_id):
        with self.lock:
            row = self._index.get(event_id)
            return copy.deepcopy(row[0]) if row else None

    def snapshot_path(self, event_id):
        if not isinstance(event_id, str) or not _ID.fullmatch(event_id):
            return None
        with self.lock:
            if event_id not in self._index:
                return None
            path = self.snaps / (event_id + '.jpg')
            return str(path) if path.is_file() and not path.is_symlink() else None

    def _clean_orphans(self):
        """Retry snapshots left behind after a committed event deletion."""
        for marker in self.folder.glob('.snapshot-gc-*.json'):
            if marker.is_symlink():
                continue
            try:
                with marker.open(encoding='utf-8') as stream:
                    ids = json.load(stream)
                if not isinstance(ids, list) or not all(isinstance(eid, str) and _ID.fullmatch(eid) for eid in ids):
                    continue
                for eid in ids:
                    if eid not in self._index:
                        snap = self.snaps / (eid + '.jpg')
                        if not snap.is_symlink():
                            snap.unlink(missing_ok=True)
                marker.unlink()
            except (OSError, ValueError, TypeError):
                continue

    def remove_matching(self, predicate, *, camera=None):
        """Remove selected events durably, preserving every other journal line."""
        removed = []
        with self.lock:
            groups = {}
            for eid, (ev, path) in self._index.items():
                if (camera is None or ev.get('cam') == camera) and predicate(copy.deepcopy(ev)):
                    groups.setdefault(path, set()).add(eid)
            for path, ids in groups.items():
                marker = self.folder / ('.snapshot-gc-' + secrets.token_hex(12) + '.json')
                with marker.open('x', encoding='utf-8') as stream:
                    os.chmod(marker, 0o600)
                    json.dump(sorted(ids), stream)
                    stream.flush()
                    os.fsync(stream.fileno())
                temporary = None
                try:
                    if path.is_symlink():
                        raise ValueError('Неверный файл журнала')
                    # Preserve unknown and malformed lines, too; never rebuild from
                    # the in-memory index, which intentionally ignores those lines.
                    with path.open('rb') as source:
                        lines = source.readlines()
                    fd, temporary = tempfile.mkstemp(prefix='.events-', dir=self.folder)
                    with os.fdopen(fd, 'wb') as out:
                        for line in lines:
                            try:
                                row = json.loads(line)
                                drop = isinstance(row, dict) and row.get('id') in ids
                            except (ValueError, UnicodeDecodeError, TypeError):
                                drop = False
                            if not drop:
                                out.write(line)
                        out.flush()
                        os.fsync(out.fileno())
                    os.replace(temporary, path)
                    temporary = None
                finally:
                    if temporary is not None:
                        try:
                            os.unlink(temporary)
                        except OSError:
                            pass
                for eid in ids:
                    ev = self._index.pop(eid)[0]
                    if isinstance(ev.get('data'), dict):
                        key = (ev.get('cam'), ev['data'].get('frigateId'))
                        if all(isinstance(k, str) for k in key) and self._frigate.get(key) == eid:
                            self._frigate.pop(key)
                    removed.append(eid)
                    snap = self.snaps / (eid + '.jpg')
                    try:
                        if not snap.is_symlink():
                            snap.unlink(missing_ok=True)
                    except OSError:
                        pass
                self._clean_orphans()
        return removed

    def expired_recording_candidates(self):
        """New archive-linked events whose recording may never have started.

        Only the recorder can tell whether footage actually exists. Return
        timestamps, not the event/snapshot payloads. Ignore legacy entries.
        """
        day = datetime.now().date() - timedelta(days=self.keep_days)
        cutoff = datetime.combine(day, datetime.min.time()).timestamp()
        result = {}
        with self.lock:
            for eid, (ev, _) in self._index.items():
                if ev.get('retention') != 'archive' or ev.get('kind') != 'motion':
                    continue
                start = ev['t']
                end = ev.get('end')
                if isinstance(end, (int, float)) and start <= end < cutoff:
                    result.setdefault(ev['cam'], {})[eid] = (start, end)
        return result

    def cleanup(self, active_ids=()):
        # Legacy motion history is never purged just because this version was
        # installed. Expiring independent events needs no disk scan. The recorder
        # handles archive-linked events after checking the actual footage.
        with self.lock:
            self._clean_orphans()
        cutoff = (datetime.now().date() - timedelta(days=self.keep_days)).isoformat()
        return self.remove_matching(lambda ev: (
            datetime.fromtimestamp(ev['t']).date().isoformat() < cutoff
            and (ev['kind'] != 'motion' or ev.get('retention') == 'independent')
            and ev['id'] not in active_ids))
