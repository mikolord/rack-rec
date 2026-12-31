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

    def add(self, kind, cam_id='', text='', data=None, snapshot=None, *, started=None):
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
            path = self.snaps / (event_id + '.jpg')
            return str(path) if path.is_file() and not path.is_symlink() else None

    def cleanup(self):
        with self.lock:
            cutoff = (datetime.now().date() - timedelta(days=self.keep_days)).isoformat()
            expired = {eid for eid, (_, path) in self._index.items() if path.stem < cutoff}
            for path in self._files():
                if path.stem < cutoff:
                    path.unlink(missing_ok=True)
            self._index = {eid: row for eid, row in self._index.items() if eid not in expired}
            retained = set(self._index)
            for path in self.snaps.glob('*.jpg'):
                if (not path.is_symlink() and _ID.fullmatch(path.stem) and path.stem not in retained
                        and (path.stem in expired or
                             datetime.fromtimestamp(path.stat().st_mtime).date().isoformat() < cutoff)):
                    path.unlink(missing_ok=True)
