"""Daily report with synthetic connectivity and archive intervals."""
from datetime import datetime
from pathlib import Path
import sys
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec.report import daily
fails=[]
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
def main():
    day='2026-11-07';t=datetime(2026,11,7).timestamp()
    ev=[dict(cam='a',kind=k,t=t+offset) for k,offset in (('offline',3600),('online',7200),('motion',8000),('record_error',9000))]
    events=SimpleNamespace(query=lambda **kw:ev)
    rec=SimpleNamespace(segments=lambda cid,day:[dict(start=t,end=t+3600),dict(start=t+1800,end=t+7200)] if cid=='a' else [])
    result=daily(day,[{'id':'a','name':'Вход'},{'id':'b','name':'Двор'}],events,rec,{'free':1024**3,'text':'Места хватит'})
    row=result['cams'][0]
    check('связь за сутки',row['online_s']==23*3600)
    check('запись: перекрытия без дублей',row['recorded_s']==7200)
    check('движение и ошибки',row['motion']==1 and row['record_errors']==1)
    check('здоровая камера и место', 'Двор: всё в порядке' in result['text'] and '1.0 ГБ' in result['text'])
    ev.insert(0,dict(cam='b',kind='offline',t=t-100))
    result=daily(day,[{'id':'b'}],events,rec)
    check('offline до начала суток',result['cams'][0]['online_s']==0)
    many=daily(day,[{'id':str(i),'name':'Камера '*12} for i in range(100)],events,rec)
    check('≤1500 знаков, все строки данных',len(many['text'])<=1500 and len(many['cams'])==100)
    check('нет камер', 'Камеры не добавлены' in daily(day,[],events,rec)['text'])
if __name__=='__main__':
    main();print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
