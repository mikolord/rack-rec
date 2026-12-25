"""JPEG extraction from local archive files only, never from a camera URL."""
from datetime import datetime
import math
from pathlib import Path
import subprocess
import threading
import time

from . import archive, ff

_decoders = threading.BoundedSemaphore(2)


def _frame(source, width, seek):
    cmd = [ff.FFMPEG, '-v', 'error', '-nostdin'] + seek + [
        '-i', source, '-an', '-frames:v', '1', '-vf', f'scale={width}:-2',
        '-c:v', 'mjpeg', '-f', 'image2pipe', 'pipe:1']
    result = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    if result.returncode == 0 and result.stdout.startswith(b'\xff\xd8'):
        return result.stdout
    return None


def _grab(recorder, segment, width, offset=None):
    if not ff.FFMPEG or type(width) is not int or not 16 <= width <= 1920:
        return None
    source = recorder.path(segment['file'])
    if source is None or not Path(source).is_file():
        return None
    with _decoders:
        if offset is not None:
            return _frame(source, width, ['-ss', str(offset)])
        data = _frame(source, width, ['-sseof', '-0.5'])
        if data or not ff.FFPROBE:
            return data
        # The filename can predate the first packet. Seek by media duration, never wall time.
        result = subprocess.run([ff.FFPROBE, '-v', 'error', '-select_streams', 'v:0',
                                 '-show_entries', 'stream=duration', '-of', 'csv=p=0', source],
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=5)
        if result.returncode:
            return None
        duration = float(result.stdout.strip())
        if not math.isfinite(duration) or duration <= 0:
            return None
        return _frame(source, width, ['-ss', str(max(0.0, duration - 2))])


def latest(recorder, cam_id, width=640, max_age=None):
    try:
        segment = recorder.latest_segment(cam_id)
        now = time.time()
        if not segment or segment['size'] < 1024 or now - segment['start'] < 3:
            return None
        if max_age is not None and not 0 <= now - segment['end'] <= max_age:
            return None
        return _grab(recorder, segment, width)
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return None


def at(recorder, cam_id, t, width=640):
    try:
        t = float(t)
        if not math.isfinite(t):
            return None
        day = datetime.fromtimestamp(t).strftime('%Y-%m-%d')
        segment, offset = archive.find(recorder.segments(cam_id, day), t)
        if segment is None or segment['start'] > t:
            return None
        return _grab(recorder, segment, width, offset)
    except (OSError, ValueError, TypeError, OverflowError, subprocess.SubprocessError):
        return None
