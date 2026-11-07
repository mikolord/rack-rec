"""Compact Russian daily report from event and recording intervals."""
from datetime import datetime,timedelta
from .archive import timeline
from . import ff


def daily(day,cameras,events,recorder,storage_forecast=None):
    try:
        dt=datetime.strptime(day,'%Y-%m-%d')
        if dt.strftime('%Y-%m-%d')!=day:raise ValueError()
    except (ValueError,TypeError):raise ValueError('Неверный день сводки') from None
    start,end=dt.timestamp(),(dt+timedelta(days=1)).timestamp()
    rows=events.query(t_to=end,limit=1000000)
    result=[];lines=[]
    for cam in cameras:
        cid=cam['id'];own=sorted((e for e in rows if e.get('cam')==cid and e['t']<end),key=lambda e:e['t'])
        previous=[e for e in own if e['t']<start and e['kind'] in ('online','offline')]
        online=not previous or previous[-1]['kind']=='online'
        cursor=start;online_s=0
        todays=[e for e in own if e['t']>=start]
        for e in todays:
            if e['kind'] not in ('online','offline'):continue
            if online:online_s+=max(0,e['t']-cursor)
            cursor=e['t'];online=e['kind']=='online'
        if online:online_s+=end-cursor
        spans=timeline(recorder.segments(cid,day),start,end,gap=0)
        recorded=sum(s['end']-s['start'] for s in spans)
        movement=sum(e['kind']=='motion' for e in todays)
        errors=sum(e['kind']=='record_error' for e in todays)
        offline=max(0,end-start-online_s)
        name=ff.mask(str(cam.get('name') or cid),cam).replace('\n',' ')[:48]
        row=dict(id=cid,name=name,online_s=online_s,recorded_s=recorded,motion=movement,record_errors=errors)
        result.append(row)
        detail=f'запись {recorded/3600:.1f} ч, движение {movement}'
        if offline<1 and not errors:lines.append(f'{name}: всё в порядке; {detail}')
        else:lines.append(f'{name}: нет связи {offline/3600:.1f} ч, ошибок записи {errors}; {detail}')
    footer=''
    if isinstance(storage_forecast,dict):
        free=storage_forecast.get('free')
        if isinstance(free,(int,float)):footer=f'Свободно: {free/1024**3:.1f} ГБ'
        text=str(storage_forecast.get('text') or '')[:200]
        if text:footer+=('; ' if footer else '')+text
    output=[f'Сводка за {day}'];length=len(output[0])+len(footer)+2
    for i,line in enumerate(lines):
        if length+len(line)+40>1500:
            output.append(f'Ещё камер: {len(lines)-i}');break
        output.append(line);length+=len(line)+1
    if not cameras:output.append('Камеры не добавлены')
    if footer:output.append(footer)
    return {'text':'\n'.join(output)[:1500],'cams':result}
