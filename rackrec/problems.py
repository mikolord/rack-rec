"""Actionable, secret-free NVR problem list from supplied state snapshots."""
from datetime import datetime
import math
import time
from .schedule import mode_at


def _number(value):
    try:
        n=float(value)
        return n if math.isfinite(n) else None
    except (ValueError,TypeError):return None


def collect(cameras,cam_status,rec_status,health=None,forecast=None,time_drift=None):
    result=[];now=time.time()
    def add(level,cid,text,fix):result.append(dict(level=level,cam=cid,text=text,fix=fix))
    for cam in cameras:
        if not cam.get('enabled',True) or str(cam.get('url','')).startswith('demo://'):continue
        cid=cam['id'];st=cam_status.get(cid,{}) or {};rec=rec_status.get(cid,{}) or {}
        since=next((_number(st[k]) for k in ('offline_since','offlineSince','since','last_online','lastSeen','checked') if _number(st.get(k)) is not None),None)
        if st.get('online') is False and since is not None and now-since>300:
            add('bad',cid,'Камера не на связи больше 5 минут','Проверь питание, кабель и адрес камеры')
        wanted=mode_at(cam,datetime.fromtimestamp(now)) in ('continuous','motion')
        rec_since=_number(rec.get('since'))
        stalled=(rec.get('state')=='recording' and _number(rec.get('bytes_per_s'))==0
                 and rec_since is not None and now-rec_since>60)
        if wanted and (rec.get('state') in ('error','stalled') or stalled):
            add('bad',cid,'Запись камеры остановилась или не работает','Проверь поток, доступ к камере и свободное место')
        if wanted and rec.get('state')=='off' and rec_since is not None and now-rec_since>60:
            add('bad',cid,'Запись включена, но не запущена','Проверь расписание и состояние регистратора')
        drift=(time_drift or {}).get(cid)
        drift=_number(drift.get('drift')) if isinstance(drift,dict) else _number(drift)
        if drift is not None and abs(drift)>30:
            add('warn',cid,'Время камеры отличается больше чем на 30 секунд','Настрой NTP или синхронизируй время камеры')
        no_password=not cam.get('password') and not cam.get('hasPassword',False)
        opened=st.get('open') is True or st.get('anonymous') is True or st.get('auth_required') is False or cam.get('open') is True
        if no_password and opened:
            add('warn',cid,'Камера доступна без пароля','Задай пароль на камере и сохрани его в регистраторе')
        browser=cam.get('live') or st.get('live') or cam.get('browser') or st.get('browser')
        if str(cam.get('codec','')).lower().replace('.','').replace('-','') in ('h265','hevc') and browser:
            add('warn',cid,'H.265 может плохо работать в браузере','Выбери H.264 или дополнительный поток H.264 для просмотра')
    disk=(health or {}).get('disk') or {};free,total=_number(disk.get('free')),_number(disk.get('total'))
    if free is not None and total and free/total<.1:
        add('bad' if free/total<.03 else 'warn','','На диске осталось мало места','Уменьши срок хранения, проверь закреплённые записи или добавь диск')
    elif (forecast or {}).get('limited_by')=='disk':
        fit=_number(forecast.get('days_fit'))
        add('bad' if fit is not None and fit<1 else 'warn','','Места не хватит на выбранный срок хранения','Уменьши срок хранения, битрейт или добавь диск')
    return sorted(result,key=lambda p:0 if p['level']=='bad' else 1)
