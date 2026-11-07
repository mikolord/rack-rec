"""Snapshots from local files, including optional growing fragmented MP4."""
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec import snapgrab,ff
from rackrec.recorder import Recorder
fails=[]
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
def main(root):
    rec=Recorder(root,lambda:[]);dt=datetime.now().replace(microsecond=0);t=dt.timestamp()-30;dt=datetime.fromtimestamp(t)
    rel=f'cam/{dt:%Y-%m-%d}/{dt:%H-%M-%S}.mp4';p=Path(rec.path(rel));p.parent.mkdir(parents=True);p.write_bytes(b'x'*2048)
    os.utime(p,(t+20,t+20))
    calls=[]
    def fake(cmd,**kw):calls.append(cmd);return SimpleNamespace(returncode=0,stdout=b'\xff\xd8jpeg')
    with patch.object(ff,'FFMPEG','ffmpeg'),patch('rackrec.snapgrab.subprocess.run',side_effect=fake):
        check('latest: локальный файл',snapgrab.latest(rec,'cam')==b'\xff\xd8jpeg' and '-sseof' in calls[-1] and calls[-1][calls[-1].index('-i')+1]==str(p))
        check('at: точный сегмент и смещение',snapgrab.at(rec,'cam',t+2)==b'\xff\xd8jpeg' and calls[-1][calls[-1].index('-ss')+1]=='2.0')
        check('разрыв: None',snapgrab.at(rec,'cam',t+25) is None)
        check('нет камеры/выход из root',snapgrab.latest(rec,'../bad') is None)
        with patch('rackrec.snapgrab.time.time',return_value=t+1):check('слишком свежий: None',snapgrab.latest(rec,'cam') is None)
    if not ff.available():print('SKIP ffmpeg/ffprobe: готовый и растущий сегменты');return
    cmd=[ff.FFMPEG,'-v','error','-y','-re','-f','lavfi','-i','testsrc2=size=320x180:rate=10','-t','12',
         '-c:v','libx264','-preset','ultrafast','-g','10','-movflags','+frag_keyframe+empty_moov+default_base_moof',str(p)]
    proc=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        time.sleep(6)
        growing=snapgrab.latest(rec,'cam',320)
        check('растущий MP4 даёт JPEG',proc.poll() is None and growing is not None)
    finally:
        if proc.poll() is None:proc.terminate()
        proc.wait(timeout=5)
    data=snapgrab.at(rec,'cam',t+1,320)
    check('готовый сегмент: JPEG',bool(data))
    if data:
        result=subprocess.run([ff.FFPROBE,'-v','error','-show_streams','-of','json','pipe:0'],input=data,capture_output=True,check=True,timeout=10)
        check('ширина JPEG',json.loads(result.stdout)['streams'][0]['width']==320)
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as root:main(root)
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
