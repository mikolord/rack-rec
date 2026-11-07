"""Archive planning and optional ffmpeg clip export."""
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import archive, ff
from rackrec.recorder import Recorder

fails = []


def check(name, ok):
    print(('ok   ' if ok else 'FAIL ') + name)
    if not ok:
        fails.append(name)


def raises(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


def main(root):
    s = [dict(start=a, end=b, file=f'{i}.mp4', size=2048)
         for i, (a, b) in enumerate(((0, 10), (12, 20), (30, 40)))]
    check('timeline: склейка и разрыв', archive.timeline(s, 0, 50) == [dict(start=0, end=20), dict(start=30, end=40)])
    check('timeline: границы суток', archive.timeline(s, 5, 35) == [dict(start=5, end=20), dict(start=30, end=35)])
    check('timeline: пусто', archive.timeline([], 0, 100) == [])
    check('find: попадание', archive.find(s, 4) == (s[0], 4))
    check('find: разрыв', archive.find(s, 10) == (s[1], 0))
    check('find: после последнего', archive.find(s, 40) == (None, 0))
    check('plan: через границу', archive.plan_clip(s, 5, 16) == [('0.mp4', 5, 10), ('1.mp4', 0, 4)])
    check('plan: ошибки', all(raises(lambda a=a, b=b: archive.plan_clip(s, a, b))
          for a, b in ((5, 5), (0, 4000), (50, 60), (float('nan'), 10))))
    overlap = s + [dict(start=8, end=15, file='overlap.mp4')]
    check('plan: перекрытие без дублирования', sum(b-a for _, a, b in archive.plan_clip(overlap, 0, 20)) == 20)
    rec = Recorder(root, lambda: [])
    p = Path(root) / "quote's.mp4"
    p.write_bytes(b'x')
    listing = archive._concat_text(rec, [(p.name, 0, 1)])
    check('concat: кавычки экранированы', "quote'\\''s.mp4" in listing and 'inpoint 0.000000' in listing)
    check('concat: выход из root запрещён', raises(lambda: archive._concat_text(rec, [('../bad.mp4', 0, 1)])))
    if not ff.available():
        print('SKIP ffmpeg/ffprobe: экспорт отрезка')
        return
    base = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
    day = base.strftime('%Y-%m-%d')
    folder = Path(root) / 'demo' / day
    folder.mkdir(parents=True)
    segments = []
    for i in range(3):
        path = folder / f'12-00-{i * 4:02d}.mp4'
        subprocess.run([ff.FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i',
                        'testsrc2=size=160x90:rate=10', '-t', '4', '-c:v', 'libx264',
                        '-preset', 'ultrafast', '-g', '10', '-pix_fmt', 'yuv420p', str(path)],
                       check=True, capture_output=True, timeout=20)
        segments.append(dict(start=base.timestamp()+i*4, end=base.timestamp()+(i+1)*4,
                             file=f'demo/{day}/{path.name}', size=path.stat().st_size))
    rec.segments = lambda cid, date: segments if date == day else []
    out = Path(root) / 'out.mp4'
    size = archive.export_clip(rec, 'demo', base.timestamp()+2, base.timestamp()+10, out)
    probe = subprocess.run([ff.FFPROBE, '-v', 'error', '-show_format', '-of', 'json', str(out)],
                           check=True, capture_output=True, timeout=10)
    duration = float(json.loads(probe.stdout)['format']['duration'])
    check('export: размер и длительность через 3 сегмента', size == out.stat().st_size and abs(duration - 8) <= 1.5)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='archive-test-') as root:
        main(root)
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: ' + '; '.join(fails))
    sys.exit(bool(fails))
