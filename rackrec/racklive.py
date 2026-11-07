"""Rack Rec as a standard Rack Live push agent; no camera credentials leave."""
import copy
import http.client
import json
import threading
import urllib.error
import urllib.parse
import urllib.request


def summary(app_state):
    cameras=app_state.get('cameras') or [];health=app_state.get('health') or {}
    disk=app_state.get('disk') or health.get('disk') or {}
    total=len(cameras);online=recording=0;services=[];errors=False
    for cam in cameras:
        enabled=cam.get('enabled',True);up=enabled and cam.get('online') is True
        rec=cam.get('rec') or {};writing=enabled and rec.get('state')=='recording'
        online+=bool(up);recording+=bool(writing);errors |= enabled and rec.get('state')=='error'
        state='выключена' if not enabled else 'ошибка записи' if rec.get('state')=='error' else 'в сети, запись' if writing else 'в сети' if up else 'нет связи'
        services.append({'name':str(cam.get('name') or cam.get('id','Камера'))[:100],'state':state})
    volumes=[];disk_warning=False
    disk_total,disk_free=disk.get('total'),disk.get('free')
    if isinstance(disk_total,(int,float)) and disk_total>0 and isinstance(disk_free,(int,float)):
        disk_free=max(0,min(disk_total,disk_free));disk_warning=disk_free/disk_total<.1
        volumes=[dict(name='Архив',status='почти заполнен' if disk_warning else 'normal',used=disk_total-disk_free,total=disk_total)]
    mem=health.get('mem') or {};mem_pct=None
    if mem.get('total') and isinstance(mem.get('avail'),(int,float)):mem_pct=round(100*(1-mem['avail']/mem['total']),1)
    metrics=[dict(label='Камер в сети',value=online),dict(label='Камер всего',value=total),dict(label='Пишут',value=recording)]
    if isinstance(disk_free,(int,float)):metrics.append(dict(label='Свободно, ГБ',value=round(disk_free/1024**3,1)))
    return dict(status='warning' if errors or disk_warning or any(c.get('enabled',True) and c.get('online') is False for c in cameras) else 'online',
                summary=dict(model=str(app_state.get('name') or 'Rack Rec')[:100],fw=str(app_state.get('version') or '')[:40],
                             uptime=app_state.get('uptime'),cpu=health.get('cpu'),mem=mem_pct,temp=health.get('temp')),
                metrics=metrics,storage={'volumes':volumes,'disks':[]},services=services,
                sections=[{'title':'Регистратор','rows':[['Камер в сети',f'{online} / {total}'],['Пишут',recording]]}])


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


class Pusher:
    def __init__(self,get_settings,get_state,log=print):
        self.get_settings,self.get_state,self.log=get_settings,get_state,log
        self._stop=threading.Event();self._thread=None;self._lock=threading.RLock();self._sending=threading.Lock()

    def test(self):
        with self._sending:
            try:
                config=copy.deepcopy(self.get_settings().get('racklive') or {})
                url=str(config.get('url') or '').rstrip('/');token=str(config.get('token') or '')
                parsed=urllib.parse.urlsplit(url)
                if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
                    return False,'Укажи адрес сервера Rack Live'
                if not token or len(token)>4096 or any(ord(c)<33 or ord(c)>126 for c in token):return False,'Укажи токен агента Rack Live'
                state=summary(copy.deepcopy(self.get_state()))
                request=urllib.request.Request(url+'/api/agent',json.dumps(state,ensure_ascii=False,allow_nan=False).encode('utf-8'),
                                               {'Content-Type':'application/json','Authorization':'Bearer '+token})
                opener=urllib.request.build_opener(_NoRedirect())
                with opener.open(request,timeout=10) as response:
                    result=json.loads(response.read(65536) or b'{}')
                if isinstance(result,dict) and result.get('ok') is True:return True,'Данные приняты Rack Live'
                return False,'Rack Live не подтвердил приём данных'
            except urllib.error.HTTPError as exc:
                code=exc.code;exc.close()
                return False,'Неверный токен агента Rack Live' if code in (401,403) else 'Rack Live отказал в приёме данных'
            except (OSError,ValueError,TypeError,http.client.HTTPException):return False,'Не удалось связаться с Rack Live'
            except Exception:return False,'Не удалось подготовить данные регистратора'

    def _run(self):
        while not self._stop.is_set():
            try:
                if (self.get_settings().get('racklive') or {}).get('enabled'):
                    ok,text=self.test()
                    if not ok:
                        try:self.log(text)
                        except Exception:pass
            except Exception:
                try:self.log('Rack Live: не удалось обновить состояние')
                except Exception:pass
            self._stop.wait(60)

    def start(self):
        with self._lock:
            if self._thread and self._thread.is_alive():return
            self._stop.clear();self._thread=threading.Thread(target=self._run,daemon=True);self._thread.start()

    def stop(self):
        self._stop.set()
        with self._lock:thread=self._thread
        if thread and thread is not threading.current_thread():thread.join(timeout=12)
