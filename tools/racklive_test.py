"""Rack Live /api/agent contract on loopback, never the real Rack Live instance."""
import http.server
import json
from pathlib import Path
import sys
import threading
import time
from unittest.mock import patch
import uuid
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec.racklive import Pusher,summary
fails=[];calls=[];token=uuid.uuid4().hex
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
class RackLive(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        good=self.path=='/api/agent' and self.headers.get('Authorization')=='Bearer '+token
        if good:
            # Same allow-list and defaults as Rack Live server.py POST /api/agent.
            state={k:body[k] for k in ('summary','metrics','storage','services','sections','ports') if k in body}
            state.update(status=body.get('status') or 'online',error=None,updated=time.time(),durationMs=0)
            state.setdefault('summary',{})['ip']=state['summary'].get('ip') or self.client_address[0]
            calls.append(state)
        self.send_response(200 if good else 401);self.end_headers();self.wfile.write(json.dumps({'ok':good,'poll':60}).encode())
def main(port):
    config={'racklive':{'url':f'http://127.0.0.1:{port}','token':token,'enabled':True}}
    state={'version':'test','uptime':100,'cameras':[{'id':'a','name':'Вход','url':'rtsp://192.0.2.1/main','user':'test','password':uuid.uuid4().hex,'online':True,'rec':{'state':'recording'}}],
           'disk':{'total':1000,'free':400},'settings':{'secret':token}}
    result=summary(state)
    check('формат agent.py',set(result)=={'status','summary','metrics','storage','services','sections'} and result['summary']['fw']=='test')
    check('метрики и камеры-сервисы',result['metrics'][0]['value']==1 and result['services'][0]['name']=='Вход' and result['storage']['volumes'][0]['used']==600)
    check('нет учётных данных',token not in json.dumps(result) and state['cameras'][0]['password'] not in json.dumps(result) and 'rtsp://' not in json.dumps(result))
    logs=[];pusher=Pusher(lambda:config,lambda:state,logs.append)
    check('POST Bearer JSON принят',pusher.test()[0] and calls[-1]['summary']['ip']=='127.0.0.1')
    config['racklive']['token']='wrong'
    check('неверный токен: понятная ошибка',pusher.test()==(False,'Неверный токен агента Rack Live'))
    config['racklive']['token']=token
    with patch('rackrec.racklive.urllib.request.OpenerDirector.open',side_effect=OSError(token)):
        check('сеть: секрет не раскрыт',not pusher.test()[0] and token not in str(logs))
    before=len(calls)
    try:
        pusher.start();pusher.start()
        end=time.monotonic()+2
        while len(calls)==before and time.monotonic()<end:time.sleep(.02)
    finally:pusher.stop()
    check('фоновая отправка и остановка',len(calls)==before+1 and not pusher._thread.is_alive())
    config['racklive']['enabled']=False;before=len(calls)
    pusher.start();time.sleep(.1);pusher.stop()
    check('выключенный не отправляет',len(calls)==before)
if __name__=='__main__':
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),RackLive);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:main(server.server_port)
    finally:server.shutdown();server.server_close();thread.join()
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
