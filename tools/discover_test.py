"""Discovery / identification against stubs: an RTSP server with Digest login and an ONVIF camera that really checks WS-Security.
    python tools/discover_test.py"""
import base64, hashlib, http.server, json, os, re, socket, socketserver, struct, sys, threading
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rackrec import brands, discover, onvif

fails = []


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


USER, PW = 'admin', 'p@ss w0rd'
md5 = lambda x: hashlib.md5(x.encode()).hexdigest()
ATTEMPTS = {'rtsp': 0}


class RTSP(socketserver.BaseRequestHandler):
    def handle(self):
        buf = b''
        try:
            while True:
                while b'\r\n\r\n' not in buf:
                    d = self.request.recv(4096)
                    if not d:
                        return
                    buf += d
                head, _, buf = buf.partition(b'\r\n\r\n')
                t = head.decode()
                m = re.match(r'(\w+) (\S+) RTSP', t)
                meth, url = m.group(1), m.group(2)
                path = url.split(':554', 1)[-1] if ':554' in url else '/' + url.split('/', 3)[-1]
                path = '/' + url.split('/', 3)[3] if url.count('/') >= 3 else '/'
                cseq = re.search(r'CSeq: (\d+)', t).group(1)
                if meth == 'OPTIONS':
                    self.request.sendall(f'RTSP/1.0 200 OK\r\nCSeq: {cseq}\r\nServer: Dahua Rtsp Server 3.0\r\n\r\n'.encode())
                    continue
                if path == '/open':
                    pass
                elif path.startswith('/cam/realmonitor') or path == '/stream1':
                    a = re.search(r'Authorization: Digest (.+)', t)
                    ok = False
                    if a:
                        f = dict(re.findall(r'(\w+)="([^"]*)"', a.group(1)))
                        exp = md5(f'{md5(f"{USER}:rr:{PW}")}:abc:{md5("DESCRIBE:" + f["uri"])}')
                        ok = f.get('username') == USER and f.get('response') == exp
                        ATTEMPTS['rtsp'] += 1
                    if not ok:
                        self.request.sendall(f'RTSP/1.0 401 Unauthorized\r\nCSeq: {cseq}\r\nWWW-Authenticate: Digest realm="rr", nonce="abc"\r\n\r\n'.encode())
                        continue
                else:
                    self.request.sendall(f'RTSP/1.0 404 Not Found\r\nCSeq: {cseq}\r\n\r\n'.encode())
                    continue
                sdp = 'v=0\r\nm=video 0 RTP/AVP 96\r\na=rtpmap:96 H264/90000\r\n'
                self.request.sendall(f'RTSP/1.0 200 OK\r\nCSeq: {cseq}\r\nContent-Type: application/sdp\r\nContent-Length: {len(sdp)}\r\n\r\n{sdp}'.encode())
        except OSError:
            pass


ONVIF_PORT = [0]


class Onvif(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers['Content-Length'])).decode()
        env = lambda b: ('<?xml version="1.0"?><s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" xmlns:tds="http://www.onvif.org/ver10/device/wsdl" '
                         'xmlns:tt="http://www.onvif.org/ver10/schema" xmlns:trt="http://www.onvif.org/ver10/media/wsdl"><s:Body>%s</s:Body></s:Envelope>' % b).encode()
        if 'GetSystemDateAndTime' in body:
            return self.out(200, env('<tds:GetSystemDateAndTimeResponse><tds:SystemDateAndTime><tt:UTCDateTime><tt:Time><tt:Hour>1</tt:Hour><tt:Minute>2</tt:Minute><tt:Second>3</tt:Second></tt:Time>'
                                     '<tt:Date><tt:Year>2020</tt:Year><tt:Month>1</tt:Month><tt:Day>1</tt:Day></tt:Date></tt:UTCDateTime></tds:SystemDateAndTime></tds:GetSystemDateAndTimeResponse>'))
        # everything else needs a valid WS-Security digest
        u = re.search(r'<Username>([^<]*)</Username>', body)
        ok = False
        if u:
            pw = re.search(r'<Password[^>]*>([^<]*)</Password>', body).group(1)
            nonce = base64.b64decode(re.search(r'<Nonce[^>]*>([^<]*)</Nonce>', body).group(1))
            created = re.search(r'<Created[^>]*>([^<]*)</Created>', body).group(1)
            ok = u.group(1) == USER and pw == base64.b64encode(hashlib.sha1(nonce + created.encode() + PW.encode()).digest()).decode()
        if not ok:
            return self.out(400, env('<s:Fault><s:Code><s:Value>s:Sender</s:Value><s:Subcode><s:Value>ter:NotAuthorized</s:Value></s:Subcode></s:Code><s:Reason><s:Text>Sender not Authorized</s:Text></s:Reason></s:Fault>'))
        if 'GetDeviceInformation' in body:
            return self.out(200, env('<tds:GetDeviceInformationResponse><tds:Manufacturer>Dahua</tds:Manufacturer><tds:Model>IPC-HFW1230</tds:Model><tds:FirmwareVersion>2.8</tds:FirmwareVersion><tds:SerialNumber>X1</tds:SerialNumber></tds:GetDeviceInformationResponse>'))
        if 'GetCapabilities' in body:      # camera names an internal address: the client must keep using the one it reached it by
            return self.out(200, env('<tds:GetCapabilitiesResponse><tds:Capabilities><tt:Media><tt:XAddr>http://10.99.99.99:%d/onvif/media_service</tt:XAddr></tt:Media></tds:Capabilities></tds:GetCapabilitiesResponse>' % ONVIF_PORT[0]))
        if 'GetProfiles' in body:
            def prof(tok, name, w, h):
                return ('<trt:Profiles token="%s"><tt:Name>%s</tt:Name><tt:VideoEncoderConfiguration><tt:Encoding>H264</tt:Encoding><tt:Resolution><tt:Width>%d</tt:Width><tt:Height>%d</tt:Height></tt:Resolution>'
                        '<tt:RateControl><tt:FrameRateLimit>25</tt:FrameRateLimit></tt:RateControl></tt:VideoEncoderConfiguration></trt:Profiles>' % (tok, name, w, h))
            return self.out(200, env('<trt:GetProfilesResponse>' + prof('p_sub', 'Sub', 640, 360) + prof('p_main', 'Main', 1920, 1080) + '<trt:Profiles token="audio"><tt:Name>A</tt:Name></trt:Profiles></trt:GetProfilesResponse>'))
        if 'GetStreamUri' in body:
            tok = re.search(r'<trt:ProfileToken>([^<]*)<', body).group(1)
            sub = '1' if tok == 'p_sub' else '0'
            return self.out(200, env('<trt:GetStreamUriResponse><trt:MediaUri><tt:Uri>rtsp://10.99.99.99:%d/cam/realmonitor?channel=1&amp;subtype=%s</tt:Uri></trt:MediaUri></trt:GetStreamUriResponse>' % (RTSP_PORT, sub)))
        self.out(400, env('<s:Fault><s:Reason><s:Text>nope</s:Text></s:Reason></s:Fault>'))

    def out(self, code, data):
        self.send_response(code)
        self.send_header('Content-Type', 'application/soap+xml')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class TS(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


rs = TS(('127.0.0.1', 0), RTSP); RTSP_PORT = rs.server_address[1]
os_ = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Onvif); ONVIF_PORT[0] = os_.server_address[1]
for s in (rs, os_):
    threading.Thread(target=s.serve_forever, daemon=True).start()

# ── parsers
ws = ('<s:Envelope><s:Body><d:ProbeMatches><d:ProbeMatch><d:Scopes>onvif://www.onvif.org/name/Front%20door onvif://www.onvif.org/hardware/DS-2CD2143</d:Scopes>'
      '<d:XAddrs>http://192.0.2.4:80/onvif/device_service http://[fe80::1]/x</d:XAddrs></d:ProbeMatch></d:ProbeMatches></s:Body></s:Envelope>')
w = discover.parse_ws(ws)
check('WS-Discovery: адрес, порт, модель', w and w['ip'] == '192.0.2.4' and w['onvif'] == 80 and w['model'] == 'DS-2CD2143' and w['name'] == 'Front door', str(w))
check('WS-Discovery: публичный адрес отброшен', discover.parse_ws(ws.replace('192.0.2.4', '8.8.8.8')) is None)
sd = discover.parse_sadp('<?xml version="1.0"?><ProbeMatch><Uuid>X</Uuid><DeviceType>DS-2CD2143G2-I</DeviceType><DeviceSN>S1</DeviceSN><IPv4Address>192.0.2.5</IPv4Address>'
                         '<MAC>44-19-b6-00-00-01</MAC><Activated>false</Activated><HttpPort>80</HttpPort></ProbeMatch>')
check('SADP: не активирована', sd and sd['ip'] == '192.0.2.5' and sd['activated'] is False and sd['mac'] == '44:19:b6:00:00:01' and sd['family'] == 'hikvision', str(sd))
body = json.dumps({'method': 'client.notifyDevInfo', 'params': {'deviceInfo': {'IPv4Address': {'IPAddress': '192.0.2.3'}, 'MAC': '3C:EF:8C:00:00:03', 'DeviceType': 'IPC-HFW', 'Init': 1, 'HttpPort': 80}}}).encode()
dh = discover.parse_dhip(struct.pack('<I4sIIIIII', 0x20, b'DHIP', 0, 0, len(body), 0, len(body), 0) + body)
check('DHIP: разбор ответа', dh and dh['ip'] == '192.0.2.3' and dh['activated'] is True and dh['family'] == 'dahua', str(dh))
check('DHIP: мусор не роняет', discover.parse_dhip(b'garbage') is None)
check('сети: чужая публичная отклонена', discover.parse_cidrs('8.8.8.0/24')[1] is not None)
check('сети: слишком много адресов', discover.parse_cidrs('10.0.0.0/8')[1] is not None)
check('сети: список разбирается', [str(n) for n in discover.parse_cidrs('192.0.2.0/24, 192.0.2.0/25')[0]] == ['192.0.2.0/24'])
check('марки: Dahua по портам', brands.detect('', (554, 37777)) == ('Dahua', 'dahua'))
check('марки: Imou — семейство Dahua', brands.detect('imou ipc') == ('Imou', 'dahua'))
c = brands.candidates('Imou', 'dahua')
check('пути: Dahua-путь первый, без дублей', c[0][1] == '/cam/realmonitor?channel=1&subtype=0' and len({p for _, p in c}) == len(c))
check('пути: у регистратора канал подставляется', brands.candidates('Hikvision', 'hikvision', 3)[0][1] == '/Streaming/Channels/301')

check('пароль активации: короткий отклонён', discover.check_new_password('Ab1') != '')
check('пароль активации: одни буквы отклонены', discover.check_new_password('abcdefghij') != '')
check('пароль активации: буквы+цифры подходят', discover.check_new_password('abcdefgh12') == '')

# ── RTSP with Digest
d = discover.rtsp_describe('127.0.0.1', RTSP_PORT, '/cam/realmonitor?channel=1&subtype=0')
check('RTSP без логина: 401', d['code'] == 401, str(d))
d = discover.rtsp_describe('127.0.0.1', RTSP_PORT, '/cam/realmonitor?channel=1&subtype=0', USER, PW)
check('RTSP с верным паролем: 200 и кодек', d['code'] == 200 and d['codec'] == 'h264', str(d))
d = discover.rtsp_describe('127.0.0.1', RTSP_PORT, '/cam/realmonitor?channel=1&subtype=0', USER, 'wrong')
check('RTSP с неверным паролем: 401', d['code'] == 401, str(d))
check('RTSP: нет такого пути — 404', discover.rtsp_describe('127.0.0.1', RTSP_PORT, '/nope', USER, PW)['code'] == 404)
check('RTSP: сервер назван', discover.rtsp_options('127.0.0.1', RTSP_PORT) == 'Dahua Rtsp Server 3.0')

# ── ONVIF
discover.private_ip = lambda ip: True
discover.IDENT_PORTS = (RTSP_PORT, ONVIF_PORT[0])
discover.RTSP_PORTS = (RTSP_PORT,)
onvif.PORTS = (ONVIF_PORT[0],)
check('ONVIF: порт найден без пароля', onvif.find_port('127.0.0.1', (ONVIF_PORT[0],)) == ONVIF_PORT[0])
o = onvif.Onvif('127.0.0.1', ONVIF_PORT[0], USER, 'wrong')
try:
    o.info(); bad = False
except onvif.OnvifError as e:
    bad = 'логин' in str(e)
check('ONVIF: неверный пароль — понятная ошибка', bad)

r = discover.identify('127.0.0.1', USER, PW)
check('identify: потоки от камеры (ONVIF)', r['ok'] and r['via'] == 'onvif' and len(r['streams']) == 2, str(r))
if r['ok']:
    s0 = r['streams'][0]
    check('identify: главный — самый большой', s0['width'] == 1920 and s0['fps'] == 25 and s0['codec'] == 'h264', str(s0))
    check('identify: адрес — тот, по которому дошли (не внутренний)', s0['url'].startswith('rtsp://127.0.0.1:%d/cam/realmonitor' % RTSP_PORT) and '10.99.99.99' not in json.dumps(r), s0['url'])
    check('identify: потоки проверены по RTSP', all(s['verified'] for s in r['streams']))
    check('identify: устройство названо', r['device']['model'] == 'IPC-HFW1230')
before = ATTEMPTS['rtsp']
r = discover.identify('127.0.0.1', USER, 'wrong')
check('identify: неверный пароль — стоп сразу, без перебора путей', r['ok'] is False and r.get('loginWrong') and ATTEMPTS['rtsp'] == before, str(r))
check('identify: публичный адрес запрещён', (setattr(discover, 'private_ip', lambda ip: False) or discover.identify('8.8.8.8', 'a', 'b'))['ok'] is False)
discover.private_ip = lambda ip: True

# ── without ONVIF: maker paths (Dahua RTSP answers /cam/realmonitor; ONVIF closed)
onvif.PORTS = (1,)
discover.IDENT_PORTS = (RTSP_PORT,)
r = discover.identify('127.0.0.1', USER, PW, {'brand': 'Dahua', 'family': 'dahua'})
check('identify без ONVIF: нашёл по пути марки', r['ok'] and r['via'] == 'path' and r['streams'][0]['url'].endswith('/cam/realmonitor?channel=1&subtype=0'), str(r))
before = ATTEMPTS['rtsp']
r = discover.identify('127.0.0.1', USER, 'wrong', {'brand': 'Dahua', 'family': 'dahua'})
check('identify без ONVIF: неверный пароль — стоп на первой попытке', r.get('loginWrong') and ATTEMPTS['rtsp'] - before <= 1, str(r))
r = discover.identify('127.0.0.1', '', '', {'brand': 'Dahua', 'family': 'dahua'})
check('identify без логина: просит ввести', r.get('needLogin'), str(r))

# ── the search job: a second request during a search is queued; old finds stay until the search ends, the vanished ones go
import time as _t
found = [{'ip': '198.51.100.2', 'source': 'onvif', 'model': 'X'}]
discover.ws_discovery = lambda ips, wait=3.0: list(found)
discover.sadp = discover.dhip = lambda ips, wait=3.0: []
discover._open = lambda ip, p, timeout=.5: False
discover.local_nets = lambda: [{'ifname': 'eth0', 'ip': '198.51.100.9', 'cidr': '198.51.100.0/29'}]
job = discover.Discover(None)


def wait_idle():
    for _ in range(100):
        if not job.status()['running'] and job.queued is None:
            return
        _t.sleep(.05)


job.start(['198.51.100.0/30']); job.start(['203.0.113.0/30'])
wait_idle()
st = job.status()
check('поиск: второй запрос не потерян, выполнен после первого', st['nets'] == ['203.0.113.0/30'] and st['phase'] == 'done', str(st['nets']))
check('поиск: находка на месте', [x['ip'] for x in st['items']] == ['198.51.100.2'])
found.clear()
job.start(['198.51.100.0/30']); wait_idle()
check('поиск: пропавшая камера убрана после нового поиска', job.status()['items'] == [])

print('\nВСЁ OK' if not fails else f'\nПРОВАЛЕНО: {len(fails)}: ' + '; '.join(fails))
sys.exit(1 if fails else 0)
