"""Encoder options and validated updates on a WS-Security SOAP stub."""
import http.server
from pathlib import Path
import sys
import threading
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec import camconfig,onvif
from tools.ptz_test import Camera as Base,local,password,requests
fails=[]
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
class Camera(Base):
    def out(self,body,code=200):
        if body=='<tptz:GetVideoEncoderConfigurationsResponse/>':
            body=('<trt:GetVideoEncoderConfigurationsResponse><trt:Configurations token="v1"><tt:Name>Main</tt:Name>'
                  '<tt:UseCount>1</tt:UseCount><tt:Encoding>H264</tt:Encoding><tt:Resolution><tt:Width>1920</tt:Width>'
                  '<tt:Height>1080</tt:Height></tt:Resolution><tt:Quality>5</tt:Quality><tt:RateControl>'
                  '<tt:FrameRateLimit>25</tt:FrameRateLimit><tt:BitrateLimit>2048</tt:BitrateLimit></tt:RateControl>'
                  '<tt:H264><tt:GovLength>50</tt:GovLength><tt:H264Profile>Main</tt:H264Profile></tt:H264>'
                  '</trt:Configurations></trt:GetVideoEncoderConfigurationsResponse>')
        if body=='<tptz:GetVideoEncoderConfigurationOptionsResponse/>':
            body=('<trt:GetVideoEncoderConfigurationOptionsResponse><trt:Options><tt:H264>'
                  '<tt:ResolutionsAvailable><tt:Width>1920</tt:Width><tt:Height>1080</tt:Height></tt:ResolutionsAvailable>'
                  '<tt:ResolutionsAvailable><tt:Width>1280</tt:Width><tt:Height>720</tt:Height></tt:ResolutionsAvailable>'
                  '<tt:FrameRateRange><tt:Min>1</tt:Min><tt:Max>30</tt:Max></tt:FrameRateRange>'
                  '<tt:BitrateRange><tt:Min>64</tt:Min><tt:Max>8192</tt:Max></tt:BitrateRange>'
                  '<tt:GovLengthRange><tt:Min>1</tt:Min><tt:Max>300</tt:Max></tt:GovLengthRange>'
                  '</tt:H264></trt:Options></trt:GetVideoEncoderConfigurationOptionsResponse>')
        super().out(body,code)
def main():
    result=camconfig.get('127.0.0.1','tester',password)
    check('чтение конфигурации',len(result)==1 and result[0]['codec']=='h264' and result[0]['bitrate']==2048)
    check('options',result[0]['options']['resolutions']==[[1920,1080],[1280,720]] and result[0]['options']['fps']==[1,30])
    camconfig.set('127.0.0.1','tester',password,'v1',1280,720,20,1024,gop=40)
    body=requests[-1][2]
    check('изменение и ForcePersistence',local(body,'Width').text=='1280' and local(body,'FrameRateLimit').text=='20'
          and local(body,'ForcePersistence').text=='true' and local(body,'H264Profile').text=='Main')
    before=sum(op=='SetVideoEncoderConfiguration' for op,_,_ in requests)
    for args in ({'fps':100},{'width':999},{'bitrate':1},{'codec':'h265'}):
        try:camconfig.set('127.0.0.1','tester',password,'v1',**args);ok=False
        except ValueError:ok=True
        check('вне options: '+str(args),ok)
    check('недопустимые настройки не отправлены',sum(op=='SetVideoEncoderConfiguration' for op,_,_ in requests)==before)
    try:camconfig.get('127.0.0.1','tester','wrong');ok=False
    except onvif.OnvifError as e:ok='wrong' not in str(e)
    check('неверный пароль',ok)
if __name__=='__main__':
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Camera);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        with patch.object(onvif,'PORTS',(server.server_port,)):main()
    finally:server.shutdown();server.server_close();thread.join()
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
