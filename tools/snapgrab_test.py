"""JPEG snapshots of completed and growing fragmented MP4s on a temporary filesystem."""
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import ff, snapgrab
from rackrec.recorder import Recorder
from rackrec.server import App


def check(label, ok):
    print(('ok   ' if ok else 'FAIL ') + label)
    if not ok:
        raise AssertionError(label)


def fixture(root):
    rec = Recorder(root, lambda: [])
    t = int(time.time()) - 30
    dt = datetime.fromtimestamp(t)
    path = Path(rec.path(f'cam/{dt:%Y-%m-%d}/{dt:%H-%M-%S}.mp4'))
    path.parent.mkdir(parents=True)
    path.write_bytes(b'x' * 2048)
    os.utime(path, (t + 20, t + 20))
    return rec, path, t


def unit(root):
    rec, path, t = fixture(root)
    jpg = b'\xff\xd8jpeg'
    ok = SimpleNamespace(returncode=0, stdout=jpg)
    with patch.object(ff, 'FFMPEG', 'ffmpeg'), patch.object(ff, 'FFPROBE', 'ffprobe'), \
            patch.object(subprocess, 'run', return_value=ok) as run:
        data = snapgrab.latest(rec, 'cam')
        cmd = run.call_args.args[0]
        check('latest: локальный файл', data == jpg and '-sseof' in cmd and cmd[cmd.index('-i') + 1] == str(path))
        data = snapgrab.at(rec, 'cam', t + 2)
        cmd = run.call_args.args[0]
        check('at: точный сегмент и смещение', data == jpg and cmd[cmd.index('-ss') + 1] == '2.0')
        check('разрыв: None', snapgrab.at(rec, 'cam', t + 25) is None)
        check('нет камеры/выход из root', snapgrab.latest(rec, '../bad') is None)
        check('старый фрагмент не заменяет свежий кадр', snapgrab.latest(rec, 'cam', max_age=3) is None)
        with patch('rackrec.snapgrab.time.time', return_value=t + 1):
            check('слишком свежий: None', snapgrab.latest(rec, 'cam') is None)
        check('границы ширины и времени', snapgrab.latest(rec, 'cam', 0) is None
              and snapgrab.at(rec, 'cam', float('nan')) is None and run.call_count == 2)
        run.side_effect = [SimpleNamespace(returncode=0, stdout=b''), SimpleNamespace(returncode=0, stdout=b'6.0'), ok]
        data = snapgrab.latest(rec, 'cam')
        cmd = run.call_args.args[0]
        check('запасная перемотка считается по видео, а не по часам',
              data == jpg and cmd[cmd.index('-ss') + 1] == '4.0')
        run.side_effect = subprocess.TimeoutExpired('ffmpeg', 10)
        check('таймаут декодера не мешает событию', snapgrab.latest(rec, 'cam') is None)

    app = App.__new__(App)
    app.recorder = rec
    app.snapdir = root
    app.snap_locks = {}
    app.snap_sem = threading.BoundedSemaphore(2)
    app.live = SimpleNamespace(running=lambda cid: True)
    app.status = {}
    cam = dict(id='cam', url='demo://test', record='continuous')
    cache = Path(root) / 'cam.jpg'
    cache.write_bytes(b'old')
    os.utime(cache, (t, t))
    with patch.object(snapgrab, 'latest', return_value=jpg) as local, patch.object(ff, 'snapshot', return_value=b'direct') as direct:
        check('обычное превью использует кэш', app.snapshot(cam, preview=True) == b'old')
        check('событие берёт свежий кадр записи без RTSP', app.snapshot(cam) == jpg
              and local.call_count == 1 and not direct.called)
        os.utime(cache, (t, t))
        local.return_value = None
        check('если сегмент ещё пуст, доступен снимок камеры', app.snapshot(cam) == b'direct' and direct.call_count == 1)


def integration(root):
    rec, path, t = fixture(root)
    # Use the same inner muxer options as the recorder, with a deliberately low
    # bitrate. The filename predates the media, as it can after a delayed start.
    camera = dict(id='cam', url='demo://test')
    command = rec._command(camera)
    options = command[command.index('-segment_format_options') + 1]
    cmd = [ff.FFMPEG, '-v', 'error', '-y', '-re', '-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=10',
           '-t', '18', '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '10', '-f', 'segment',
           '-segment_time', '60', '-strftime', '1', '-segment_format', 'mp4', '-segment_format_options', options,
           str(path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 12
        growing = None
        while time.monotonic() < deadline and proc.poll() is None:
            time.sleep(.25)
            if path.stat().st_size > 8192 and path.read_bytes().count(b'moof') >= 3:
                growing = snapgrab.latest(rec, 'cam', 320, max_age=3)
                if growing:
                    break
        check('растущий MP4 даёт JPEG', proc.poll() is None and bool(growing))
        size = path.stat().st_size
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline and path.stat().st_size <= size:
            time.sleep(.1)
        check('запись после снимка продолжается', proc.poll() is None and path.stat().st_size > size)
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=5)
    data = snapgrab.at(rec, 'cam', t + 1, 320)
    check('готовый сегмент: JPEG', bool(data))
    for image in (growing, data):
        result = subprocess.run([ff.FFPROBE, '-v', 'error', '-show_streams', '-of', 'json', 'pipe:0'],
                                input=image, capture_output=True, check=True, timeout=10)
        stream = json.loads(result.stdout)['streams'][0]
        check('JPEG декодируется в нужном размере', stream['codec_name'] == 'mjpeg' and stream['width'] == 320)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as root:
        unit(root)
    if ff.available():
        with tempfile.TemporaryDirectory() as root:
            integration(root)
    else:
        print('SKIP ffmpeg/ffprobe: готовый и растущий сегменты')
    print('ВСЁ OK')
