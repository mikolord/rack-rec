"""Activation protocol stub: modern RSA challenge and legacy fallback, no real camera."""
import base64
import http.server
from pathlib import Path
import secrets
import sys
import threading
import xml.etree.ElementTree as ET
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec import activate
fails=[];state={'modern':False,'activated':False};calls=[]
password='Aa7'+secrets.token_hex(5)
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
class Camera(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def out(self,body,code=200):self.send_response(code);self.end_headers();self.wfile.write(body.encode())
    def do_GET(self):self.out('<ActivateStatus><Activated>'+str(state['activated']).lower()+'</Activated></ActivateStatus>')
    def do_POST(self):
        body=self.rfile.read(int(self.headers['Content-Length']));calls.append(('challenge',body))
        if not state['modern']:self.out('',404);return
        key=ET.fromstring(body).findtext('key');n=int(base64.b64decode(key),16)
        plain=b'0123456789abcdef0123456789abcdef';padding=bytes(secrets.randbelow(255)+1 for _ in range(128-len(plain)-3))
        block=b'\x00\x02'+padding+b'\x00'+plain
        encrypted=pow(int.from_bytes(block,'big'),65537,n).to_bytes(128,'big')
        result=base64.b64encode(encrypted.hex().encode()).decode();self.out('<Challenge><key>'+result+'</key></Challenge>')
    def do_PUT(self):
        body=self.rfile.read(int(self.headers['Content-Length']));calls.append(('activate',body))
        self.out('<ResponseStatus><statusCode>1</statusCode><statusString>OK</statusString></ResponseStatus>')
def main(port):
    activate.hikvision('127.0.0.1',port,password)
    check('сначала challenge, затем legacy', [kind for kind,_ in calls]==['challenge','activate'] and ET.fromstring(calls[-1][1]).find('{*}password').text==password)
    check('challenge без пароля',password.encode() not in calls[0][1])
    state['modern']=True;before=len(calls)
    try:activate.hikvision('127.0.0.1',port,password);ok=False
    except NotImplementedError as e:ok='AES128' in str(e) and password not in str(e)
    check('новый RSA разобран, AES честно не поддержан',ok and len(calls)==before+1 and calls[-1][0]=='challenge')
    state['activated']=True;before=len(calls)
    try:activate.hikvision('127.0.0.1',port,password);ok=False
    except ValueError:ok=True
    check('активированную не меняем',ok and len(calls)==before)
    try:activate.dahua('127.0.0.1',port,password);ok=False
    except NotImplementedError as e:ok=password not in str(e)
    check('Dahua: понятный NotImplementedError',ok)
    try:activate.hikvision('127.0.0.1',port,'short');ok=False
    except ValueError:ok=True
    check('слабый пароль не отправляется',ok)
if __name__=='__main__':
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Camera);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:main(server.server_port)
    finally:server.shutdown();server.server_close();thread.join()
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
