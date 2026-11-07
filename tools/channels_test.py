"""Four NVR channels, two profiles each, and one empty source."""
import http.server
from pathlib import Path
import sys
import threading
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec import channels,onvif
from tools.ptz_test import Camera as Base,password
fails=[]
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
class Camera(Base):
    def out(self,body,code=200):
        if body.startswith('<trt:GetProfilesResponse>'):
            profiles=[]
            for ch in range(1,6):
                for kind,w,h in (('main',1920,1080),('sub',640,360)):
                    token=f'{ch}_{kind}';source=f'source{ch}' if ch<5 else ''
                    profiles.append(f'<trt:Profiles token="{token}"><tt:VideoSourceConfiguration><tt:Name>Канал {ch}</tt:Name><tt:SourceToken>{source}</tt:SourceToken>'
                                    f'</tt:VideoSourceConfiguration><tt:VideoEncoderConfiguration><tt:Encoding>H264</tt:Encoding><tt:Resolution>'
                                    f'<tt:Width>{w}</tt:Width><tt:Height>{h}</tt:Height></tt:Resolution></tt:VideoEncoderConfiguration></trt:Profiles>')
            body='<trt:GetProfilesResponse>'+''.join(reversed(profiles))+'</trt:GetProfilesResponse>'
        if body=='<tptz:GetStreamUriResponse/>':
            from tools.ptz_test import requests,local
            tok=local(requests[-1][2],'ProfileToken').text
            body=f'<trt:GetStreamUriResponse><trt:MediaUri><tt:Uri>rtsp://192.0.2.9/{tok}</tt:Uri></trt:MediaUri></trt:GetStreamUriResponse>'
        super().out(body,code)
def main():
    rows=channels.channels('127.0.0.1','tester',password)
    check('4 канала, пустой пропущен',len(rows)==4 and [r['ch'] for r in rows]==[1,2,3,4])
    check('основной и лёгкий по размеру',all(r['main'].endswith(f"/{r['ch']}_main") and r['sub'].endswith(f"/{r['ch']}_sub") for r in rows))
    check('адрес доступного регистратора, без пароля',all(r['main'].startswith('rtsp://127.0.0.1/') and r['width']==1920 and r['name']==f"Канал {r['ch']}" for r in rows) and password not in str(rows))
    check('guess Hikvision',channels.guess('192.0.2.1','Hikvision','hikvision',4)[3]['main'].endswith('/401'))
    check('guess Dahua',channels.guess('192.0.2.1','Dahua','dahua',4)[2]['sub'].endswith('channel=3&subtype=1'))
    check('шаблоны без канала не дублируются',len(channels.guess('192.0.2.1','Axis','',4))==1)
    try:channels.channels('127.0.0.1','tester','wrong');ok=False
    except onvif.OnvifError as e:ok='wrong' not in str(e)
    check('ошибка без пароля',ok)
if __name__=='__main__':
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Camera);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        with patch.object(onvif,'PORTS',(server.server_port,)):main()
    finally:server.shutdown();server.server_close();thread.join()
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
