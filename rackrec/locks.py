"""Persistent protected archive time ranges."""
import copy
import json
import math
import os
from pathlib import Path
import secrets
import threading
import time


class Locks:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        try:
            self._rows = json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(self._rows, list): raise ValueError()
            for row in self._rows:
                self._range(row['from'], row['to'])
                if not isinstance(row['id'], str) or not isinstance(row['cam'], str): raise ValueError()
        except FileNotFoundError:
            self._rows = []
        except (ValueError, KeyError, TypeError):
            raise ValueError('Не удалось прочитать закреплённые отрезки') from None

    @staticmethod
    def _range(a, b):
        a, b = float(a), float(b)
        if not math.isfinite(a) or not math.isfinite(b) or b <= a:
            raise ValueError('Выбери непустой отрезок')
        return a, b

    def _save(self, rows):
        temporary = self.path.with_name(self.path.name+'.tmp')
        with temporary.open('w', encoding='utf-8') as stream:
            json.dump(rows, stream, ensure_ascii=False, allow_nan=False)
        os.chmod(temporary, 0o600)
        os.replace(temporary, self.path)
        self._rows = rows

    def add(self, cam_id, t_from, t_to, note=''):
        a, b = self._range(t_from, t_to)
        if not isinstance(cam_id, str) or not cam_id: raise ValueError('Не выбрана камера')
        with self.lock:
            eid = secrets.token_hex(6)
            while any(r['id']==eid for r in self._rows): eid = secrets.token_hex(6)
            row = {'id':eid, 'cam':cam_id, 'from':a, 'to':b, 'note':str(note), 't':time.time()}
            self._save(self._rows+[row])
            return copy.deepcopy(row)

    def remove(self, lock_id):
        with self.lock: self._save([r for r in self._rows if r['id'] != lock_id])

    def list(self, cam_id=None):
        with self.lock: return copy.deepcopy([r for r in self._rows if cam_id is None or r['cam']==cam_id])

    def covers(self, cam_id, t_from, t_to):
        a, b = float(t_from), float(t_to)
        with self.lock:
            return any(r['cam']==cam_id and r['from'] <= b and r['to'] >= a for r in self._rows)
