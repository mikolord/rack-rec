"""Access configuration and outbound status, confined to a local mock."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
import secrets
import threading
from srvtest import TestServer


class Receiver(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.server.body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.path = self.path
        self.server.correct = self.headers['Authorization'] == 'Bearer ' + self.server.expected
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"ok":true}')


def check(name, value):
    assert value, name
    print('ok', name)


with HTTPServer(('127.0.0.1', 0), Receiver) as collector, TestServer() as server:
    collector.expected = secrets.token_urlsafe(24)
    threading.Thread(target=collector.serve_forever, daemon=True).start()
    url = 'http://127.0.0.1:' + str(collector.server_port)
    body = dict(enabled=False, url=url, token=collector.expected, publicUrl='https://viora.example.org')
    route = '/api/connections'
    check('connections require admin',server.call('GET',route,anon=True)[0]==401)
    check('no outbound by default',not server.call('GET',route)[1]['enabled'])
    check('public link must be HTTPS',server.call('PUT',route,dict(body,publicUrl=url))[0]==400)
    status, cfg = server.call('PUT',route,body)
    check('agent secret hidden',status==200 and cfg['hasToken'] and 'token' not in cfg)
    check('explicit status test',server.call('POST',route+'/test',cfg)[1]['ok'] and collector.path=='/api/agent' and collector.correct)
    check('minimal payload',all(x not in json.dumps(collector.body) for x in ('rtsp://',collector.expected,'password')))
    check('address returned to administrator',server.call('GET','/api/state')[1]['settings']['publicUrl']==body['publicUrl'])
    cid = server.call('POST','/api/cameras',{'name':'Garden','url':'demo://play'})[1]['camera']['id']
    share = server.call('POST','/api/shares',{'cam':cid,'from':50,'to':75})[1]
    check('public origin on archive shares',share['publicUrl']==body['publicUrl'] and share['url'].startswith('/s/'))
    check('never transfer token when changing origin',server.call('PUT',route,dict(cfg, url=url+'1',enabled=True))[0]==400)
    check('disable and clear',not server.call('PUT',route,{'enabled':False,'token':''})[1]['hasToken'])
    collector.shutdown()
