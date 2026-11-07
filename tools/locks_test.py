"""Protection persistence and recorder cleanup by age and space."""
from datetime import datetime,timedelta
import os
from pathlib import Path
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec.locks import Locks
from rackrec.recorder import Recorder
fails=[]
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
def main(root):
    root=Path(root);locks=Locks(root/'locks.json')
    dt=(datetime.now()-timedelta(days=40)).replace(hour=12,minute=0,second=0,microsecond=0)
    a=dt.timestamp();row=locks.add('cam',a+10,a+20,'Важное')
    check('covers: пересечение и камера',locks.covers('cam',a,a+100) and not locks.covers('other',a,a+100)
          and not locks.covers('cam',a+101,a+200))
    check('сохранение и фильтр',Locks(root/'locks.json').list('cam')==[row] and locks.list('other')==[])
    copy=locks.list();copy[0]['note']='changed'
    check('список независим',locks.list()[0]['note']=='Важное')
    rec=Recorder(root/'archive',lambda:[]);rec._free_pct=lambda:100
    def fixture(second):
        p=rec.root/'cam'/dt.strftime('%Y-%m-%d')/f'12-00-{second:02d}.mp4'
        p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'x'*2048);os.utime(p,(a+second+5,a+second+5));return p
    protected=fixture(10);unprotected=fixture(30)
    rec.cleanup(protected=locks.covers)
    check('очистка по сроку: защищённое живёт',protected.exists() and not unprotected.exists())
    unprotected=fixture(40);rec._free_pct=lambda:0
    rec.cleanup(keep_days=100,protected=locks.covers)
    check('очистка по месту: защищённое живёт',protected.exists() and not unprotected.exists())
    locks.remove(row['id']);rec.cleanup(protected=locks.covers)
    check('снятие защиты',not protected.exists() and locks.list()==[])
    try:locks.add('cam',3,2);ok=False
    except ValueError:ok=True
    check('неверный интервал отклонён',ok)
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as root:main(root)
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
