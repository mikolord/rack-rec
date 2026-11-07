"""Oldest-first camera quotas, preserving current and protected MP4 files."""
from contextlib import nullcontext
from datetime import datetime
import math
from pathlib import Path
import re


def enforce(recorder,cameras,protected=None):
    removed=[]
    with getattr(recorder,'lock',nullcontext()):
        status=recorder.status()
        for cam in cameras:
            limit=cam.get('quota_gb')
            if limit is None:continue
            try:
                limit=float(limit)*1024**3
                if not math.isfinite(limit) or limit<0:continue
            except (ValueError,TypeError,OverflowError):continue
            cid=cam['id'];folder=recorder.path(cid)
            if folder is None or not Path(folder).is_dir():continue
            rows=[]
            for day in Path(folder).iterdir():
                if day.is_symlink() or not day.is_dir() or not recorder._valid_day(day.name):continue
                for path in day.glob('*.mp4'):
                    if path.is_symlink() or not path.is_file():continue
                    rel=f'{cid}/{day.name}/{path.name}'
                    if recorder.path(rel)!=str(path.resolve()):continue
                    try:
                        stat=path.stat();start=datetime.strptime(day.name+' '+path.stem,'%Y-%m-%d %H-%M-%S').timestamp()
                        rows.append((start,rel,path,stat.st_size,max(start,stat.st_mtime)))
                    except (ValueError,OSError):continue
            rows.sort(key=lambda r:(r[0],r[1]));total=sum(r[3] for r in rows)
            current=max((r[1] for r in rows),default=None) if status.get(cid,{}).get('state')=='recording' else None
            for start,rel,path,size,end in rows:
                if total<=limit:break
                if rel==current or (protected is not None and protected(cid,start,end)):continue
                try:
                    path.unlink();removed.append(rel);total-=size
                except FileNotFoundError:total-=size
    return removed
