"""Camera maintenance stub; no real camera settings are changed."""
import http.server
from pathlib import Path
import sys
import threading
from unittest.mock import patch
import uuid
import base64
import urllib.parse
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec import camadmin,onvif
from tools.ptz_test import Camera as Base,local,password,requests
fails=[]
reject_user=False
cgi=[]
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
def raises(fn):
    try:fn()
    except (ValueError,onvif.OnvifError):return True
    return False
class Camera(Base):
    def do_GET(self):
        expected='Basic '+base64.b64encode(('tester:'+password).encode()).decode()
        if self.headers.get('Authorization') != expected:
            self.send_response(401);self.send_header('WWW-Authenticate','Basic realm="camera"');self.end_headers();return
        cgi.append(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query))
        self.send_response(200);self.end_headers();self.wfile.write(b'OK')
    def out(self,body,code=200):
        if body=='<tptz:SetUserResponse/>' and reject_user:
            body='<s:Fault><s:Reason><s:Text>not supported</s:Text></s:Reason></s:Fault>'
        if body=='<tptz:GetNetworkInterfacesResponse/>':
            body=('<tds:GetNetworkInterfacesResponse><tds:NetworkInterfaces token="eth0"><tt:Info><tt:HwAddress>00:11:22:33:44:55</tt:HwAddress>'
                  '</tt:Info><tt:IPv4><tt:Config><tt:Manual><tt:Address>127.0.0.1</tt:Address><tt:PrefixLength>24</tt:PrefixLength>'
                  '</tt:Manual><tt:DHCP>false</tt:DHCP></tt:Config></tt:IPv4></tds:NetworkInterfaces></tds:GetNetworkInterfacesResponse>')
        if body=='<tptz:GetNetworkDefaultGatewayResponse/>':body='<tds:GetNetworkDefaultGatewayResponse><tds:NetworkGateway><tt:IPv4Address>127.0.0.254</tt:IPv4Address></tds:NetworkGateway></tds:GetNetworkDefaultGatewayResponse>'
        if body=='<tptz:GetUsersResponse/>':body='<tds:GetUsersResponse><tds:User><tt:Username>tester</tt:Username><tt:UserLevel>Administrator</tt:UserLevel></tds:User></tds:GetUsersResponse>'
        if body=='<tptz:SetNetworkInterfacesResponse/>':body='<tds:SetNetworkInterfacesResponse><tds:RebootNeeded>true</tds:RebootNeeded></tds:SetNetworkInterfacesResponse>'
        super().out(body,code)
def main():
    ip='127.0.0.1';user='tester'
    check('network: IPv4, маска, шлюз, MAC',camadmin.network(ip,user,password)==dict(dhcp=False,ip=ip,prefix=24,gateway='127.0.0.254',mac='00:11:22:33:44:55'))
    check('info: MAC',camadmin.info(ip,user,password)['mac']=='00:11:22:33:44:55')
    check('users: уровень без паролей',camadmin.users(ip,user,password)==[dict(name=user,level='Administrator')])
    with patch('rackrec.camadmin._occupied',return_value=False):
        check('set_network: перезагрузка требуется',camadmin.set_network(ip,user,password,False,'127.0.0.2')=={'reboot':True})
    with patch('rackrec.camadmin._occupied',return_value=True):
        check('занятый адрес отклонён',raises(lambda:camadmin.set_network(ip,user,password,False,'127.0.0.2')))
    check('чужой шлюз отклонён',raises(lambda:camadmin.set_network(ip,user,password,False,ip,24,'192.0.2.1')))
    with patch('rackrec.camadmin.ipaddress.IPv4Address',return_value=SimpleNamespace(is_private=False)):
        check('публичный IP отклонён',raises(lambda:camadmin.network('192.0.2.1',user,password)))
    new=uuid.uuid4().hex
    camadmin.set_password(ip,user,password,user,new)
    check('SetUser: пароль и прежний уровень',local(requests[-1][2],'Password').text==new and local(requests[-1][2],'UserLevel').text=='Administrator')
    with patch(__name__+'.reject_user',True):camadmin.set_password(ip,user,password,user,new,family='dahua')
    check('Dahua CGI после отказа ONVIF',cgi[-1]['pwd']==[new] and cgi[-1]['pwdOld']==[password] and cgi[-1]['name']==[user])
    camadmin.reboot(ip,user,password)
    check('SystemReboot',requests[-1][0]=='SystemReboot')
    check('неверный пароль',raises(lambda:camadmin.users(ip,user,'wrong')))
if __name__=='__main__':
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Camera);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        with patch.object(onvif,'PORTS',(server.server_port,)):main()
    finally:server.shutdown();server.server_close();thread.join()
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
