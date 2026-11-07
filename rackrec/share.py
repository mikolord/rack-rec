"""Revocable, expiring HMAC archive capabilities backed by atomic JSON."""
import copy
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import secrets
import tempfile
import threading
import time


class Shares:
    def __init__(self,path,secret):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        self.secret=secret.encode() if isinstance(secret,str) else secret
        if not isinstance(self.secret,bytes) or not self.secret:raise ValueError('Не задан секрет подписания')
        self.lock=threading.RLock();self._rows={}
        try:
            rows=json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(rows,list):raise ValueError()
            for r in rows:
                if not isinstance(r,dict) or not re.fullmatch(r'[0-9a-f]{12}',r['id']) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',r['cam']):raise ValueError()
                if r['id'] in self._rows or not all(math.isfinite(r[k]) for k in ('from','to','expires')) or not 0<r['to']-r['from']<=3600:raise ValueError()
                self._rows[r['id']]=r
        except FileNotFoundError:pass
        except (ValueError,TypeError,KeyError,OSError):raise ValueError('Не удалось прочитать ссылки на архив') from None

    def _sign(self,r):
        message='|'.join((r['id'],r['cam'],*(format(float(r[k]),'.17g') for k in ('from','to','expires'))))
        return hmac.new(self.secret,message.encode(),hashlib.sha256).hexdigest()

    def _save(self,rows):
        temporary=None
        try:
            fd,temporary=tempfile.mkstemp(prefix='.shares-',dir=self.path.parent)
            with os.fdopen(fd,'w',encoding='utf-8') as stream:json.dump(list(rows.values()),stream,ensure_ascii=False,allow_nan=False)
            os.chmod(temporary,0o600);os.replace(temporary,self.path);self._rows=rows
        finally:
            if temporary and os.path.exists(temporary):os.unlink(temporary)

    def create(self,cam_id,t_from,t_to,hours=24,note=''):
        try:
            a,b,hours=map(float,(t_from,t_to,hours))
            if not all(math.isfinite(v) for v in (a,b,hours)) or not 0<b-a<=3600 or not 0<hours<=168:raise ValueError()
            if not isinstance(cam_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',cam_id):raise ValueError()
        except (ValueError,TypeError,OverflowError):raise ValueError('Ссылка: до 1 часа записи и до 7 дней действия') from None
        with self.lock:
            eid=secrets.token_hex(6)
            while eid in self._rows:eid=secrets.token_hex(6)
            now=time.time();row={'id':eid,'cam':cam_id,'from':a,'to':b,'expires':now+hours*3600,'note':str(note)[:1000],'t':now,'revoked':False}
            rows=copy.deepcopy(self._rows);rows[eid]=row;self._save(rows)
            return dict(id=eid,token=eid+'.'+self._sign(row),expires=row['expires'])

    def check(self,token):
        if not isinstance(token,str) or not re.fullmatch(r'[0-9a-f]{12}\.[0-9a-f]{64}',token):return None
        eid,signature=token.split('.')
        with self.lock:
            row=self._rows.get(eid)
            dummy={'id':eid,'cam':'unknown','from':0,'to':1,'expires':0}
            valid=hmac.compare_digest(self._sign(row or dummy),signature)
            if not valid or row is None or row.get('revoked') or row['expires']<=time.time():return None
            return copy.deepcopy(row)

    def revoke(self,share_id):
        with self.lock:
            if share_id not in self._rows:return
            rows=copy.deepcopy(self._rows);rows[share_id]['revoked']=True;self._save(rows)

    def list(self):
        with self.lock:return copy.deepcopy(list(self._rows.values()))

    def cleanup(self):
        with self.lock:self._save({eid:r for eid,r in self._rows.items() if not r.get('revoked') and r['expires']>time.time()})
