"""Schedule boundaries, overnight rules and safe archive pruning."""
from datetime import datetime
import os
from pathlib import Path
import sys
import tempfile
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import schedule
from rackrec.recorder import Recorder
from types import SimpleNamespace

fails=[]
def check(name, ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok: fails.append(name)

def main(root):
    weekly={'default':'motion','rules':[{'days':list(range(5)), 'from':'08:00','to':'20:00','mode':'continuous'}]}
    cam={'id':'cam','schedule':weekly}
    check('будни и выходные', schedule.mode_at(cam, datetime(2026,11,9,9))=='continuous'
          and schedule.mode_at(cam,datetime(2026,11,8,9))=='motion')
    check('границы и enabled', schedule.mode_at(cam,datetime(2026,11,9,20))=='motion'
          and not schedule.needs_recording(dict(cam,enabled=False),datetime.now()))
    overnight={'default':'off','rules':[{'days':[0],'from':'22:00','to':'07:00','mode':'motion'}]}
    check('через полночь — день начала', schedule.mode_at({'schedule':overnight},datetime(2026,11,10,6))=='motion'
          and schedule.mode_at({'schedule':overnight},datetime(2026,11,9,6))=='off')
    weekly['rules'].append({'days':[0],'from':'10:00','to':'11:00','mode':'off'})
    check('последнее правило главнее', schedule.mode_at(cam,datetime(2026,11,9,10,30))=='off')
    check('без расписания', schedule.mode_at({'record':'continuous'},datetime.now())=='continuous')
    check('describe', 'Будни' in schedule.describe(weekly) and 'остальное по движению' in schedule.describe(weekly))
    now=datetime(2026,11,9,12).timestamp()
    rec=Recorder(root,lambda:[])
    segments=[]
    for i in range(6):
        start=now-2000+i*300
        dt=datetime.fromtimestamp(start)
        rel=f"cam/{dt:%Y-%m-%d}/{dt:%H-%M-%S}.mp4"
        p=Path(root)/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'x'*2048)
        os.utime(p,(start+100,start+100))
        segments.append({'start':start,'end':start+100,'file':rel,'size':2048})
    fake=SimpleNamespace(query=lambda **kw:[{'t':segments[1]['end']+5,'end':segments[2]['start']-5}])
    rec.status=lambda:{'cam':{'state':'recording'}}
    removed=schedule.prune_motion(rec,fake,{'id':'cam','record':'motion'},now=now)
    check('prune: движение и запасы сохранены', all((Path(root)/segments[i]['file']).exists() for i in (1,2)))
    check('prune: старые без движения удалены', segments[0]['file'] in removed and segments[3]['file'] in removed)
    check('prune: текущий сохранён', (Path(root)/segments[-1]['file']).exists())
    check('continuous не удаляется', schedule.prune_motion(rec,fake,{'id':'cam','record':'continuous'},now=now+1000)==[])
    check('молодые сохранены', schedule.prune_motion(rec,fake,{'id':'cam','record':'motion'},now=now-1000)==[])

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as root:main(root)
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
