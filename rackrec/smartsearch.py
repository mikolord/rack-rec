"""Background region motion search over local recordings at 2 fps."""
import copy
from datetime import datetime,timedelta
import math
from pathlib import Path
import secrets
import subprocess
import threading
from . import ff
from .motion import FrameDetector


def _masks(region):
    if region is None:return []
    try:
        x,y,w,h=map(float,region)
        if not all(math.isfinite(v) for v in (x,y,w,h)) or min(x,y)<0 or min(w,h)<=0 or x+w>1 or y+h>1:raise ValueError()
    except (TypeError,ValueError):raise ValueError('Неверная область поиска') from None
    return [[0,0,1,y],[0,y+h,1,1-y-h],[0,y,x,h],[x+w,y,1-x-w,h]]


class SmartSearch:
    def __init__(self,recorder):
        self.recorder=recorder;self.lock=threading.RLock();self._jobs={};self._active={}
        self._decoders=threading.BoundedSemaphore(2)

    def start(self,cam_id,t_from,t_to,region=None,sens=5):
        try:
            a,b=float(t_from),float(t_to)
            if not all(math.isfinite(v) for v in (a,b)) or not 0<b-a<=21600 or type(sens) is not int or not 1<=sens<=10:raise ValueError()
            first,last=datetime.fromtimestamp(a).date(),datetime.fromtimestamp(b).date()
        except (ValueError,TypeError,OSError,OverflowError):raise ValueError('Выбери отрезок до 6 часов и чувствительность 1–10') from None
        masks=_masks(region);segments=[];day=first
        while day<=last:
            segments.extend(s for s in self.recorder.segments(cam_id,day.isoformat()) if s['start']<b and s['end']>a)
            day+=timedelta(days=1)
        if not segments:raise ValueError('В отрезке нет записи')
        with self.lock:
            if cam_id in self._active:raise ValueError('Поиск по этой камере уже идёт')
            jid=secrets.token_hex(6)
            while jid in self._jobs:jid=secrets.token_hex(6)
            job=dict(state='work',progress=0.0,hits=[],error='',cancel=threading.Event(),proc=None)
            self._jobs[jid]=job;self._active[cam_id]=jid
            threading.Thread(target=self._run,args=(jid,cam_id,segments,a,b,masks,sens),daemon=True).start()
            return jid

    def status(self,job_id):
        with self.lock:
            if job_id not in self._jobs:raise ValueError('Поиск не найден')
            return copy.deepcopy({k:self._jobs[job_id][k] for k in ('state','progress','hits','error')})

    def cancel(self,job_id):
        with self.lock:
            if job_id not in self._jobs:raise ValueError('Поиск не найден')
            job=self._jobs[job_id]
            if job['state']!='work':return
            job['cancel'].set();proc=job['proc']
        self._terminate(proc)

    @staticmethod
    def _terminate(proc):
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate();proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill();proc.wait(timeout=2)
            except ProcessLookupError:pass

    def _run(self,jid,cid,segments,a,b,masks,sens):
        job=self._jobs[jid];detector=FrameDetector(96,54,sens,masks);hit=None;previous_end=None
        total=sum(max(0,min(b,s['end'])-max(a,s['start'])) for s in segments);processed=0
        acquired=False
        try:
            if not ff.FFMPEG:raise ValueError()
            while not job['cancel'].is_set():
                if self._decoders.acquire(timeout=.1):acquired=True;break
            for segment in sorted(segments,key=lambda s:s['start']):
                if job['cancel'].is_set():break
                left,right=max(a,segment['start']),min(b,segment['end'])
                if previous_end is not None:left=max(left,previous_end)
                if right<=left:continue
                if previous_end is None or left-previous_end>.5:
                    if hit is not None:hit['end']=previous_end;hit=None
                    detector=FrameDetector(96,54,sens,masks)
                source=self.recorder.path(segment['file'])
                if source is None or not Path(source).is_file():raise ValueError()
                proc=subprocess.Popen([ff.FFMPEG,'-v','error','-nostdin','-ss',str(left-segment['start']),'-i',source,
                                       '-t',str(right-left),'-an','-vf','fps=2,scale=96:54,format=gray',
                                       '-f','rawvideo','-pix_fmt','gray','pipe:1'],stdin=subprocess.DEVNULL,
                                      stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
                with self.lock:job['proc']=proc
                timer=threading.Timer(120,self._terminate,args=(proc,));timer.daemon=True;timer.start()
                index=0
                try:
                    while not job['cancel'].is_set():
                        data=bytearray()
                        while len(data)<96*54:
                            chunk=proc.stdout.read(96*54-len(data))
                            if not chunk:break
                            data.extend(chunk)
                        if not data:break
                        if len(data)!=96*54:raise ValueError()
                        ts=min(right,left+index/2);index+=1
                        level,phase=detector.feed(data,ts)
                        with self.lock:
                            if phase=='start':
                                hit=dict(start=max(left,ts-.5),end=ts,score=level);job['hits'].append(hit)
                            if hit is not None:hit.update(end=ts,score=max(hit['score'],level))
                            if phase=='end':hit=None
                            job['progress']=min(.999,(processed+min(right-left,index/2))/total)
                    if not job['cancel'].is_set() and proc.wait(timeout=3)!=0:raise ValueError()
                finally:
                    timer.cancel();self._terminate(proc);proc.stdout.close()
                    with self.lock:job['proc']=None
                previous_end=right;processed+=right-left
                with self.lock:
                    if hit is not None:hit['end']=right
            with self.lock:
                if job['cancel'].is_set():job.update(state='error',error='Поиск отменён')
                else:job.update(state='done',progress=1.0)
        except Exception:
            with self.lock:job.update(state='error',error='Поиск отменён' if job['cancel'].is_set() else 'Не удалось проверить запись: проверь архив и ffmpeg')
        finally:
            if acquired:self._decoders.release()
            with self.lock:self._active.pop(cid,None)
