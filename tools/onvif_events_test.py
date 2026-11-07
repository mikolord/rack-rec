"""PullPoint against a local SOAP camera with WS-Security validation."""
import base64
import hashlib
import http.server
from pathlib import Path
import sys
import threading
import time
from unittest.mock import patch
import uuid
import xml.etree.ElementTree as ET
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec import onvif, onvif_events

fails=[]
password=uuid.uuid4().hex
state={'supported':True,'subscriptions':0,'pulls':0,'faulted':False}
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
def local(root,name):
    return next((e for e in root.iter() if onvif.tag(e)==name),None)
class Camera(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def out(self,body):
        xml='<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"><s:Body>'+body+'</s:Body></s:Envelope>'
        self.send_response(200);self.end_headers();self.wfile.write(xml.encode())
    def do_POST(self):
        root=ET.fromstring(self.rfile.read(int(self.headers['Content-Length'])))
        op=onvif.tag(local(root,'Body')[0])
        if op=='GetSystemDateAndTime':return self.out('<Response/>')
        try:
            nonce=base64.b64decode(local(root,'Nonce').text);created=local(root,'Created').text
            expected=base64.b64encode(hashlib.sha1(nonce+created.encode()+password.encode()).digest()).decode()
            good=local(root,'Password').text==expected and local(root,'Username').text=='tester'
        except (AttributeError,ValueError):good=False
        if not good:return self.out('<s:Fault xmlns:s="http://www.w3.org/2003/05/soap-envelope"><s:Reason><s:Text>Not Authorized</s:Text></s:Reason></s:Fault>')
        if op=='GetCapabilities':
            cap=f'<Events><XAddr>http://192.0.2.2:{self.server.server_port}/events</XAddr></Events>' if state['supported'] else ''
            return self.out('<Response>'+cap+'</Response>')
        if op=='GetEventProperties':return self.out('<Response><TopicSet><MotionAlarm/></TopicSet></Response>')
        if op=='CreatePullPointSubscription':
            state['subscriptions']+=1;state['pulls']=0
            return self.out(f'<Response><SubscriptionReference><Address>http://192.0.2.2:{self.server.server_port}/subscription</Address></SubscriptionReference></Response>')
        if op=='PullMessages':
            state['pulls']+=1
            if state['pulls']==3 and not state['faulted']:
                state['faulted']=True
                return self.out('<s:Fault xmlns:s="http://www.w3.org/2003/05/soap-envelope"><s:Reason><s:Text>broken</s:Text></s:Reason></s:Fault>')
            value='true' if state['pulls']==1 else 'false'
            return self.out('<Response><NotificationMessage><Topic>VideoSource/MotionAlarm</Topic><Message><Data>'
                            f'<SimpleItem Name="IsMotion" Value="{value}"/></Data></Message></NotificationMessage></Response>')
        self.out('<Response/>')
def wait_for(fn,timeout=8):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if fn():return True
        time.sleep(.02)
    return False
def main():
    check('supports: motion',onvif_events.supports('127.0.0.1','tester',password))
    state['supported']=False
    check('supports: без событий',not onvif_events.supports('127.0.0.1','tester',password))
    cam={'id':'cam','url':'rtsp://127.0.0.1/main','user':'tester','password':password,'motion':{'source':'camera'}}
    events=[];logs=[]
    watch=onvif_events.CameraEvents(lambda:[cam],lambda cid,phase,info:events.append((phase,info)),logs.append)
    watch.sync()
    check('unsupported',wait_for(lambda:watch.status()['cam']['state']=='unsupported',2))
    watch.stop_all()
    state['supported']=True
    watch=onvif_events.CameraEvents(lambda:[cam],lambda cid,phase,info:events.append((phase,info)),logs.append)
    try:
        watch.start()
        check('true/start и false/end',wait_for(lambda:len(events)>=2,2) and [p for p,_ in events[:2]]==['start','end'])
        check('обрыв: подписка пересоздана',wait_for(lambda:state['subscriptions']>=2,8))
        check('source camera',all(info['source']=='camera' for _,info in events))
    finally:watch.stop_all()
    check('stop_all',watch.status()['cam']['state']=='off')
    cam['password']='wrong'
    watch=onvif_events.CameraEvents(lambda:[cam],lambda *args:None,logs.append)
    try:
        watch.sync()
        check('неверный пароль: error без секрета',wait_for(lambda:watch.status()['cam']['state']=='error',2)
              and 'wrong' not in str(watch.status())+str(logs) and password not in str(logs))
    finally:watch.stop_all()

if __name__=='__main__':
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Camera)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        with patch.object(onvif,'PORTS',(server.server_port,)):main()
    finally:server.shutdown();server.server_close();thread.join()
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
