"""One background H.264 timelapse job at a time."""
import copy
from datetime import datetime
import math
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import threading
from . import ff


class Timelapse:
    def __init__(self, recorder, out_dir):
        self.recorder=recorder
        self.out_dir=Path(out_dir).resolve();self.out_dir.mkdir(parents=True,exist_ok=True)
        self.lock=threading.RLock();self._jobs={};self._active=None

    def path(self, rel):
        if not isinstance(rel,str) or not re.fullmatch(r'[0-9a-f]{12}\.mp4',rel):return None
        p=self.out_dir/rel
        return str(p) if not p.is_symlink() and p.resolve().is_relative_to(self.out_dir) else None

    def start(self,cam_id,day,every=60,fps=25):
        try:
            dt=datetime.strptime(day,'%Y-%m-%d')
            every,fps=float(every),float(fps)
            if dt.strftime('%Y-%m-%d')!=day or not math.isfinite(every) or every<1 or not math.isfinite(fps) or not 1<=fps<=60:raise ValueError()
        except (ValueError,TypeError):raise ValueError('Неверный день, шаг или частота кадров') from None
        segments=self.recorder.segments(cam_id,day)
        if not segments:raise ValueError('За этот день нет записи')
        with self.lock:
            if self._active is not None:raise ValueError('Дождись завершения текущего таймлапса')
            job=secrets.token_hex(6)
            while job in self._jobs:job=secrets.token_hex(6)
            self._jobs[job]=dict(state='work',progress=0.0,file=None,error='')
            self._active=job
            threading.Thread(target=self._run,args=(job,segments,every,fps),daemon=True).start()
            return job

    def status(self,job_id):
        with self.lock:
            if job_id not in self._jobs:raise ValueError('Задание не найдено')
            return copy.deepcopy(self._jobs[job_id])

    def _update(self,job,**fields):
        with self.lock:self._jobs[job].update(fields)

    def _run(self,job,segments,every,fps):
        try:
            if not ff.FFMPEG:raise ValueError('В системе нет ffmpeg')
            with tempfile.TemporaryDirectory(prefix='.timelapse-',dir=self.out_dir) as folder:
                folder=Path(folder);count=0;elapsed=0
                for index,s in enumerate(sorted(segments,key=lambda s:s['start'])):
                    source=self.recorder.path(s['file'])
                    if source is None or not Path(source).is_file():raise ValueError('Файл архива недоступен')
                    phase=(-elapsed)%every
                    select=f"select='gte(t,{phase:g})*(isnan(prev_selected_t)+gte(t-prev_selected_t,{every:g}))',scale=640:-2"
                    subprocess.run([ff.FFMPEG,'-v','error','-nostdin','-skip_frame','nokey','-i',source,
                                    '-an','-vf',select,'-fps_mode','vfr','-start_number',str(count),
                                    '-q:v','3',str(folder/'frame%08d.jpg')],stdin=subprocess.DEVNULL,
                                   capture_output=True,check=True,timeout=300)
                    count=sum(1 for _ in folder.glob('frame*.jpg'))
                    elapsed+=max(0,s['end']-s['start'])
                    self._update(job,progress=.9*(index+1)/len(segments))
                if not count:raise ValueError('Не удалось извлечь кадры')
                output=folder/'output.mp4'
                subprocess.run([ff.FFMPEG,'-v','error','-nostdin','-y','-framerate',str(fps),'-i',
                                str(folder/'frame%08d.jpg'),'-c:v','libx264','-preset','fast','-pix_fmt','yuv420p',
                                '-movflags','+faststart',str(output)],stdin=subprocess.DEVNULL,
                               capture_output=True,check=True,timeout=600)
                if not output.is_file() or output.stat().st_size==0:raise ValueError('Не удалось создать таймлапс')
                rel=job+'.mp4';destination=self.path(rel)
                if destination is None:raise ValueError('Неверный путь результата')
                os.replace(output,destination)
            self._update(job,state='done',progress=1.0,file=rel)
        except Exception:
            self._update(job,state='error',error='Не удалось создать таймлапс: проверь архив и ffmpeg')
        finally:
            with self.lock:self._active=None
