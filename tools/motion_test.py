"""Synthetic motion state machine and optional live lavfi test."""
import io
import json
from pathlib import Path
import sys
import threading
import time
from unittest.mock import patch
from types import SimpleNamespace
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import ff
from rackrec.motion import FrameDetector, MotionWatch, score

fails = []


def check(name, ok):
    print(('ok   ' if ok else 'FAIL ') + name)
    if not ok:
        fails.append(name)


def main():
    base = bytes([50]*100)
    spot = bytes([100]*25 + [50]*75)
    light = bytes([80]*100)
    check('score: без изменений', score(base, base) == 0)
    check('score: пятно', score(base, spot) == .25)
    check('score: граница яркости', score(bytes([0, 0]), bytes([18, 19])) == .5)
    detector = FrameDetector(10, 10, sens=10)
    detector.feed(base, 0)
    level, event = detector.feed(light, .5)
    check('освещение: равномерный сдвиг не движение', level == 0 and event is None)
    masked = FrameDetector(10, 10, mask=[[0, 0, 1, .3]])
    masked.feed(base, 0)
    check('маска исключает пятно', masked.feed(spot, .5)[0] == 0)
    all_masked = FrameDetector(10, 10, mask=[[0, 0, 1, 1]])
    all_masked.feed(base, 0)
    check('маска всего кадра', all_masked.feed(spot, .5) == (0, None))
    detector = FrameDetector(10, 10, sens=5)
    detector.feed(base, 0)
    first = detector.feed(spot, .5)
    second = detector.feed(base, 1)
    check('начало: два кадра подряд', first[1] is None and second[1] == 'start')
    check('конец: ждёт тишину', detector.feed(base, 5.9)[1] is None)
    check('конец: 5 секунд тишины', detector.feed(base, 6)[1] == 'end')
    check('конец: без повторов', detector.feed(base, 7)[1] is None)
    detector = FrameDetector(10, 10)
    detector.feed(base, 0)
    detector.feed(spot, 1)
    detector.feed(spot, 2)
    check('одиночный всплеск не событие', detector.feed(base, 3)[1] is None)
    check('шкала чувствительности', abs(FrameDetector(sens=1).fraction-.20) < .001
          and abs(FrameDetector(sens=10).fraction-.02) < .001)
    secret = uuid.uuid4().hex
    cam = dict(id='cam', url='rtsp://192.0.2.1/main', sub='rtsp://192.0.2.1/sub',
               user='test', password=secret, motion={'sens': 5})
    logs = []
    watch = MotionWatch(lambda: [cam], lambda *args: None, log=logs.append)
    cmd = watch._command(cam)
    check('лёгкий поток и серые кадры', cmd[cmd.index('-i')+1].endswith('/sub')
          and 'fps=2,scale=96:54,format=gray' in cmd)
    with patch.object(ff, 'FFMPEG', 'ffmpeg'), \
            patch('rackrec.motion.subprocess.Popen', side_effect=OSError('error '+secret)):
        watch.sync()
        entry = watch._entries['cam']
        check('ошибка: пароль скрыт, пауза 5 с', secret not in json.dumps(watch.status()) + str(logs)
              and watch.status()['cam']['state'] == 'error' and entry['delay'] == 10)
        cam['enabled'] = False
        watch.sync()
        check('выключенная камера: off', watch.status()['cam']['state'] == 'off')
    watch.stop_all()
    phases = []
    cam['enabled'] = True
    simulated = MotionWatch(lambda: [cam], lambda cid, phase, info: phases.append(phase),
                            log=logs.append, w=10, h=10)

    def fake_proc(*args, **kwargs):
        return SimpleNamespace(stdout=io.BytesIO(base+spot+base), stderr=io.BytesIO(secret.encode()),
                               poll=lambda: 1, wait=lambda timeout=None: 1)

    with patch.object(ff, 'FFMPEG', 'ffmpeg'), patch('rackrec.motion.subprocess.Popen', side_effect=fake_proc):
        simulated.sync()
        simulated._entries['cam']['worker'].join(3)
        check('stdout: кадры дают start/end, EOF — error', phases == ['start', 'end']
              and simulated.status()['cam']['state'] == 'error')
        check('stderr: пароль скрыт', secret not in str(simulated.status()) + str(logs))
    simulated.stop_all()
    if not ff.available():
        print('SKIP ffmpeg/ffprobe: движение демо')
        return
    ready = threading.Event()
    events = []

    def callback(cid, phase, info):
        events.append((cid, phase, info))
        if phase == 'start':
            ready.set()

    demo = dict(id='demo', url='demo://test', motion={'sens': 10})
    watch = MotionWatch(lambda: [demo], callback)
    try:
        watch.start()
        check('ffmpeg: demo даёт start', ready.wait(15))
        with watch.lock:
            proc = watch._entries['demo'].get('proc')
    finally:
        watch.stop_all()
    check('ffmpeg: остановка процесса', proc is not None and proc.poll() is not None)
    check('ffmpeg: end при остановке', any(phase == 'end' for _, phase, _ in events))


if __name__ == '__main__':
    main()
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: ' + '; '.join(fails))
    sys.exit(bool(fails))
