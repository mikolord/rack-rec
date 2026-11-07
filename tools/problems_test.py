"""All actionable problem cases and threshold boundaries."""
from pathlib import Path
import sys
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec.problems import collect
fails=[]
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
def main():
    cam={'id':'a','record':'continuous','codec':'h265','live':True,'password':''}
    st={'a':{'online':False,'since':600,'open':True,'error':'sensitive'}}
    rec={'a':{'state':'error','error':'sensitive'}}
    with patch('rackrec.problems.time.time',return_value=1000):
        rows=collect([cam],st,rec,health={'disk':{'total':100,'free':2}},time_drift={'a':{'drift':31}})
        check('все случаи',len(rows)==6 and all(set(p)=={'level','cam','text','fix'} for p in rows))
        check('bad перед warn', [p['level'] for p in rows]==['bad']*3+['warn']*3)
        check('ошибки не раскрываются', 'sensitive' not in str(rows))
        check('ровно 5 минут не тревога',not collect([dict(cam,record='off',codec='h264')],{'a':{'online':False,'since':700}},{},time_drift={'a':30}))
        check('нулевой рост: зависла',len(collect([dict(cam,codec='h264')],{}, {'a':{'state':'recording','since':800,'bytes_per_s':0}}))==1)
        check('прогноз диска',collect([],{}, {},forecast={'limited_by':'disk','days_fit':.5})[0]['level']=='bad')
        check('выключенные камеры пропускаются',collect([dict(cam,enabled=False)],st,rec)==[])
        check('TCP online не доказывает открытый поток',collect([dict(cam,record='off',codec='h264')],{'a':{'online':True}},{})==[])
        check('здоровые без предупреждений',collect([{'id':'b','record':'continuous','password':'test-placeholder','codec':'h264'}],{'b':{'online':True}},{'b':{'state':'recording','bytes_per_s':1000}},health={'disk':{'total':100,'free':20}})==[])
if __name__=='__main__':
    main();print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
