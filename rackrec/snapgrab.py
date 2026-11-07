"""JPEG extraction from local archive files only, never from a camera URL."""
from datetime import datetime
import math
from pathlib import Path
import subprocess
import threading
import time
from . import archive,ff

_decoders=threading.BoundedSemaphore(2)


def _grab(recorder,segment,width,seek):
    source=recorder.path(segment['file'])
    if source is None or not Path(source).is_file() or not ff.FFMPEG:return None
    if type(width) is not int or not 16<=width<=1920:return None
    try:
        with _decoders:
            result=subprocess.run([ff.FFMPEG,'-v','error','-nostdin']+seek+['-i',source,'-an',
                                   '-frames:v','1','-vf',f'scale={width}:-2','-c:v','mjpeg','-f','image2pipe','pipe:1'],
                                  stdin=subprocess.DEVNULL,capture_output=True,timeout=10)
        return result.stdout if result.returncode==0 and result.stdout.startswith(b'\xff\xd8') else None
    except (OSError,subprocess.SubprocessError):return None


def latest(recorder,cam_id,width=640):
    try:
        for day in reversed(recorder.days(cam_id)):
            rows=recorder.segments(cam_id,day)
            if not rows:continue
            segment=max(rows,key=lambda s:s['start'])
            if segment['size']<1024 or time.time()-segment['start']<3:return None
            data=_grab(recorder,segment,width,['-sseof','-2'])
            if data:return data
            offset=max(0,min(time.time(),segment['end'])-segment['start']-2)
            return _grab(recorder,segment,width,['-ss',str(offset)])
    except (OSError,ValueError,TypeError):pass
    return None


def at(recorder,cam_id,t,width=640):
    try:
        t=float(t)
        if not math.isfinite(t):return None
        day=datetime.fromtimestamp(t).strftime('%Y-%m-%d')
        segment,offset=archive.find(recorder.segments(cam_id,day),t)
        if segment is None or segment['start']>t:return None
        return _grab(recorder,segment,width,['-ss',str(offset)])
    except (OSError,ValueError,TypeError,OverflowError):return None
