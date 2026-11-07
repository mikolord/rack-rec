"""Storage forecast using sparse archive fixtures."""
from datetime import datetime
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec.recorder import Recorder
from rackrec import storage

fails = []
def check(name, ok):
    print(('ok   ' if ok else 'FAIL ') + name)
    if not ok: fails.append(name)

def main(root):
    now = time.time()
    start = datetime.fromtimestamp(now-600).replace(microsecond=0)
    p = Path(root)/'cam'/start.strftime('%Y-%m-%d')/(start.strftime('%H-%M-%S')+'.mp4')
    p.parent.mkdir(parents=True)
    with p.open('wb') as f: f.truncate(600000)
    os.utime(p, (start.timestamp()+600, start.timestamp()+600))
    (Path(root)/'empty').mkdir()
    rec = Recorder(root, lambda: [])
    u = storage.usage(rec)
    check('размеры и пустая камера', u['total'] == 600000 and u['cams']['empty']['first'] is None)
    check('битрейт', abs(u['cams']['cam']['bitrate']-8000) < 1 and u['cams']['cam']['days'] == 1)
    with patch('rackrec.storage.shutil.disk_usage', return_value=SimpleNamespace(total=10**9, free=2*10**8)):
        f = storage.forecast(rec)
        check('прогноз по диску с резервом', f['limited_by'] == 'disk' and abs(f['daily']-86400000)<1
              and abs(f['days_fit']-(100600000/86400000))<.01)
        check('ограничение сроком', storage.forecast(rec, keep_days=1)['limited_by'] == 'days')
    with tempfile.TemporaryDirectory() as empty:
        check('нет записи: прогноза нет', storage.forecast(Recorder(empty, lambda: []))['days_fit'] is None)

if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as root: main(root)
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails))
    sys.exit(bool(fails))
