"""Camera clock SOAP stub, reusing the digest-checking PTZ fixture."""
from datetime import datetime,timezone
from pathlib import Path
import sys
import threading
import http.server
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec import camtime,onvif
from tools.ptz_test import Camera as Base, local, password
fails=[];calls=[]
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
class Camera(Base):
    def out(self,body,code=200):
        # Base validates WS-Security before dispatching other operations.
        if body=='<tds:GetSystemDateAndTimeResponse/>':
            body=('<tds:GetSystemDateAndTimeResponse><tds:SystemDateAndTime><tt:DateTimeType>NTP</tt:DateTimeType>'
                  '<tt:TimeZone><tt:TZ>MSK-3</tt:TZ></tt:TimeZone><tt:UTCDateTime><tt:Time><tt:Hour>9</tt:Hour>'
                  '<tt:Minute>0</tt:Minute><tt:Second>0</tt:Second></tt:Time><tt:Date><tt:Year>2026</tt:Year>'
                  '<tt:Month>11</tt:Month><tt:Day>7</tt:Day></tt:Date></tt:UTCDateTime></tds:SystemDateAndTime></tds:GetSystemDateAndTimeResponse>')
        super().out(body,code)
def main():
    from tools.ptz_test import requests
    result=camtime.check('127.0.0.1','tester',password)
    expected=datetime(2026,11,7,9,tzinfo=timezone.utc).timestamp()
    check('UTC, TZ и NTP',result['camera']==expected and result['tz']=='MSK-3' and result['ntp'])
    camtime.set_ntp('127.0.0.1','tester',password)
    ntp=next(body for op,_,body in requests if op=='SetNTP')
    check('SetNTP DNS',local(ntp,'DNSname').text=='pool.ntp.org')
    check('NTP включён',local(requests[-1][2],'DateTimeType').text=='NTP')
    camtime.set_now('127.0.0.1','tester',password)
    body=requests[-1][2]
    check('Manual: UTC и TZ',local(body,'DateTimeType').text=='Manual' and local(body,'TZ').text=='MSK-3'
          and local(body,'UTCDateTime') is not None)
    try:camtime.set_now('127.0.0.1','tester','wrong');ok=False
    except onvif.OnvifError as e:ok='wrong' not in str(e)
    check('неверный пароль без утечки',ok)
if __name__=='__main__':
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Camera);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        with patch.object(onvif,'PORTS',(server.server_port,)):main()
    finally:server.shutdown();server.server_close();thread.join()
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
