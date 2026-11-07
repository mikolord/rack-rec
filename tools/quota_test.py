"""Sparse archive fixtures: oldest first, current/protected files and per-camera quotas."""
from datetime import datetime
import os
from pathlib import Path
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec.recorder import Recorder
from rackrec.quota import enforce
fails=[]
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
def main(root):
    rec=Recorder(root,lambda:[]);files=[];base=datetime(2026,11,8,12).timestamp()
    for cid in ('a','b'):
        for minute in range(4):
            rel=f'{cid}/2026-11-08/12-0{minute}-00.mp4';p=Path(rec.path(rel));p.parent.mkdir(parents=True,exist_ok=True)
            with p.open('wb') as f:f.truncate(1024**2)
            start=base+minute*60;os.utime(p,(start+30,start+30));files.append(rel)
    rec.status=lambda:{'a':{'state':'recording'}}
    protect=lambda cid,a,b:cid=='a' and a==base
    removed=enforce(rec,[{'id':'a','quota_gb':2.1/1024},{'id':'b'}],protected=protect)
    check('старые незакреплённые удаляются первыми',removed==files[1:3])
    check('текущий и закреплённый сохранены',all(Path(rec.path(files[i])).exists() for i in (0,3)))
    check('камера без квоты не затронута',all(Path(rec.path(p)).exists() for p in files[4:]))
    check('невыполнимая квота не снимает защиту',enforce(rec,[{'id':'a','quota_gb':0}],protect)==[])
    removed=enforce(rec,[{'id':'b','quota_gb':1/1024}])
    check('квоты независимы',removed==files[4:7] and Path(rec.path(files[7])).exists())
    check('нулевая квота',enforce(rec,[{'id':'b','quota_gb':0}])==[files[7]])
    tiny='b/2026-11-08/13-00-00.mp4';Path(rec.path(tiny)).write_bytes(b'x'*512)
    check('маленькие файлы тоже учитываются',enforce(rec,[{'id':'b','quota_gb':0}])==[tiny])
    check('неверная квота и отсутствующая камера',enforce(rec,[{'id':'a','quota_gb':float('nan')},{'id':'missing','quota_gb':1}])==[])
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as root:main(root)
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
