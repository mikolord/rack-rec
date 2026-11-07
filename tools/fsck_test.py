"""MP4 box integrity fixtures and optional actual remux."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec import fsck,ff
from rackrec.recorder import Recorder
fails=[]
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
def box(kind,data=b''):return struct.pack('>I4s',8+len(data),kind)+data
def main(root):
    rec=Recorder(root,lambda:[]);folder=Path(root)/'cam'/'2026-11-08';folder.mkdir(parents=True)
    valid=box(b'ftyp',b'isom\x00\x00\x00\x01')+box(b'moov')+box(b'moof')+box(b'mdat',b'x'*2048)
    for name,data in (('12-00-00.mp4',valid),('12-01-00.mp4',valid[:-10]),('12-02-00.mp4',b''),('12-03-00.mp4',b'writing')):(folder/name).write_bytes(data)
    rec.status=lambda:{'cam':{'state':'recording'}}
    result=fsck.check(rec)
    check('целый, обрезанный и пустой',result['checked']==3 and len(result['bad'])==1 and len(result['empty'])==1)
    check('пишущийся пропущен',not any('12-03-00' in str(r) for r in result['bad']))
    new=Path(root)/'cam'/'2026-11-09'/'00-00-00.mp4';new.parent.mkdir();new.write_bytes(b'writing')
    filtered=fsck.check(rec,day='2026-11-08')
    check('фильтр дня не скрывает последний закрытый файл',filtered['checked']==4 and len(filtered['bad'])==2)
    new.unlink();new.parent.rmdir()
    check('фильтры и путь',fsck.check(rec,'../cam')['checked']==0 and not fsck.repair(rec,'../outside.mp4'))
    before=(folder/'12-01-00.mp4').read_bytes()
    with patch.object(ff,'FFMPEG','ffmpeg'),patch('rackrec.fsck.subprocess.run',return_value=SimpleNamespace(returncode=1)):
        check('неудачный repair сохраняет исходник',not fsck.repair(rec,'cam/2026-11-08/12-01-00.mp4') and (folder/'12-01-00.mp4').read_bytes()==before)
        check('repair текущего запрещён',not fsck.repair(rec,'cam/2026-11-08/12-03-00.mp4'))
    if not ff.available():print('SKIP ffmpeg/ffprobe: deep и реальная переупаковка');return
    p=folder/'12-00-00.mp4'
    subprocess.run([ff.FFMPEG,'-v','error','-y','-f','lavfi','-i','testsrc2=size=160x90:rate=10','-t','2','-c:v','libx264','-preset','ultrafast',str(p)],capture_output=True,check=True,timeout=20)
    check('deep: настоящий MP4',fsck._deep(p) is None)
    mtime=p.stat().st_mtime_ns
    check('repair: файл читается, время архива сохранено',fsck.repair(rec,'cam/2026-11-08/12-00-00.mp4') and p.stat().st_mtime_ns==mtime and fsck._deep(p) is None)
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as root:main(root)
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
