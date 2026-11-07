"""Archive timeline, seek planning and stream-copy clip export."""
from datetime import datetime, timedelta
import math
import os
from pathlib import Path
import subprocess
import tempfile

from . import ff


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError('Неверное время') from None
    if not math.isfinite(number):
        raise ValueError('Неверное время')
    return number


def _ordered(segments):
    result = []
    for segment in segments:
        try:
            start, end = _number(segment['start']), _number(segment['end'])
            if end > start:
                result.append((start, end, segment))
        except (ValueError, KeyError, TypeError):
            continue
    return sorted(result, key=lambda row: (row[0], row[1]))


def timeline(segments, day_start, day_end, gap=3):
    left, right, gap = _number(day_start), _number(day_end), max(0, _number(gap))
    result = []
    for start, end, _ in _ordered(segments):
        start, end = max(left, start), min(right, end)
        if start >= end:
            continue
        if result and start <= result[-1]['end'] + gap:
            result[-1]['end'] = max(result[-1]['end'], end)
        else:
            result.append(dict(start=start, end=end))
    return result


def find(segments, t):
    t = _number(t)
    for start, end, segment in _ordered(segments):
        if start <= t < end:
            return segment, t - start
        if start > t:
            return segment, 0
    return None, 0


def plan_clip(segments, t_from, t_to, max_len=3600):
    left, right = _number(t_from), _number(t_to)
    if right <= left:
        raise ValueError('Выбери непустой отрезок')
    if right - left > _number(max_len):
        raise ValueError('Отрезок слишком длинный')
    result, cursor = [], left
    for start, end, segment in _ordered(segments):
        a, b = max(cursor, start), min(right, end)
        if a < b:
            result.append((segment['file'], a - start, b - start))
            cursor = b
    if not result:
        raise ValueError('В выбранном отрезке нет записи')
    return result


def _concat_text(recorder, plan):
    lines = ['ffconcat version 1.0']
    for rel, inpoint, outpoint in plan:
        resolved = recorder.path(rel)
        if resolved is None or not Path(resolved).is_file():
            raise ValueError('Файл записи недоступен')
        path = Path(resolved).as_posix()
        if any(c in path for c in '\r\n\x00'):
            raise ValueError('Неверное имя файла записи')
        quoted = path.replace("'", "'\\''")
        lines.extend((f"file '{quoted}'", f'inpoint {inpoint:.6f}', f'outpoint {outpoint:.6f}',
                      f'duration {outpoint - inpoint:.6f}'))
    return '\n'.join(lines) + '\n'


def export_clip(recorder, cam_id, t_from, t_to, out_path, timeout=300):
    left, right = _number(t_from), _number(t_to)
    # Validate before walking days, including excessively large timestamp ranges.
    if right <= left or right - left > 3600:
        plan_clip([], left, right)
    try:
        day = datetime.fromtimestamp(left).date()
        last = datetime.fromtimestamp(right).date()
    except (OSError, OverflowError, ValueError):
        raise ValueError('Неверное время') from None
    segments = []
    while day <= last:
        segments.extend(recorder.segments(cam_id, day.isoformat()))
        day += timedelta(days=1)
    plan = plan_clip(segments, left, right)
    listing = _concat_text(recorder, plan)
    if not ff.FFMPEG:
        raise ValueError('В системе нет ffmpeg')
    output = Path(out_path).resolve()
    if any(Path(recorder.path(rel)).resolve() == output for rel, _, _ in plan):
        raise ValueError('Нельзя перезаписать исходную запись')
    temporary = None
    try:
        with tempfile.TemporaryDirectory(prefix='rackrec-clip-') as folder:
            concat = Path(folder) / 'input.ffconcat'
            concat.write_text(listing, encoding='utf-8')
            fd, temporary = tempfile.mkstemp(prefix='.clip-', suffix='.mp4', dir=output.parent)
            os.close(fd)
            subprocess.run([ff.FFMPEG, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                            '-f', 'concat', '-safe', '0', '-protocol_whitelist', 'file', '-i', str(concat),
                            '-map', '0:v:0', '-an', '-c', 'copy', '-t',
                            str(sum(b - a for _, a, b in plan)), '-movflags', '+faststart', temporary],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE, check=True, timeout=timeout)
            size = Path(temporary).stat().st_size
            if not size:
                raise ValueError('Не удалось создать отрезок')
            os.replace(temporary, output)
            return size
    except subprocess.TimeoutExpired:
        raise ValueError('Вырезка заняла слишком много времени') from None
    except (OSError, subprocess.CalledProcessError):
        raise ValueError('Не удалось вырезать запись: проверь файлы архива') from None
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)
