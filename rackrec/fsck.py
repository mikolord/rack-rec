"""Non-destructive MP4 archive checks and atomic stream-copy repair."""
from contextlib import nullcontext
import json
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
from . import ff


def _files(recorder,cam_id=None,day=None):
    root=Path(recorder.root)
    if cam_id is not None and (not isinstance(cam_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]+',cam_id)):return []
    if day is not None and not recorder._valid_day(day):return []
    cameras=[root/cam_id] if cam_id else list(root.iterdir())
    result=[]
    for cam in cameras:
        if cam.is_symlink() or not cam.is_dir() or not re.fullmatch(r'[A-Za-z0-9_-]+',cam.name):continue
        days=[cam/day] if day else list(cam.iterdir())
        for folder in days:
            if folder.is_symlink() or not folder.is_dir() or not recorder._valid_day(folder.name):continue
            for p in folder.glob('*.mp4'):
                rel=p.relative_to(root).as_posix()
                if not p.is_symlink() and p.is_file() and recorder.path(rel)==str(p.resolve()):result.append((rel,p))
    return sorted(result)


def _active(recorder,files):
    status=recorder.status();current={}
    for rel,path in files:
        cid=rel.split('/')[0]
        if status.get(cid,{}).get('state')=='recording':
            if cid not in current or rel>current[cid]:current[cid]=rel
    return set(current.values())


def _inspect(path):
    try:
        size=path.stat().st_size
        if size==0:return 'Пустой файл'
        offset=0;types=set();boxes=0
        with path.open('rb') as stream:
            while offset<size:
                if size-offset<8:return 'Обрезан заголовок MP4'
                stream.seek(offset);length,kind=struct.unpack('>I4s',stream.read(8));header=8
                if length==1:
                    raw=stream.read(8)
                    if len(raw)!=8:return 'Обрезан заголовок MP4'
                    length=struct.unpack('>Q',raw)[0];header=16
                if length==0:length=size-offset
                if length<header or offset+length>size:return 'Файл MP4 обрезан'
                if kind==b'ftyp' and length<header+8:return 'Повреждён заголовок ftyp'
                types.add(kind);offset+=length;boxes+=1
                if boxes>4096:return 'Слишком сложная структура MP4; нужна глубокая проверка'
        if b'ftyp' not in types:return 'Нет заголовка ftyp'
        if b'moov' not in types:return 'Нет служебных данных moov'
        if b'mdat' not in types:return 'Нет видеоданных mdat'
        return None
    except (OSError,struct.error):return 'Не удалось прочитать файл'


def _deep(path):
    try:
        result=subprocess.run([ff.FFPROBE,'-v','error','-show_entries','format=duration:stream=codec_type',
                               '-of','json',str(path)],stdin=subprocess.DEVNULL,capture_output=True,timeout=20)
        data=json.loads(result.stdout or b'{}');duration=float(data.get('format',{}).get('duration',0))
        if result.returncode or not math.isfinite(duration) or duration<=0 or not any(s.get('codec_type')=='video' for s in data.get('streams',[])):
            return 'ffprobe не подтвердил видео и длительность'
        return None
    except (OSError,ValueError,TypeError,subprocess.SubprocessError):return 'Не удалось проверить длительность'


def check(recorder,cam_id=None,day=None,deep=False):
    if deep and not ff.FFPROBE:raise ValueError('В системе нет ffprobe для глубокой проверки')
    result=dict(checked=0,bad=[],empty=[])
    with getattr(recorder,'lock',nullcontext()):
        files=_files(recorder,cam_id,day)
        active=_active(recorder,_files(recorder) if cam_id is not None or day is not None else files)
        for rel,path in files:
            if rel in active:continue
            result['checked']+=1
            reason=_inspect(path)
            if reason=='Пустой файл':result['empty'].append(rel)
            elif reason is not None:result['bad'].append(dict(file=rel,reason=reason))
            elif deep:
                reason=_deep(path)
                if reason:result['bad'].append(dict(file=rel,reason=reason))
    return result


def repair(recorder,rel):
    if not ff.FFMPEG or not isinstance(rel,str):return False
    temporary=None
    with getattr(recorder,'lock',nullcontext()):
        path=recorder.path(rel)
        if path is None:return False
        files=_files(recorder)
        if rel not in {r for r,_ in files} or rel in _active(recorder,files):return False
        source=Path(path)
        try:
            original=source.stat();fd,temporary=tempfile.mkstemp(prefix='.repair-',suffix='.mp4',dir=source.parent);os.close(fd)
            result=subprocess.run([ff.FFMPEG,'-v','error','-nostdin','-y','-i',path,'-map','0','-c','copy',
                                   '-movflags','+faststart',temporary],stdin=subprocess.DEVNULL,capture_output=True,timeout=120)
            if result.returncode or _inspect(Path(temporary)) is not None:return False
            if ff.FFPROBE and _deep(Path(temporary)) is not None:return False
            os.utime(temporary,ns=(original.st_atime_ns,original.st_mtime_ns));os.chmod(temporary,original.st_mode&0o777)
            os.replace(temporary,path);return True
        except (OSError,subprocess.SubprocessError):return False
        finally:
            if temporary and os.path.exists(temporary):os.unlink(temporary)
