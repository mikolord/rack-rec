"""Recorder contracts, with optional ffmpeg integration: python tools/recorder_test.py."""
from datetime import datetime, timedelta
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import ff
from rackrec.recorder import Recorder

fails = []


def check(name, ok):
    print(('ok   ' if ok else 'FAIL ') + name)
    if not ok:
        fails.append(name)


class Process:
    def __init__(self, stderr=b''):
        self.stderr = io.BytesIO(stderr)
        self.code = None
        self.killed = False

    def poll(self):
        return self.code

    def terminate(self):
        self.code = 0

    def kill(self):
        self.killed = True
        self.code = -9

    def wait(self, timeout=None):
        return self.code


def fixture(root, cid, day, name='12-30-00.mp4', size=2048):
    p = Path(root) / cid / day / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b'\0' * size)
    return p


def unit_tests(root):
    cameras, logs = [], []
    rec = Recorder(root, lambda: cameras, logs.append)
    check('path: относительный путь внутри root', rec.path('cam/a.mp4') == str(Path(root).resolve() / 'cam' / 'a.mp4'))
    check('path: выход и абсолютные пути запрещены', all(rec.path(p) is None for p in (
        '../x', 'cam/../../x', '/tmp/x', 'C:\\temp\\x', 'C:/temp/x', '\\\\host\\share',
        'cam\\..\\x', 'C:x', '', '.', 'a\x00b')))
    today = datetime.now().date()
    old = (today - timedelta(days=30)).isoformat()
    recent = (today - timedelta(days=2)).isoformat()
    p = fixture(root, 'cam', recent)
    fixture(root, 'cam', recent, '12-31-00.mp4', 0)
    fixture(root, 'cam', recent, '12-32-00.mp4', 1023)
    fixture(root, 'cam', recent, '99-99-99.mp4')
    fixture(root, 'cam', old)
    fixture(root, 'cam', 'not-a-day')
    seg = rec.segments('cam', recent)
    check('segments: имя, размер, start и end', len(seg) == 1 and seg[0]['size'] == 2048
          and seg[0]['file'] == f'cam/{recent}/12-30-00.mp4'
          and seg[0]['start'] == datetime.strptime(recent + ' 12:30:00', '%Y-%m-%d %H:%M:%S').timestamp()
          and seg[0]['end'] == p.stat().st_mtime)
    check('days: сортировка, пустые и неверные дни скрыты', rec.days('cam') == [old, recent]
          and rec.days('../cam') == [] and rec.segments('cam', '../x') == [])
    # the archive must not wait for the recorder: days() and segments() work without its lock
    junk = Path(root) / 'cam' / (today - timedelta(days=1)).isoformat()
    junk.mkdir(parents=True, exist_ok=True)
    (junk / 'readme.txt').write_bytes(b'x')
    check('days: папка без записей не считается днём', rec.days('cam') == [old, recent])
    held = threading.Event()
    got = []

    def hold():
        with rec.lock:
            held.set()
            time.sleep(1.5)
    t = threading.Thread(target=hold, daemon=True)
    t.start()
    held.wait(2)
    t0 = time.time()
    got.append(rec.days('cam'))
    got.append(rec.segments('cam', recent))
    check('days и segments не ждут блокировку регистратора', time.time() - t0 < 1.0 and got[0] and got[1])
    t.join(3)
    rec._free_pct = lambda: 100
    rec.cleanup()
    check('cleanup: срок хранения', not (Path(root) / 'cam' / old).exists() and p.exists())
    later = (today - timedelta(days=1)).isoformat()
    q = fixture(root, 'cam', later)
    rec._free_pct = lambda: 0 if p.exists() else 100
    rec.cleanup()
    check('cleanup: нехватка места, старые дни первыми', not p.exists() and q.exists())

    secret = uuid.uuid4().hex + '@'
    cam = dict(id='record', url='rtsp://192.0.2.7/stream', user='test', password=secret,
               record='continuous')
    cameras.append(cam)
    command = rec._command(cam)
    check('команда RTSP: copy и сегментация', command[command.index('-c:v') + 1] == 'copy'
          and command[command.index('-segment_time') + 1] == '300'
          and command[command.index('-segment_atclocktime') + 1] == '1'
          and 'movflags=+frag_keyframe+empty_moov+default_base_moof:flush_packets=1' in command and '-an' in command)
    demo = dict(id='demo', url='demo://test', record='continuous')
    check('команда demo: libx264', 'libx264' in rec._command(demo) and 'yuv420p' in rec._command(demo))
    clock = [100.0]
    processes = []

    def spawn(*args, **kwargs):
        proc = Process(('failure ' + ff.full_url(cam) + ' ' + secret).encode())
        processes.append(proc)
        return proc

    with patch('rackrec.recorder.subprocess.Popen', side_effect=spawn), \
            patch.object(ff, 'FFMPEG', 'ffmpeg'), \
            patch('rackrec.recorder.time.monotonic', side_effect=lambda: clock[0]):
        rec.sync()
        check('sync: запуск и папки двух дней', rec.status()['record']['state'] == 'recording'
              and all((Path(root) / 'record' / (today + timedelta(days=i)).isoformat()).is_dir() for i in (0, 1)))
        active = fixture(root, 'record', today.isoformat())
        check('segments: текущий end = сейчас', abs(rec.segments('record', today.isoformat())[0]['end'] - time.time()) < 2)
        rec._free_pct = lambda: 0
        rec.cleanup(keep_days=0)
        check('cleanup: текущая запись защищена', active.exists())
        processes[-1].code = 1
        rec.sync()
        check('ошибка: пароль скрыт в status и логе', secret not in json.dumps(rec.status()) + str(logs)
              and ff.full_url(cam) not in str(logs) and rec.status()['record']['state'] == 'error')
        for delay in (5, 10, 20, 40, 60, 60):
            entry = rec._entries['record']
            check(f'перезапуск: пауза {delay} с', entry['retry'] == clock[0] + delay)
            count = len(processes)
            clock[0] += delay - .1
            rec.sync()
            check('перезапуск: ожидание', len(processes) == count)
            clock[0] += .1
            rec.sync()
            processes[-1].code = 1
            rec.sync()
        check('перезапуск: счётчик', rec.status()['record']['restarts'] == 6)
        previous = processes[-1]
        cam['url'] = 'rtsp://198.51.100.8/new'
        rec.sync()
        check('sync: новый адрес запускается сразу', processes[-1] is not previous)
        previous = processes[-1]
        cam['password'] = uuid.uuid4().hex
        rec.sync()
        check('sync: смена учётных данных останавливает старый процесс', previous.poll() is not None and processes[-1] is not previous)
        cam['enabled'] = False
        rec.sync()
        check('sync: выключенная камера остановлена', processes[-1].poll() is not None and rec.status()['record']['state'] == 'off')
        cam['enabled'] = True
        rec.sync()
        cam['record'] = 'off'
        rec.sync()
        check('sync: запись off', rec.status()['record']['state'] == 'off' and processes[-1].poll() is not None)
        cam['record'] = 'continuous'
        rec.sync()
        cameras.clear()
        rec.sync()
        check('sync: удалённая камера остановлена', rec.status() == {} and processes[-1].poll() is not None)
    with patch.object(ff, 'FFMPEG', None):
        cameras.append(demo)
        rec.sync()
        check('нет ffmpeg: понятная ошибка', rec.status()['demo']['state'] == 'error')
    rec.stop_all()
    rec.sync()
    check('stop_all: sync не оживляет процессы', all(s['state'] == 'off' for s in rec.status().values()))
    with tempfile.TemporaryDirectory(prefix='recorder-outside-') as outside:
        link = Path(root) / 'escape'
        try:
            link.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            print('SKIP symlink: создание ссылок недоступно')
        else:
            check('path: ссылка за пределы root запрещена', rec.path('escape/file.mp4') is None)
            fixture(outside, 'external', old)
            rec.cleanup()
            check('cleanup: внешняя ссылка не затронута', (Path(outside) / 'external' / old).exists())

    stubborn = Process()
    stubborn.terminate = lambda: None
    original_wait = stubborn.wait

    def wait(timeout=None):
        if stubborn.poll() is None:
            raise subprocess.TimeoutExpired('test', timeout)
        return original_wait(timeout)

    stubborn.wait = wait
    with patch.object(ff, 'FFMPEG', 'ffmpeg'), \
            patch('rackrec.recorder.subprocess.Popen', return_value=stubborn):
        other = Recorder(Path(root) / 'kill-test', lambda: [demo])
        other.sync()
        other.stop_all()
        check('stop_all: kill после таймаута SIGTERM', stubborn.killed and stubborn.poll() is not None)


def integration(root):
    if not ff.available():
        print('SKIP ffmpeg/ffprobe: не установлены, запись демо не проверена')
        return
    cam = dict(id='demo', url='demo://test', record='continuous')
    rec = Recorder(root, lambda: [cam], segment_time=5)
    proc = None
    try:
        rec.start()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            with rec.lock:
                entry = rec._entries.get('demo', {})
                proc = entry.get('proc')
            if proc:
                break
            time.sleep(.05)
        time.sleep(15)
        check('ffmpeg: процесс пишет', proc is not None and proc.poll() is None)
    finally:
        rec.stop_all()
    check('ffmpeg: stop_all завершил процесс и поток', proc is not None and proc.poll() is not None and not rec._thread.is_alive())
    segments = [s for d in rec.days('demo') for s in rec.segments('demo', d)]
    check('ffmpeg: несколько сегментов', len(segments) >= 2)
    for segment in segments:
        result = subprocess.run([ff.FFPROBE, '-v', 'error', '-show_streams', '-of', 'json',
                                 rec.path(segment['file'])], capture_output=True, timeout=10)
        check('ffprobe: сегмент читается', result.returncode == 0 and
              any(s.get('codec_name') == 'h264' for s in json.loads(result.stdout or b'{}').get('streams', [])))


def audio_test(root):
    cam = dict(id='audio', url='demo://test', record='continuous')
    rec = Recorder(root, lambda: [cam], segment_time=5)
    check('audio: по умолчанию выключен', '-an' in rec._command(cam))
    cam.update(audio='aac', audio_rec=True)
    command = rec._command(cam)
    check('audio: AAC копируется, map опционален', '0:a:0?' in command and
          command[command.index('-c:a')+1] == 'copy' and '-an' not in command)
    cam['audio'] = 'pcm_alaw'
    command = rec._command(cam)
    check('audio: G.711 кодируется в AAC', command[command.index('-c:a')+1] == 'aac'
          and '64k' in command and '16000' in command)
    cam['audio_rec'] = False
    check('audio: выключенный звук не пишется', '-an' in rec._command(cam))
    with patch.object(ff, 'FFMPEG', 'ffmpeg'), patch('rackrec.recorder.subprocess.Popen', side_effect=lambda *a, **kw: Process()):
        rec.sync()
        old = rec._entries['audio']['proc']
        cam['audio'] = 'off'
        rec.sync()
        check('audio: смена настройки перезапускает процесс', old.poll() is not None and old is not rec._entries['audio']['proc'])
        rec.stop_all()
    if not ff.available():
        print('SKIP ffmpeg/ffprobe: запись AAC')
        return
    cam['audio'] = 'pcm_s16le'
    cam['audio_rec'] = True
    rec = Recorder(root, lambda: [cam], segment_time=5)
    inputs = ['-re', '-f', 'lavfi', '-i', 'testsrc2=size=160x90:rate=15[out0];sine=frequency=440:sample_rate=16000[out1]']
    try:
        with patch.object(ff, 'input_args', return_value=inputs):
            rec.sync()
        time.sleep(7)
    finally:
        rec.stop_all()
    files = [s for d in rec.days('audio') for s in rec.segments('audio', d)]
    found = False
    for s in files:
        result = subprocess.run([ff.FFPROBE, '-v', 'error', '-show_streams', '-of', 'json', rec.path(s['file'])],
                                capture_output=True, timeout=10)
        found |= any(x.get('codec_type') == 'audio' and x.get('codec_name') == 'aac'
                     for x in json.loads(result.stdout or b'{}').get('streams', []))
    check('ffprobe: звуковая дорожка AAC', found)


def stall_test(root):
    cam = dict(id='stall', url='demo://test', record='continuous')
    clock = [0.0]
    rec = Recorder(root, lambda: [cam], stall=60)
    with patch.object(ff, 'FFMPEG', 'ffmpeg'), \
            patch('rackrec.recorder.time.monotonic', side_effect=lambda: clock[0]), \
            patch('rackrec.recorder.subprocess.Popen', side_effect=lambda *a, **kw: Process()):
        rec.sync()
        proc = rec._entries['stall']['proc']
        fixture(root, 'stall', datetime.now().strftime('%Y-%m-%d'))
        clock[0] = 10
        rec.sync()
        check('stall: рост и скорость', abs(rec.status()['stall']['bytes_per_s']-204.8)<.01)
        clock[0] = 69
        rec.sync()
        check('stall: не раньше порога', proc.poll() is None)
        clock[0] = 71
        rec.sync()
        check('stall: процесс остановлен, понятная ошибка', proc.poll() is not None and
              rec.status()['stall']['error'] == 'Камера перестала присылать видео')
        clock[0] = 75
        rec.sync()
        check('stall: пауза перед перезапуском', rec.status()['stall']['state']=='error')
        clock[0] = 76
        rec.sync()
        check('stall: перезапуск', rec.status()['stall']['state']=='recording' and rec.status()['stall']['restarts']==1)
        rec.stop_all()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='recorder-test-') as root:
        unit_tests(root)
    with tempfile.TemporaryDirectory(prefix='recorder-demo-') as root:
        integration(root)
    with tempfile.TemporaryDirectory(prefix='recorder-audio-') as root:
        audio_test(root)
    with tempfile.TemporaryDirectory(prefix='recorder-stall-') as root:
        stall_test(root)
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: ' + '; '.join(fails))
    sys.exit(bool(fails))
