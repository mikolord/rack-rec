"""Thumbnail keys, cache, strip and optional JPEG extraction."""
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec import ff
from rackrec.recorder import Recorder
from rackrec.thumbs import Thumbs
fails=[]
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
def main(root):
    rec=Recorder(Path(root)/'archive',lambda:[])
    t=datetime(2026,11,7,12).timestamp();day='2026-11-07'
    s={'start':t,'end':t+1300,'file':f'cam/{day}/12-00-00.mp4','size':2048}
    rec.segments=lambda cid,d:[s] if d==day else []
    thumbs=Thumbs(rec,Path(root)/'cache',160)
    points=thumbs.strip('cam',day)
    check('strip: шаг и ключи', [p['t'] for p in points]==[t,t+600,t+1200])
    key=thumbs._key('../../cam',t)
    check('ключи: минута и безопасный путь', thumbs._key('cam',t)==thumbs._key('cam',t+30)
          and thumbs.path(key) is not None and thumbs.path('../x.jpg') is None and thumbs.path('/tmp/x') is None)
    cached=Path(thumbs.path(thumbs._key('cam',t)));cached.write_bytes(b'\xff\xd8cached')
    with patch('rackrec.thumbs.subprocess.run',side_effect=AssertionError('cache miss')):
        check('кэш без ffmpeg',thumbs.at('cam',t)==b'\xff\xd8cached')
    thumbs.cleanup(max_bytes=0)
    check('cleanup: лимит кэша',not cached.exists())
    if not ff.available():print('SKIP ffmpeg/ffprobe: JPEG');return
    source=Path(rec.path(s['file']));source.parent.mkdir(parents=True,exist_ok=True)
    subprocess.run([ff.FFMPEG,'-v','error','-y','-f','lavfi','-i','testsrc2=size=320x180:rate=10',
                    '-t','3','-c:v','libx264','-preset','ultrafast',str(source)],check=True,capture_output=True,timeout=20)
    data=thumbs.at('cam',t+1)
    check('at: JPEG',bool(data and data.startswith(b'\xff\xd8')))
    if data:
        result=subprocess.run([ff.FFPROBE,'-v','error','-show_streams','-of','json','pipe:0'],input=data,capture_output=True,check=True,timeout=10)
        check('JPEG: заданная ширина',json.loads(result.stdout)['streams'][0]['width']==160)
        with patch('rackrec.thumbs.subprocess.run',side_effect=AssertionError('cache miss')):
            check('второй вызов из кэша',thumbs.at('cam',t+1)==data)
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as root:main(root)
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
