"""Best-effort Linux host health, with graceful non-Linux fallbacks."""
from pathlib import Path
import shutil
import threading
import time

_lock = threading.Lock()
_high_cpu = {}


def _read(path):
    try:
        return Path(path).read_text(encoding='ascii', errors='replace')
    except OSError:
        return ''


def _cpu(root):
    try:
        fields = _read(root/'stat').splitlines()[0].split()
        if fields[0] != 'cpu': return None
        values = list(map(int, fields[1:9]))
        return sum(values), values[3] + (values[4] if len(values)>4 else 0)
    except (ValueError, IndexError):
        return None


def snapshot(recorder=None, live=None, motion=None, proc_root='/proc',
             thermal_root='/sys/class/thermal', sample_s=1):
    root = Path(proc_root)
    first = _cpu(root)
    cpu = None
    if first is not None:
        time.sleep(max(0, min(5, sample_s)))
        second = _cpu(root)
        if second is not None and second[0] > first[0]:
            cpu = max(0, min(100, 100*(1-(second[1]-first[1])/(second[0]-first[0]))))
    load, mem, disk = [], {'total':None,'avail':None}, {'total':None,'free':None}
    try: load = list(map(float, _read(root/'loadavg').split()[:3]))
    except ValueError: pass
    fields = {}
    for line in _read(root/'meminfo').splitlines():
        try:
            name, value = line.split(':',1)
            fields[name] = int(value.split()[0])*1024
        except (ValueError,IndexError): pass
    mem.update(total=fields.get('MemTotal'), avail=fields.get('MemAvailable',fields.get('MemFree')))
    try:
        used = shutil.disk_usage(recorder.root if recorder is not None else '.')
        disk.update(total=used.total, free=used.free)
    except OSError: pass
    ffmpeg = None
    if root.is_dir():
        ffmpeg = 0
        for path in root.glob('[0-9]*/cmdline'):
            command = _read(path).split('\x00',1)[0].replace('\\','/').rsplit('/',1)[-1]
            ffmpeg += command in ('ffmpeg','ffmpeg.exe')
    temperatures=[]
    for path in Path(thermal_root).glob('thermal_zone*/temp'):
        try:
            value=float(_read(path).strip())
            value = value/1000 if abs(value)>1000 else value
            if -30 <= value <= 150: temperatures.append(value)
        except ValueError: pass
    try: uptime=float(_read(root/'uptime').split()[0])
    except (ValueError,IndexError): uptime=None
    warnings=[]
    with _lock:
        high=cpu is not None and cpu>85
        if high and _high_cpu.get(str(root),False): warnings.append('Процессор долго загружен больше чем на 85%')
        _high_cpu[str(root)]=high
    if mem['total'] and mem['avail'] is not None and mem['avail']/mem['total']<.1:
        warnings.append('Свободно меньше 10% памяти')
    if disk['total'] and disk['free'] is not None and disk['free']/disk['total']<.1:
        warnings.append('Свободно меньше 10% диска')
    if recorder is not None:
        try:
            count=sum(s.get('state')=='error' for s in recorder.status().values())
            if count: warnings.append(f'Ошибки записи у камер: {count}')
        except Exception: pass
    return dict(cpu=cpu,load=load,mem=mem,disk=disk,ffmpeg=ffmpeg,
                temp=max(temperatures,default=None),uptime=uptime,warnings=warnings)
