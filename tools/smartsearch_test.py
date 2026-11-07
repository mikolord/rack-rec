"""Motion ROI search with synthetic raw frames and optional moving-square lavfi."""
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import threading
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec import ff
from rackrec.recorder import Recorder
from rackrec.smartsearch import SmartSearch
fails=[]
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
def wait(search,jid):
    end=time.monotonic()+30
    while time.monotonic()<end:
        state=search.status(jid)
        if state['state']!='work':return state
        time.sleep(.02)
    return search.status(jid)
def main(root):
    rec=Recorder(root,lambda:[]);p=Path(root)/'sample.mp4';p.write_bytes(b'x'*2048)
    rec.segments=lambda cid,day:[dict(start=1000,end=1010,file='sample.mp4',size=2048)]
    base=bytes([40]*(96*54));spot=bytearray(base)
    for y in range(10,30):
        for x in range(10,30):spot[y*96+x]=180
    frames=base+bytes(spot)+base+bytes(spot)+base*16
    def proc(*args,**kwargs):
        return SimpleNamespace(stdout=io.BytesIO(frames),poll=lambda:0,wait=lambda timeout=None:0)
    search=SmartSearch(rec)
    with patch.object(ff,'FFMPEG','ffmpeg'),patch('rackrec.smartsearch.subprocess.Popen',side_effect=proc):
        inside=wait(search,search.start('cam',1000,1010,[0,0,.5,1],10))
        outside=wait(search,search.start('other',1000,1010,[.5,0,.5,1],10))
    check('область движения найдена',inside['state']=='done' and len(inside['hits'])==1 and inside['hits'][0]['score']>0)
    check('вне области тихо',outside['state']=='done' and outside['hits']==[])
    check('прогресс и границы',inside['progress']==1 and 1000<=inside['hits'][0]['start']<inside['hits'][0]['end']<=1010)
    for a,b,region in ((0,21601,None),(2,1,None),(0,1,[.9,0,.5,1])):
        try:search.start('cam',a,b,region);ok=False
        except ValueError:ok=True
        check('недопустимый запрос отклонён',ok)
    with patch.object(ff,'FFMPEG',None):state=wait(search,search.start('noff',1000,1010))
    check('нет ffmpeg: error',state['state']=='error')
    entered=threading.Event();stopped=threading.Event()
    class Blocking:
        def read(self,n):entered.set();stopped.wait(3);return b''
        def close(self):pass
    class Process:
        stdout=Blocking()
        def poll(self):return 0 if stopped.is_set() else None
        def terminate(self):stopped.set()
        def kill(self):stopped.set()
        def wait(self,timeout=None):return 0
    with patch.object(ff,'FFMPEG','ffmpeg'),patch('rackrec.smartsearch.subprocess.Popen',return_value=Process()):
        jid=search.start('cancel',1000,1010);entered.wait(2)
        try:search.start('cancel',1000,1010);ok=False
        except ValueError:ok=True
        check('одно задание на камеру',ok)
        search.cancel(jid);state=wait(search,jid)
        check('cancel останавливает декодер',stopped.is_set() and state['state']=='error' and 'отменён' in state['error'])
    if not ff.available():print('SKIP ffmpeg/ffprobe: скорость и квадрат lavfi');return
    # A white square moves horizontally in the left half; the right half stays black.
    subprocess.run([ff.FFMPEG,'-v','error','-y','-f','lavfi','-i',"color=black:s=96x54:r=10:d=8[bg];color=white:s=20x20:r=10:d=8[fg];[bg][fg]overlay=x='5+20*abs(sin(t*2))':y=10",
                    '-t','8','-c:v','libx264','-preset','ultrafast',str(p)],capture_output=True,check=True,timeout=20)
    rec.segments=lambda cid,day:[dict(start=1000,end=1008,file='sample.mp4',size=p.stat().st_size)]
    started=time.perf_counter();inside=wait(search,search.start('real',1000,1008,[0,0,.5,1],10));elapsed=time.perf_counter()-started
    outside=wait(search,search.start('real-out',1000,1008,[.5,0,.5,1],10))
    print(f'Скорость: {8/elapsed:.1f}x реального времени ({elapsed:.3f} с)')
    check('lavfi: движение внутри, тишина снаружи',inside['state']=='done' and bool(inside['hits']) and outside['hits']==[])
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as root:main(root)
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
