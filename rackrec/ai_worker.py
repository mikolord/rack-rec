"""Viora side of the optional local Frigate-model worker (stdlib and FFmpeg only)."""
import json
from pathlib import Path
import socket
import subprocess

from . import ff

SIZE = 300 * 300 * 3


def path(app):
    return Path(app.cfg.folder) / 'ai-worker' / 'infer.sock'


def installed(app):
    try:
        p = path(app)
        return hasattr(socket, 'AF_UNIX') and not p.parent.is_symlink() and not p.is_symlink() and p.is_socket()
    except OSError:
        return False


def request(app, cmd, payload=b''):
    if not installed(app):
        raise ValueError('Локальный модуль OpenVINO недоступен')
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(35 if cmd != b'P' else 3)
            sock.connect(str(path(app)))
            sock.sendall(cmd + payload)
            with sock.makefile('rb') as stream:
                raw = stream.readline(2049)
                if len(raw) > 2048 or not raw.endswith(b'\n'):
                    raise ValueError()
                response = json.loads(raw)
                if not isinstance(response, dict) or response.get('error'):
                    raise ValueError()
                return response
    except (OSError, ValueError, RecursionError):
        raise ValueError('Модуль OpenVINO не ответил. Проверьте его состояние и повторите тест') from None


def ready(app):
    if request(app, b'P') != {'ready': True, 'protocol': 1}:
        raise ValueError('Обновите локальный модуль OpenVINO')


def check(app, count):
    r = request(app, b'B')
    med, slow = r.get('medianMs'), r.get('p95Ms')
    if not (type(med) in (float, int) and type(slow) in (float, int) and 0.01 <= med <= slow <= 30000 and r.get('samples') == 16):
        raise ValueError('Модуль не вернул результат замера')
    # One actively changing region per frame, five frames/s, 20% detector reserve.
    channels = int(800 / slow / 5)
    grade = ('Запаса на постоянный анализ может не хватить. Используйте анализ снимков движения'
             if count > channels else 'Для указанного числа камер у детектора есть запас')
    return dict(medianMs=med, p95Ms=slow, samples=16, estimated=channels, grade=grade)


def detect(app, jpeg):
    if not ff.FFMPEG or not isinstance(jpeg, bytes) or len(jpeg) > 5_000_000 or not jpeg.startswith(b'\xff\xd8'):
        raise ValueError('Не удалось получить снимок движения')
    try:
        frame = subprocess.run([ff.FFMPEG, '-v', 'error', '-nostdin', '-threads', '1',
                                '-f', 'mjpeg', '-i', 'pipe:0', '-frames:v', '1', '-vf', 'scale=300:300',
                                '-threads', '1', '-pix_fmt', 'bgr24', '-f', 'rawvideo', 'pipe:1'],
                               input=jpeg, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=6).stdout
        if len(frame) != SIZE:
            raise ValueError()
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ValueError('Не удалось подготовить снимок для OpenVINO') from None
    scores = request(app, b'F', frame).get('scores')
    if not isinstance(scores, dict):
        raise ValueError('Нет ответа детектора OpenVINO')
    return {k: v for k, v in scores.items() if type(v) in (float, int) and 0 < v <= 1}
