"""Background timelapse job with fake encoder and optional lavfi."""
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec import ff
from rackrec.recorder import Recorder
from rackrec.timelapse import Timelapse
fails=[]
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
def wait(job,jid):
    end=time.monotonic()+40
    while time.monotonic()<end:
        state=job.status(jid)
        if state['state']!='work':return state
        time.sleep(.05)
    return job.status(jid)
def main(root):
    rec=Recorder(Path(root)/'archive',lambda:[]);day='2026-11-07';segments=[]
    for i in range(2):
        rel=f'cam/{day}/12-00-0{i}.mp4';p=Path(rec.path(rel));p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'x'*2048)
        segments.append(dict(start=i*2,end=i*2+2,file=rel,size=2048))
    rec.segments=lambda cid,d:segments
    job=Timelapse(rec,Path(root)/'out')
    def fake(command,**kwargs):
        if command[-1].endswith('.jpg'):
            n=int(command[command.index('-start_number')+1]);Path(command[-1].replace('%08d',f'{n:08d}')).write_bytes(b'jpeg')
        else:Path(command[-1]).write_bytes(b'mp4')
    with patch.object(ff,'FFMPEG','ffmpeg'),patch('rackrec.timelapse.subprocess.run',side_effect=fake):
        jid=job.start('cam',day,every=1,fps=5);state=wait(job,jid)
    check('фоновое задание и прогресс',state['state']=='done' and state['progress']==1 and Path(job.path(state['file'])).read_bytes()==b'mp4')
    check('path: защита',job.path('../x') is None and job.path('/tmp/x') is None)
    with patch.object(ff,'FFMPEG',None):
        jid=job.start('cam',day);state=wait(job,jid)
    check('ошибка: без секретов',state['state']=='error' and state['file'] is None)
    if not ff.available():print('SKIP ffmpeg/ffprobe: таймлапс');return
    for s in segments:
        subprocess.run([ff.FFMPEG,'-v','error','-y','-f','lavfi','-i','testsrc2=size=160x90:rate=10','-t','2',
                        '-c:v','libx264','-preset','ultrafast','-g','10',rec.path(s['file'])],capture_output=True,check=True,timeout=20)
    jid=job.start('cam',day,every=1,fps=5);state=wait(job,jid)
    check('lavfi: готово',state['state']=='done')
    if state['file']:
        result=subprocess.run([ff.FFPROBE,'-v','error','-show_streams','-of','json',job.path(state['file'])],capture_output=True,check=True,timeout=10)
        check('ffprobe: H264',json.loads(result.stdout)['streams'][0]['codec_name']=='h264')
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as root:main(root)
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
