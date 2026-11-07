"""SSDP and DVRIP search using loopback UDP and HTTP stubs only."""
import http.server
import json
from pathlib import Path
import socket
import struct
import sys
import threading
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rackrec import discover_extra as extra
fails=[];packets=[]
def check(name,ok):
    print(('ok   ' if ok else 'FAIL ')+name)
    if not ok:fails.append(name)
class Description(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        self.send_response(200);self.end_headers();self.wfile.write(b'<root><device><deviceType>NetworkCamera</deviceType><modelName>Indoor</modelName><manufacturer>Test</manufacturer></device></root>')
def udp(response):
    sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);sock.bind(('127.0.0.1',0));sock.settimeout(2)
    def run():
        try:
            data,addr=sock.recvfrom(65507);packets.append(data)
            for payload in response:sock.sendto(payload,addr)
        except OSError:pass
        finally:sock.close()
    t=threading.Thread(target=run,daemon=True);t.start();return sock.getsockname()[1],t
def main(http_port):
    router=b'HTTP/1.1 200 OK\r\nSERVER: Router\r\nST: InternetGatewayDevice\r\n\r\n'
    camera=(f'HTTP/1.1 200 OK\r\nSERVER: UPnP\r\nLOCATION: http://127.0.0.1:{http_port}/device.xml\r\n\r\n').encode()
    port,thread=udp([router,camera,camera]);result=extra.ssdp(['127.0.0.1'],wait=.3,address='127.0.0.1',port=port);thread.join()
    check('SSDP: описание камеры, роутер исключён, без дублей',result==[dict(ip='127.0.0.1',model='Indoor',brand='Test',source='ssdp')])
    check('M-SEARCH и ST',packets[-1].startswith(b'M-SEARCH') and b'ST: ssdp:all' in packets[-1])
    payload=json.dumps({'Ret':100,'NetWork.NetCommon':{'HostIP':'0x0100007F','HostName':'IPC','MAC':'00-11-22-33-44-55'}}).encode()+b'\n\x00'
    reply=struct.pack('<BB2xIIBBHI',255,1,0,0,0,0,1531,len(payload))+payload
    port,thread=udp([b'bad',reply[:-1],reply,reply]);result=extra.xmeye(['127.0.0.1'],wait=.3,address='127.0.0.1',port=port,local_port=0);thread.join()
    check('XMEye: ответ и MAC',len(result)==1 and result[0]['ip']=='127.0.0.1' and result[0]['mac']=='00:11:22:33:44:55')
    request=struct.unpack('<BB2xIIBBHI',packets[-1])
    check('DVRIP: запрос 1530 без данных',request[0:2]==(255,1) and request[-2:]==(1530,0))
    check('hex IPv4 little-endian',extra._host_ip('0x010200C0')=='192.0.2.1')
    check('ложный IP ответа отклонён',extra._xmeye(reply,'192.0.2.2') is None)
    check('LOCATION не выпускает к чужому хосту',extra._description('http://192.0.2.1/x','127.0.0.1')=='')
    check('битые пакеты не роняют парсеры',extra._ssdp(b'garbage','127.0.0.1') is None and extra._xmeye(b'bad','127.0.0.1') is None)
if __name__=='__main__':
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Description);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:main(server.server_port)
    finally:server.shutdown();server.server_close();thread.join()
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: '+str(fails));sys.exit(bool(fails))
