"""Remove a single, identified, closed Viora segment. Never contact an NVR."""
from datetime import datetime
import re
import time

from . import ext


@ext.route('DELETE', r'archive/([0-9a-f]{8})/segment')
def remove_segment(h, app, match):
    cid, body = match.group(1), h.body()
    if not isinstance(body, dict) or body.get('confirm') is not True:
        return h.err(400, 'Подтверди удаление файла записи')
    if h.confirm(None, 'удаление файла из архива Viora'):
        return
    if not app.cfg.camera(cid):
        return h.err(404, 'Камера не найдена')
    name, size, end = body.get('file'), body.get('size'), body.get('end')
    if not isinstance(name, str) or not re.fullmatch(cid + r'/\d{4}-\d\d-\d\d/\d\d-\d\d-\d\d\.mp4', name):
        return h.err(400, 'Выбери файл этой камеры')
    if type(size) is not int or size < 1024 or type(end) not in (int, float) or not 0 < end < 10**11:
        return h.err(400, 'Проверь данные файла')
    try:
        start = datetime.strptime(name[9:], '%Y-%m-%d/%H-%M-%S.mp4').timestamp()
    except (ValueError, OverflowError, OSError):
        return h.err(400, 'Неверное время записи')
    rec, retention = app.recorder, app.retention
    pending = False
    with rec.lock, app.locks.lock:
        path = rec.root / name
        if rec.path(name) != str(path) or path.is_symlink() or not path.is_file():
            return h.err(404, 'Запись не найдена. Обнови архив')
        stat = path.stat()
        if stat.st_size != size or stat.st_mtime != end or end < start:
            return h.err(409, 'Файл изменился. Открой его заново')
        current = rec.status().get(cid, {}).get('state') == 'recording' and rec._latest(cid) == path
        if current or end > time.time() - 30:
            return h.err(409, 'Запись ещё не завершена. Подожди немного')
        if app.locks.covers(cid, start, end):
            return h.err(409, 'В файле есть закреплённый отрезок')
        try:
            retention.prepare_recordings(cid, [(name, start, end)])
            # A segment rollover or a concurrent filesystem repair must not
            # replace the selected file between confirmation and removal.
            final = path.lstat()
            if (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns) != (
                    final.st_dev, final.st_ino, final.st_size, final.st_mtime_ns):
                return h.err(409, 'Файл изменился. Открой его заново')
            path.unlink()
        except OSError:
            return h.err(503, 'Не удалось удалить запись. Проверь доступ к архиву')
        try:
            retention.recordings_removed(cid, [(start, end)])
        except (OSError, ValueError):
            pending = True  # A durable intent is retried by the regular sweep.
    return h.send(200, {'ok': True, 'cleanupPending': pending})
