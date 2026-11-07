"""Signed archive link integrity, expiration and revocation."""
import json
from pathlib import Path
import secrets
import sys
import tempfile
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec.share import Shares
fails=[]
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
def main(root):
    path=Path(root)/'shares.json';secret=secrets.token_hex(32);shares=Shares(path,secret)
    with patch('rackrec.share.time.time',return_value=1000):
        created=shares.create('cam',100,200,hours=1,note='Для соседа');token=created['token']
        check('подпись и перезапуск',shares.check(token)['cam']=='cam' and Shares(path,secret).check(token)['to']==200)
        forged=token[:-1]+('0' if token[-1]!='0' else '1')
        check('подделка/чужой секрет/неверный формат',shares.check(forged) is None and Shares(path,'other').check(token) is None and shares.check('../x') is None)
        for a,b,h in ((0,3601,1),(3,2,1),(0,10,169),(0,10,0),(0,float('inf'),1)):
            try:shares.create('cam',a,b,h);ok=False
            except ValueError:ok=True
            check('лимиты отклонены',ok)
        original=shares.list();original[0]['cam']='changed'
        check('list: независимая копия',shares.check(token)['cam']=='cam' and 'token' not in shares.list()[0])
    with patch('rackrec.share.time.time',return_value=4600):check('срок ровно истёк',shares.check(token) is None)
    with patch('rackrec.share.time.time',return_value=1000):
        shares.revoke(created['id']);check('отзыв сохраняется',Shares(path,secret).check(token) is None)
        shares.cleanup();check('cleanup',shares.list()==[])
        other=shares.create('cam',100,200)
        disk=json.loads(path.read_text());disk[0]['to']=250;path.write_text(json.dumps(disk),encoding='utf-8')
        check('изменение диапазона ломает подпись',Shares(path,secret).check(other['token']) is None)
        check('секрет не записан в файл',secret not in path.read_text())
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as root:main(root)
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
