"""Единый журнал действий: что происходило в регистраторе — движение и тревоги, срабатывания правил,
доставка уведомлений, ошибки записи, входы пользователей, состояние диска.

Хранение: дневные JSONL-файлы в папке журнала (/data/journal/ГГГГ-ММ-ДД.jsonl), режим 600.
Ротация: храним `journalDays` дней (по умолчанию 30) и не больше `journalMaxMb` МБ (по умолчанию 64):
при превышении размера самые старые дни удаляются.

Запись: {t, cat, level, cam, text, data}
    cat   — motion, alarm, object, camera, action, notify, record, user, storage, system
    level — info, warn, error
"""
import csv
import io
import json
import math
import os
import re
import threading
import time
from datetime import datetime, timedelta

CATEGORIES = ('motion', 'alarm', 'object', 'camera', 'action', 'notify', 'record', 'user', 'storage', 'system')
LEVELS = ('info', 'warn', 'error')
CAT_TEXT = {'motion': 'Движение', 'alarm': 'Тревога', 'object': 'Объект', 'camera': 'Камера',
            'action': 'Правило', 'notify': 'Уведомление', 'record': 'Запись', 'user': 'Пользователь',
            'storage': 'Хранилище', 'system': 'Система'}
LEVEL_TEXT = {'info': 'обычное', 'warn': 'внимание', 'error': 'ошибка'}
_DAY = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_SECRET = re.compile(r'password|passwd|token|secret|authorization|^pw$', re.I)


def _clean(value):
    """no secrets in the journal"""
    if isinstance(value, dict):
        return {str(k): ('***' if _SECRET.search(str(k)) else _clean(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, str):
        value = re.sub(r'((?:rtsp|rtsps|https?)://)[^/\s@]+@', r'\1***@', value, flags=re.I)
        return re.sub(r'\b\d{5,}:[A-Za-z0-9_-]{20,}\b', '***', value)
    return value


class Journal:
    """the journal of what happened; writes are cheap, reads are filtered by time, category and camera"""

    def __init__(self, folder, keep_days=30, max_mb=64, log=print):
        self.folder = os.path.abspath(folder)
        self.keep_days = max(1, min(365, int(keep_days)))
        self.max_bytes = max(1, int(max_mb)) * 1024 * 1024
        self.log = log
        self.lock = threading.RLock()
        self._last = {}                  # (cat, cam) -> moment of the last entry: no flooding
        try:
            os.makedirs(self.folder, exist_ok=True)
        except OSError:
            pass

    # ---- the files
    def _files(self):
        try:
            names = os.listdir(self.folder)
        except OSError:
            return []
        out = []
        for name in names:
            if not name.endswith('.jsonl'):
                continue
            day = name[:-6]
            if not _DAY.match(day):
                continue
            path = os.path.join(self.folder, name)
            if os.path.islink(path) or not os.path.isfile(path):
                continue
            out.append((day, path))
        return sorted(out)

    def _path_for(self, when):
        return os.path.join(self.folder, datetime.fromtimestamp(when).strftime('%Y-%m-%d') + '.jsonl')

    def _append(self, entry):
        path = self._path_for(entry['t'])
        if os.path.islink(path):
            raise ValueError('Неверный файл журнала')
        line = json.dumps(entry, ensure_ascii=False, allow_nan=False) + '\n'
        with open(path, 'ab+') as stream:
            stream.seek(0, os.SEEK_END)
            if stream.tell():
                stream.seek(-1, os.SEEK_END)
                if stream.read(1) != b'\n':
                    stream.write(b'\n')
            stream.write(line.encode('utf-8'))
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass

    # ---- writing
    def add(self, cat, text, cam='', level='info', data=None, spam=0):
        """add an entry. spam: seconds to skip the same (category, camera) for a noisy source"""
        if cat not in CATEGORIES:
            cat = 'system'
        if level not in LEVELS:
            level = 'info'
        now = time.time()
        key = (cat, str(cam))
        with self.lock:
            last = self._last.get(key, float('-inf'))
            if spam and now - last < spam:
                return None
            self._last[key] = now
        entry = {'t': round(now, 3), 'cat': cat, 'level': level, 'cam': str(cam)[:64],
                 'text': str(text or '')[:400], 'data': _clean(data) if data else None}
        try:
            json.dumps(entry, allow_nan=False)
        except (TypeError, ValueError):
            entry['data'] = None
        try:
            with self.lock:
                self._append(entry)
        except Exception:
            try:
                self.log('Журнал: не удалось записать строку')
            except Exception:
                pass
            return None
        return entry

    # ---- reading
    @staticmethod
    def _entry(raw):
        try:
            row = json.loads(raw)
        except (TypeError, ValueError):
            return None
        if not isinstance(row, dict):
            return None
        t = row.get('t')
        if not isinstance(t, (int, float)) or isinstance(t, bool) or not math.isfinite(t):
            return None
        if row.get('cat') not in CATEGORIES:
            return None
        row['t'] = float(t)
        row['level'] = row.get('level') if row.get('level') in LEVELS else 'info'
        row['cam'] = str(row.get('cam') or '')
        row['text'] = str(row.get('text') or '')[:400]
        return row

    def _read(self, t_from=None, t_to=None):
        rows = []
        files = self._files()
        if len(files) > 400:                       # a very long life: the oldest days are not needed
            files = files[-400:]
        for _, path in files:
            try:
                with open(path, encoding='utf-8', errors='replace') as stream:
                    for raw in stream:
                        row = self._entry(raw)
                        if row is None:
                            continue
                        if t_from is not None and row['t'] < t_from:
                            continue
                        if t_to is not None and row['t'] > t_to:
                            continue
                        rows.append(row)
            except OSError:
                continue
        # the newest first; among the ones of the same moment — the later written one
        rows = list(enumerate(rows))
        rows.sort(key=lambda pair: (pair[1]['t'], pair[0]), reverse=True)
        return [row for _, row in rows]

    @staticmethod
    def _filter(rows, cats=None, levels=None, cam=None, q=None):
        if cats:
            rows = [r for r in rows if r['cat'] in cats]
        if levels:
            rows = [r for r in rows if r['level'] in levels]
        if cam:
            rows = [r for r in rows if r['cam'] == cam]
        if q:
            needle = q.casefold()
            rows = [r for r in rows if needle in r['text'].casefold()
                    or needle in (json.dumps(r.get('data') or {}, ensure_ascii=False).casefold())]
        return rows

    def query(self, t_from=None, t_to=None, cats=None, levels=None, cam=None, q=None, limit=100, offset=0):
        """-> (rows, total): the newest first"""
        rows = self._read(t_from, t_to)
        rows = self._filter(rows, cats, levels, cam, q)
        total = len(rows)
        offset = max(0, int(offset or 0))
        limit = max(1, min(1000, int(limit or 100)))
        return rows[offset:offset + limit], total

    def counts(self, t_from=None, t_to=None):
        """how many entries of each category (for the filter buttons)"""
        out = {}
        for row in self._read(t_from, t_to):
            out[row['cat']] = out.get(row['cat'], 0) + 1
        return out

    def export_csv(self, t_from=None, t_to=None, cats=None, levels=None, cam=None, q=None, limit=20000):
        """the filtered entries as CSV (with a BOM, so Excel opens it correctly)"""
        rows = self._filter(self._read(t_from, t_to), cats, levels, cam, q)[:max(1, int(limit))]
        buf = io.StringIO()
        writer = csv.writer(buf, delimiter=';', quoting=csv.QUOTE_MINIMAL, lineterminator='\r\n')
        writer.writerow(['Время', 'Категория', 'Уровень', 'Камера', 'Текст', 'Подробности'])
        for row in rows:
            when = datetime.fromtimestamp(row['t']).strftime('%Y-%m-%d %H:%M:%S')
            writer.writerow([when, CAT_TEXT.get(row['cat'], row['cat']), LEVEL_TEXT.get(row['level'], row['level']),
                             row['cam'], row['text'],
                             json.dumps(row.get('data') or {}, ensure_ascii=False)])
        return '﻿' + buf.getvalue()

    # ---- housekeeping
    def cleanup(self, keep_days=None, max_mb=None):
        """drop the days that are too old and, if still too big, the oldest ones"""
        if keep_days is not None:
            self.keep_days = max(1, min(365, int(keep_days)))
        if max_mb is not None:
            self.max_bytes = max(1, int(max_mb)) * 1024 * 1024
        with self.lock:
            cutoff = (datetime.now().date() - timedelta(days=self.keep_days)).isoformat()
            files = self._files()
            for day, path in files:
                if day < cutoff:
                    try:
                        os.remove(path)
                    except OSError:
                        pass
            files = self._files()
            total = 0
            sizes = []
            for day, path in files:
                try:
                    size = os.path.getsize(path)
                except OSError:
                    size = 0
                total += size
                sizes.append((day, path, size))
            sizes.sort()
            while total > self.max_bytes and len(sizes) > 1:
                _, path, size = sizes.pop(0)
                try:
                    os.remove(path)
                    total -= size
                except OSError:
                    break
            return {'days': len(sizes), 'bytes': total}

    def clear(self):
        """empty the journal (the files themselves are removed)"""
        with self.lock:
            n = 0
            for _, path in self._files():
                try:
                    os.remove(path)
                    n += 1
                except OSError:
                    pass
            self._last.clear()
            return n
