"""Health snapshots on a synthetic proc/sys tree."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec import health
fails=[]
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
def main(root):
    root=Path(root);proc=root/'proc';proc.mkdir();thermal=root/'thermal';(thermal/'thermal_zone0').mkdir(parents=True)
    (thermal/'thermal_zone0'/'temp').write_text('48000')
    (proc/'stat').write_text('cpu 100 0 0 100 0 0 0 0\n')
    (proc/'loadavg').write_text('1.0 2.0 3.0 1/1 1')
    (proc/'meminfo').write_text('MemTotal: 1000 kB\nMemAvailable: 50 kB\n')
    (proc/'uptime').write_text('1234.5 1')
    for pid,cmd in ((1,'/usr/bin/ffmpeg\x00-i\x00secret'),(2,'python\x00ffmpeg')):
        (proc/str(pid)).mkdir();(proc/str(pid)/'cmdline').write_text(cmd)
    recorder=SimpleNamespace(root=root,status=lambda:{'cam':{'state':'error','error':'secret'}})
    def tick(_):
        values=list(map(int,(proc/'stat').read_text().split()[1:]));values[0]+=100
        (proc/'stat').write_text('cpu '+' '.join(map(str,values)))
    with patch('rackrec.health.time.sleep',side_effect=tick),patch('rackrec.health.shutil.disk_usage',return_value=SimpleNamespace(total=1000,free=50)):
        first=health.snapshot(recorder,proc_root=proc,thermal_root=thermal)
        second=health.snapshot(recorder,proc_root=proc,thermal_root=thermal)
    check('CPU: два замера',first['cpu']==100 and not any('Процессор' in w for w in first['warnings'])
          and any('Процессор' in w for w in second['warnings']))
    check('память, диск, ошибки записи',len(second['warnings'])==4 and 'secret' not in str(second))
    check('load, ffmpeg, температура, uptime',second['load']==[1.,2.,3.] and second['ffmpeg']==1
          and second['temp']==48 and second['uptime']==1234.5 and second['mem']['total']==1024000)
    missing=health.snapshot(proc_root=root/'missing',thermal_root=root/'missing')
    check('нет /proc: без исключений',missing['cpu'] is None and missing['mem']['total'] is None
          and missing['ffmpeg'] is None and missing['uptime'] is None)
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as root:main(root)
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
