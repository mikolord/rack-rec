"""Backup redaction, validation and restore without replacing admin credentials."""
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
import uuid
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec import backup
from rackrec.store import Store
fails=[]
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
def main(root):
    store=Store(root);pw=uuid.uuid4().hex;token=uuid.uuid4().hex;secret=store.data['secret']
    store.data.update(cameras=[dict(id='cam',name='Вход',url='rtsp://192.0.2.1/main',user='test',password=pw)],
                      settings={'telegram':{'token':token,'chats':['1']}},users=[dict(name='admin',role='admin',cams=None,auth={'hash':uuid.uuid4().hex})])
    store.data['auth']={'hash':uuid.uuid4().hex}
    plain=backup.export(store)
    full=backup.export(store,True)
    check('без паролей, хэшей и секрета',all(s.encode() not in plain for s in (pw,token,secret,store.data['auth']['hash'],store.data['users'][0]['auth']['hash'])))
    check('с паролями: только сохранённые доступы',pw.encode() in full and token.encode() in full and secret.encode() not in full)
    check('preview',backup.preview(full)['creds']==2 and backup.preview(full)['cameras']==1)
    for field,value in (('fps',[]),('motion','invalid'),('schedule',{'rules':'invalid'})):
        malformed=json.loads(plain);malformed['cameras'][0][field]=value
        try:backup.preview(json.dumps(malformed));ok=False
        except ValueError:ok=True
        check('неверные настройки камеры отклонены: '+field,ok)
    for data in (b'[]',b'{bad',b'{"format":"other"}',full.replace(b'"version": "1"',b'"version": "99"')):
        try:backup.preview(data);ok=False
        except ValueError:ok=True
        check('чужой/битый формат отклонён',ok)
    check('слияние без дублей',backup.restore(store,plain)==dict(added=0,skipped=1) and len(store.data['cameras'])==1)
    old_auth=store.data['auth'].copy();old_user=store.data['users'][0].copy()
    check('replace: камера без пароля сохраняет старый доступ',backup.restore(store,plain,True)['added']==1 and store.data['cameras'][0]['password']==pw)
    check('admin и сессии сохранены',store.data['auth']==old_auth and store.data['secret']==secret and store.data['users'][0]==old_user)
    obj=json.loads(plain);obj['cameras'].append(dict(id='cam',url='rtsp://198.51.100.2/new'))
    obj['users'].append(dict(name='viewer',role='viewer',cams=['cam']))
    backup.restore(store,json.dumps(obj))
    check('новая камера: уникальный id',len({c['id'] for c in store.data['cameras']})==2)
    check('новый viewer: без действующего пароля',store.data['users'][-1]['auth'] is None)
    before=json.loads(json.dumps(store.data))
    with patch.object(store,'save',side_effect=OSError('test')):
        try:backup.restore(store,plain,True)
        except OSError:pass
    check('ошибка сохранения: откат',store.data==before)
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as root:main(root)
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
