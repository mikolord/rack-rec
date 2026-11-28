"""Запись по событию: точный отрезок вокруг события (Surveillance Station: pre_rec_time / post_rec_time).

    python tools/eventclip_test.py
"""
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import eventclip, ff
from rackrec.recorder import Recorder

fails = []


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


class FakeEvents:
    def __init__(self, rows):
        self.rows = rows

    def query(self, **kwargs):
        return self.rows


class FakeLocks:
    def __init__(self, covered=()):
        self.covered = covered

    def covers(self, cam_id, t_from, t_to):
        return any(a <= t_to and b >= t_from for a, b in self.covered)


# ── промежутки, которые надо оставить
now = 1_700_000_000
events = FakeEvents([{'t': now-100, 'end': now-95}, {'t': now-80, 'end': now-78}])
ranges = eventclip.intervals(events, 'cam', pre=10, post=20, now=now)
check('два близких события — один отрезок', len(ranges) == 1 and ranges[0][0] == now-110 and ranges[0][1] == now-58, ranges)

events = FakeEvents([{'t': now-100, 'end': now-95}, {'t': now-10, 'end': now-9}])
ranges = eventclip.intervals(events, 'cam', pre=5, post=5, now=now)
check('далеко друг от друга — два отрезка', len(ranges) == 2, ranges)

events = FakeEvents([])
check('без событий — пусто', eventclip.intervals(events, 'cam', now=now) == [])

motion_cam = {'id': 'cam', 'record': 'motion'}
continuous_cam = {'id': 'cam', 'record': 'continuous'}
check('режим «по движению» — режем', eventclip._motion_only(motion_cam, now-60, now) is True)
check('режим «постоянно» — не режем', eventclip._motion_only(continuous_cam, now-60, now) is False)


def duration(path):
    out = subprocess.run([ff.FFPROBE, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(path)],
                         capture_output=True, text=True, timeout=60)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0


# ── настоящая нарезка (нужен ffmpeg)
if not ff.available():
    print('SKIP ffmpeg: настоящая нарезка не проверена')
else:
    with tempfile.TemporaryDirectory(prefix='rr-eventclip-') as root:
        cam = dict(id='demo', name='Демо', url='demo://test', record='continuous')
        rec = Recorder(root, lambda: [cam], segment_time=5)
        rec.start()
        time.sleep(14)
        rec.stop_all()
        segments = [s for d in rec.days('demo') for s in rec.segments('demo', d)]
        check('демо-запись создана', len(segments) >= 2, len(segments))
        if len(segments) >= 2:
            middle = segments[1]
            moment = middle['start'] + 2
            events = FakeEvents([{'t': moment, 'end': moment+1}])
            moving = dict(cam, record='motion')
            clips, deleted = eventclip.prune_events(rec, moving, events, pre=3, post=3)
            check('клип создан', len(clips) == 1, (clips, deleted))
            check('исходные куски удалены', len(deleted) >= 1, deleted)
            if clips:
                path = Path(rec.path(clips[0]))
                check('файл клипа на месте', path.is_file() and path.stat().st_size > 1024, path)
                length = duration(path)
                check('длина клипа правдоподобна', 2 <= length <= 14, length)
                check('имя клипа — время начала', path.stem.count('-') == 2, path.name)
                left = [s for d in rec.days('demo') for s in rec.segments('demo', d)]
                check('тишина убрана из архива', len(left) < len(segments), (len(left), len(segments)))

            # a pinned piece is not cut and not deleted
            pinned = [s for d in rec.days('demo') for s in rec.segments('demo', d)]
            if pinned:
                events = FakeEvents([{'t': pinned[0]['start']+2, 'end': pinned[0]['start']+3}])
                locks = FakeLocks([(pinned[0]['start'], pinned[0]['end'])])
                clips, deleted = eventclip.prune_events(rec, moving, events, pre=3, post=3, locks=locks)
                check('закреплённое не трогаем', not clips and not deleted, (clips, deleted))

print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: ' + str(fails))
sys.exit(bool(fails))
