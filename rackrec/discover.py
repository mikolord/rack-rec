"""Finding cameras and recorders on the network, and asking one of them for its real RTSP addresses.

Discovery (no login anywhere, nothing is changed on the devices):
  1. multicast «who is here» in the same segment: ONVIF WS-Discovery (all makers), Hikvision SADP (also tells whether the camera was activated),
     Dahua DHIP (experimental, see dhip());
  2. a polite scan of networks (TCP connect to a few camera ports, then RTSP OPTIONS / HTTP / ONVIF fingerprint) — reaches other VLANs, which multicast cannot.
     Gateways and x.x.x.1 are never touched: a router answers a burst of connections by locking the scanner out for ~15 minutes.
identify(): one device + a login typed by the owner -> ONVIF (the camera itself lists its streams) or, when ONVIF is closed, the makers' RTSP paths tried one by one.
A wrong password stops everything at once (cameras lock out after a few).
Only private addresses are ever touched."""
import base64, concurrent.futures, hashlib, ipaddress, json, os, re, socket, struct, subprocess, threading, time, urllib.error, urllib.request, uuid

from . import brands, onvif

KNOCK = (554, 80, 8000, 37777, 8080, 8554, 34567, 2020, 443, 8899)
RTSP_PORTS = (554, 8554)
IDENT_PORTS = (554, 8554, 80, 8080, 8899, 8000, 2020, 37777)
MAX_HOSTS = 1024
SKIP_IF = ('lo', 'docker', 'br-', 'veth', 'virbr', 'tun', 'tap', 'wg', 'tailscale', 'zt')


def private_ip(ip):
    try:
        a = ipaddress.ip_address(str(ip).strip())
    except ValueError:
        return False
    return a.version == 4 and a.is_private and not a.is_loopback and not a.is_link_local and not a.is_multicast


# ───────── where we are ─────────
def _addrs():
    """[(ifname, ip, prefix)] of this machine (docker bridges and tunnels skipped)"""
    out = []
    try:
        txt = subprocess.run(['ip', '-o', '-4', 'addr', 'show'], capture_output=True, timeout=3).stdout.decode()
        for line in txt.splitlines():
            m = re.match(r'\d+:\s+(\S+)\s+inet\s+(\d+\.\d+\.\d+\.\d+)/(\d+)', line)
            if m and not m.group(1).startswith(SKIP_IF) and private_ip(m.group(2)):
                out.append((m.group(1), m.group(2), int(m.group(3))))
    except Exception:
        pass
    return out


def own_ips():
    """every address of this machine: a NAS with four network cards must not list itself as a camera"""
    return {ip for _, ip, _ in _addrs()} | {n['ip'] for n in local_nets()}


def local_nets():
    """[{ifname, ip, cidr}] of this machine's real networks"""
    out = []
    for ifname, ip, plen in _addrs():
        # a wide mask (/16 on some NAS interfaces) would mean 65 000 addresses: search the /24 around our own address
        net = ipaddress.ip_network(f'{ip}/{max(plen, 24)}', strict=False)
        if not any(o['cidr'] == str(net) for o in out):
            out.append({'ifname': ifname, 'ip': ip, 'cidr': str(net)})
    if not out:                                           # no `ip` tool (Windows, minimal images): the address of the default route
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(('192.0.2.1', 9)); ip = s.getsockname()[0]; s.close()
            if private_ip(ip):
                out.append({'ifname': 'default', 'ip': ip, 'cidr': str(ipaddress.ip_network(ip + '/24', strict=False))})
        except OSError:
            pass
    return out


def gateways():
    gw = set()
    try:
        for line in open('/proc/net/route').read().splitlines()[1:]:
            f = line.split()
            if f[1] == '00000000':
                gw.add(socket.inet_ntoa(struct.pack('<L', int(f[2], 16))))
    except OSError:
        pass
    return gw


def arp_table():
    t = {}
    try:
        for line in open('/proc/net/arp').read().splitlines()[1:]:
            f = line.split()
            if len(f) >= 4 and f[3] != '00:00:00:00:00:00':
                t[f[0]] = f[3].lower()
    except OSError:
        pass
    return t


def parse_cidrs(arg):
    """text / list -> ([networks], error)"""
    if isinstance(arg, str):
        arg = [x for x in re.split(r'[,\s;]+', arg.strip()) if x]
    nets = []
    for x in arg or []:
        try:
            n = ipaddress.ip_network(x if '/' in x else x + '/24', strict=False)
        except ValueError:
            return None, f'«{x}» — это не сеть (пример: 192.168.10.0/24)'
        if n.version != 4 or not (n.is_private and not n.is_loopback and not n.is_link_local):
            return None, f'{x}: можно искать только в домашних сетях (192.168.x.x, 10.x.x.x, 172.16–31.x.x)'
        nets.append(n)
    nets = [n for n in dict.fromkeys(nets) if not any(n != o and n.subnet_of(o) for o in nets)]
    if sum(max(n.num_addresses - 2, 1) for n in nets) > MAX_HOSTS:
        return None, f'Слишком много адресов (не больше {MAX_HOSTS}): выбери сети поменьше'
    return nets, None


# ───────── multicast discovery ─────────
def _mcast_socket(ip, bind_port=0, group=None):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(('' if group and bind_port else ip, bind_port))
    except OSError:
        s.bind((ip, 0))
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip))
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    if group:
        try:
            s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, socket.inet_aton(group) + socket.inet_aton(ip))
        except OSError:
            pass
    return s


def _listen(s, wait):
    """-> [(data, (ip, port))] received during `wait` seconds"""
    out, end = [], time.time() + wait
    while time.time() < end:
        s.settimeout(max(0.05, end - time.time()))
        try:
            out.append(s.recvfrom(65535))
        except (socket.timeout, OSError):
            break
    return out


def ws_discovery(ips, wait=3.0):
    probe = ('<?xml version="1.0" encoding="UTF-8"?><e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing" '
             'xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" xmlns:dn="http://www.onvif.org/ver10/network/wsdl"><e:Header><w:MessageID>uuid:%s</w:MessageID>'
             '<w:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To><w:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action></e:Header>'
             '<e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body></e:Envelope>') % uuid.uuid4()
    found = {}
    for ip in ips:
        try:
            s = _mcast_socket(ip)
            s.sendto(probe.encode(), ('239.255.255.250', 3702))
            for data, addr in _listen(s, wait):
                it = parse_ws(data.decode('utf-8', 'ignore'))
                if it:
                    found[it['ip']] = it
            s.close()
        except OSError:
            continue
    return list(found.values())


def parse_ws(xml):
    xaddrs = re.search(r'<[\w:]*XAddrs>([^<]+)<', xml)
    if not xaddrs:
        return None
    for u in xaddrs.group(1).split():
        m = re.match(r'https?://(\d+\.\d+\.\d+\.\d+)(?::(\d+))?/', u)
        if m and private_ip(m.group(1)):
            scopes = (re.search(r'<[\w:]*Scopes[^>]*>([^<]*)<', xml) or [0, ''])[1]
            sc = lambda k: (re.search(r'onvif://www\.onvif\.org/%s/(\S+)' % k, scopes) or [0, ''])[1].replace('%20', ' ')
            return {'ip': m.group(1), 'onvif': int(m.group(2) or 80), 'model': sc('hardware') or sc('name'), 'name': sc('name'), 'source': 'onvif'}
    return None


def sadp(ips, wait=3.0):
    """Hikvision SADP: UDP multicast 239.255.255.250:37020, XML probe, XML answers (incl. «Activated»)."""
    probe = '<?xml version="1.0" encoding="utf-8"?><Probe><Uuid>%s</Uuid><Types>inquiry</Types></Probe>' % str(uuid.uuid4()).upper()
    found = {}
    for ip in ips:
        try:
            s = _mcast_socket(ip, 37020, '239.255.255.250')
            s.sendto(probe.encode(), ('239.255.255.250', 37020))
            for data, addr in _listen(s, wait):
                it = parse_sadp(data.decode('utf-8', 'ignore'))
                if it:
                    found[it['ip']] = it
            s.close()
        except OSError:
            continue
    return list(found.values())


def parse_sadp(xml):
    g = lambda t: (re.search(r'<%s>([^<]*)</%s>' % (t, t), xml) or [0, ''])[1].strip()
    ip = g('IPv4Address')
    if not private_ip(ip):
        return None
    act = g('Activated').lower()
    return {'ip': ip, 'mac': g('MAC').replace('-', ':').lower(), 'model': g('DeviceType') or g('DeviceDescription'), 'serial': g('DeviceSN'),
            'activated': (act == 'true') if act in ('true', 'false') else None, 'http': int(g('HttpPort') or 80), 'source': 'sadp',
            'brand': 'Hikvision', 'family': 'hikvision'}


def dhip(ips, wait=3.0):
    """Dahua DHIP «DHDiscover.search» (UDP multicast 239.255.255.251:37810). Experimental: written from the public description of the
    protocol; if a camera does not answer, the network scan below still finds it."""
    body = json.dumps({'method': 'DHDiscover.search', 'params': {'mac': '', 'uni': 1}}).encode()
    pkt = struct.pack('<I4sIIIIII', 0x20, b'DHIP', 0, 1, len(body), 0, len(body), 0) + body
    found = {}
    for ip in ips:
        try:
            s = _mcast_socket(ip)
            s.sendto(pkt, ('239.255.255.251', 37810))
            for data, addr in _listen(s, wait):
                it = parse_dhip(data)
                if it:
                    found[it['ip']] = it
            s.close()
        except OSError:
            continue
    return list(found.values())


def parse_dhip(data):
    try:
        j = json.loads(data[data.index(b'{'):].decode('utf-8', 'ignore').rsplit('}', 1)[0] + '}')
        p = j['params']['deviceInfo']
    except (ValueError, KeyError, TypeError):
        return None
    ip = (p.get('IPv4Address') or {}).get('IPAddress') or p.get('IPAddress') or ''
    if not private_ip(ip):
        return None
    return {'ip': ip, 'mac': (p.get('MAC') or '').lower(), 'model': p.get('DeviceType') or p.get('DeviceClass') or '', 'serial': p.get('SerialNo') or '',
            'activated': (p.get('Init') in (1, True, '1')) if 'Init' in p else None, 'http': int(p.get('HttpPort') or 80), 'source': 'dhip',
            'brand': 'Dahua', 'family': 'dahua'}


# ───────── fingerprints (no login) ─────────
def _open(ip, port, timeout=.5):
    try:
        socket.create_connection((ip, port), timeout).close()
        return True
    except OSError:
        return False


def http_probe(ip, port):
    scheme = 'https' if port == 443 else 'http'
    try:
        import ssl
        req = urllib.request.Request('%s://%s:%s/' % (scheme, ip, port), headers={'User-Agent': 'RackRec'})
        try:
            r = urllib.request.urlopen(req, timeout=3, context=ssl._create_unverified_context())
            code, h, body = r.status, r.headers, r.read(4000)
        except urllib.error.HTTPError as e:
            code, h, body = e.code, e.headers, e.read(4000)
        text = body.decode('utf-8', 'ignore')
        return {'code': code, 'server': h.get('Server', ''), 'auth': h.get('WWW-Authenticate', ''),
                'title': (re.search(r'<title>(.*?)</title>', text, re.I | re.S) or [0, ''])[1].strip()[:80], 'text': text.lower()}
    except Exception:
        return None


def _read_resp(s):
    buf = b''
    while b'\r\n\r\n' not in buf:
        d = s.recv(4096)
        if not d:
            break
        buf += d
        if len(buf) > 65536:
            break
    head, _, rest = buf.partition(b'\r\n\r\n')
    text = head.decode('latin-1')
    m = re.search(r'content-length:\s*(\d+)', text, re.I)
    n = min(int(m.group(1)), 65536) if m else 0
    while len(rest) < n:
        d = s.recv(4096)
        if not d:
            break
        rest += d
    return text, rest.decode('latin-1', 'ignore')


def rtsp_describe(ip, port, path, user='', pw='', timeout=3):
    """RTSP DESCRIBE with Basic/Digest login -> {code, codec, server}. code 200 = the stream exists and the login (if any) is right; 401 = needs/refuses the login; 404 = no such path"""
    url = 'rtsp://%s:%d%s' % (ip, port, path)
    out = {'code': 0, 'codec': '', 'server': ''}
    try:
        s = socket.create_connection((ip, port), timeout)
    except OSError:
        return out
    try:
        s.settimeout(timeout)

        def go(cseq, auth=''):
            s.sendall(('DESCRIBE %s RTSP/1.0\r\nCSeq: %d\r\nAccept: application/sdp\r\nUser-Agent: RackRec\r\n%s\r\n' % (url, cseq, auth)).encode())
            head, body = _read_resp(s)
            m = re.match(r'RTSP/1\.\d\s+(\d+)', head)
            return (int(m.group(1)) if m else 0), head, body
        code, head, body = go(1)
        if code == 401 and user:
            ch = re.search(r'^WWW-Authenticate:\s*(.+)$', head, re.I | re.M)
            ch = ch.group(1) if ch else ''
            if ch.lower().startswith('digest'):
                realm = (re.search(r'realm="([^"]*)"', ch) or [0, ''])[1]
                nonce = (re.search(r'nonce="([^"]*)"', ch) or [0, ''])[1]
                md5 = lambda x: hashlib.md5(x.encode()).hexdigest()
                resp = md5('%s:%s:%s' % (md5('%s:%s:%s' % (user, realm, pw)), nonce, md5('DESCRIBE:' + url)))
                auth = 'Authorization: Digest username="%s", realm="%s", nonce="%s", uri="%s", response="%s"\r\n' % (user, realm, nonce, url, resp)
            else:
                auth = 'Authorization: Basic %s\r\n' % base64.b64encode(('%s:%s' % (user, pw)).encode()).decode()
            code, head, body = go(2, auth)
        out['code'] = code
        m = re.search(r'^Server:\s*(.+)$', head, re.I | re.M)
        out['server'] = m.group(1).strip() if m else ''
        v = re.search(r'm=video.*?a=rtpmap:\d+\s+([A-Za-z0-9\-]+)/', body, re.S)
        out['codec'] = {'h265': 'h265', 'hevc': 'h265', 'h264': 'h264', 'jpeg': 'mjpeg', 'mjpeg': 'mjpeg'}.get(v.group(1).lower(), v.group(1).lower()) if v else ''
    except OSError:
        pass
    finally:
        s.close()
    return out


def rtsp_options(ip, port):
    try:
        with socket.create_connection((ip, port), 2) as s:
            s.settimeout(2)
            s.sendall(('OPTIONS rtsp://%s:%d/ RTSP/1.0\r\nCSeq: 1\r\nUser-Agent: RackRec\r\n\r\n' % (ip, port)).encode())
            head, _ = _read_resp(s)
            m = re.search(r'^Server:\s*(.+)$', head, re.I | re.M)
            return m.group(1).strip() if m else ''
    except OSError:
        return ''


def hik_activated(ip, port=80):
    try:
        r = urllib.request.urlopen('http://%s:%s/ISAPI/Security/activateStatus' % (ip, port), timeout=3).read().decode('utf-8', 'ignore')
        m = re.search(r'<activated>(true|false)</activated>', r, re.I)
        return m.group(1).lower() == 'true' if m else None
    except Exception:
        return None


def vendor_paths(ip, port):
    """a camera that does not name itself still answers its maker's own paths with 401 instead of 404 (a catch-all web page is not judged)"""
    def code(path):
        try:
            return urllib.request.urlopen('http://%s:%s%s' % (ip, port, path), timeout=3).status
        except urllib.error.HTTPError as e:
            return e.code
        except Exception:
            return 0
    if code('/rr-no-such-page-%d' % (os.getpid() % 1000)) not in (404, 401):
        return None
    if code('/ISAPI/Security/activateStatus') in (401, 200):
        return 'Hikvision', 'hikvision'
    if code('/cgi-bin/magicBox.cgi?action=getSystemInfo') == 401:
        return 'Dahua', 'dahua'
    return None


RECORDER_RE = re.compile(r'\b(NVR|DVR|XVR|HCVR|NVS|DS-7\d|DS-76|DS-77|DS-96|iDS-7|DHI-|HWN|HWD|TVR|NR\d|ER\d)', re.I)


def classify(ip, ports, mac=''):
    """-> one list item for this host. Never logs in."""
    it = {'ip': ip, 'mac': mac, 'ports': sorted(ports), 'brand': '', 'family': '', 'model': '', 'kind': 'camera', 'onvif': 0, 'login': 'unknown', 'activated': None, 'sources': ['scan']}
    web = next((p for p in (80, 8080, 443) if p in ports), 0)
    hp = http_probe(ip, web) if web else None
    rport = next((p for p in RTSP_PORTS if p in ports), 0)
    rs = rtsp_options(ip, rport) if rport else ''
    blob = ' '.join([(hp or {}).get('server', ''), (hp or {}).get('auth', ''), (hp or {}).get('title', ''), rs, (hp or {}).get('text', '')[:3000]]).lower()
    brand, family = brands.detect(blob, ports, mac)
    if not brand and web:
        vp = vendor_paths(ip, web)
        if vp:
            brand, family = vp
    it['brand'], it['family'] = brand, family
    it['onvif'] = onvif.find_port(ip, [p for p in onvif.PORTS if p in ports])
    if family == 'hikvision' and web:
        it['activated'] = hik_activated(ip, web)
    if rport:
        d = rtsp_describe(ip, rport, '/')['code']
        it['login'] = 'open' if d == 200 else 'password' if d in (401, 403) else 'unknown'
    if it['login'] == 'unknown' and hp and (hp['code'] in (401, 403) or hp['auth']):
        it['login'] = 'password'
    m = re.search(r'\b((?:DS|DH|IPC|NVR|DHI|XVR|HWN|UNV)-[A-Z0-9\-/]{4,30})', (hp or {}).get('title', '') + ' ' + (hp or {}).get('server', ''), re.I)
    it['model'] = m.group(1) if m else ''
    if it['model'] and RECORDER_RE.search(it['model']):
        it['kind'] = 'recorder'
    return it


# ───────── the search job ─────────
class Discover:
    def __init__(self, app):
        self.app = app
        self.lock = threading.Lock()
        self.job = {'running': False, 'phase': '', 'done': 0, 'total': 0, 'items': [], 'error': '', 'finished': 0, 'nets': []}
        self.stop_flag = False
        self.queued = None

    def status(self):
        with self.lock:
            j = dict(self.job)
            j['items'] = [dict(x) for x in self.job['items']]
        j['local'] = local_nets()
        return j

    def start(self, cidrs):
        local = local_nets()
        nets, err = parse_cidrs(cidrs or [n['cidr'] for n in local])
        if err:
            return err
        if not nets:
            return 'Не нашёл сети для поиска: впиши её вручную'
        with self.lock:
            if self.job['running']:
                # a search is already going (e.g. the automatic one): run again with these networks right after it
                self.queued = cidrs
                return None
            self.stop_flag = False
            self.job = {'running': True, 'phase': 'multicast', 'done': 0, 'total': 0, 'error': '', 'finished': 0, 'nets': [str(n) for n in nets],
                        'items': [dict(x, seen=False) for x in self.job['items']]}      # the old finds stay on screen until this search ends
        threading.Thread(target=self._run, args=(nets, [n['ip'] for n in local]), daemon=True).start()
        return None

    def stop(self):
        self.stop_flag = True

    def _merge(self, found):
        with self.lock:
            items = {x['ip']: x for x in self.job['items']}
            for f in found:
                cur = items.get(f['ip'])
                if cur:
                    cur['seen'] = True
                if not cur:
                    cur = {'ip': f['ip'], 'mac': '', 'ports': [], 'brand': '', 'family': '', 'model': '', 'kind': 'camera', 'onvif': 0, 'login': 'unknown', 'activated': None, 'sources': []}
                    items[f['ip']] = cur
                for k, v in f.items():
                    if k in ('source', 'sources'):
                        for s in ([v] if isinstance(v, str) else v):
                            if s not in cur['sources']:
                                cur['sources'].append(s)
                    elif k == 'ports':
                        cur['ports'] = sorted(set(cur['ports']) | set(v))
                    elif k == 'activated':
                        if v is not None:
                            cur[k] = v
                    elif k == 'kind':
                        if v == 'recorder' or not cur.get('kind'):
                            cur[k] = v
                    elif isinstance(v, str) and v and v != 'unknown':
                        if not cur.get(k) or cur.get(k) == 'unknown':
                            cur[k] = v
                    elif isinstance(v, int) and not isinstance(v, bool) and v and not cur.get(k):
                        cur[k] = v
            self.job['items'] = sorted(items.values(), key=lambda x: tuple(int(p) for p in x['ip'].split('.')))

    def _set(self, **kw):
        with self.lock:
            self.job.update(kw)

    def _run(self, nets, local_ips):
        try:
            self._set(phase='multicast')
            ips = local_ips or ['0.0.0.0']
            with concurrent.futures.ThreadPoolExecutor(3) as ex:
                for res in ex.map(lambda f: f(ips), (ws_discovery, sadp, dhip)):
                    self._merge(res)
            arp = arp_table()
            skip = gateways() | own_ips()
            hosts = []
            for n in nets:
                for h in (n.hosts() if n.num_addresses > 2 else [n.network_address]):
                    h = str(h)
                    if h.endswith('.1') or h in skip:
                        continue
                    hosts.append(h)
            self._set(phase='scan', total=len(hosts), done=0)

            def one(h):
                if self.stop_flag:
                    return
                try:
                    ports = [p for p in KNOCK if _open(h, p, .4)]
                    hit = set(ports) & {554, 8554, 37777, 8000, 34567, 2020}
                    web_onvif = [p for p in onvif.PORTS if p in ports]
                    if hit or (web_onvif and onvif.find_port(h, web_onvif)):
                        self._merge([classify(h, ports, arp.get(h, ''))])
                except Exception:
                    pass
                finally:
                    with self.lock:
                        self.job['done'] += 1
            with concurrent.futures.ThreadPoolExecutor(48) as ex:
                list(ex.map(one, hosts))
            self._fill_macs()
            with self.lock:
                if not self.stop_flag:          # what did not answer this time is gone
                    self.job['items'] = [x for x in self.job['items'] if x.get('seen', True)]
            self._set(phase='done', finished=int(time.time()))
        except Exception as e:
            self._set(error='Поиск не удался: %s' % e)
        finally:
            self._set(running=False)
            q, self.queued = self.queued, None
            if q is not None and not self.stop_flag:
                self.start(q)

    def mark(self, ip, **kw):
        with self.lock:
            for x in self.job['items']:
                if x['ip'] == ip:
                    x.update(kw)

    def _fill_macs(self):
        arp = arp_table()
        with self.lock:
            for x in self.job['items']:
                if not x.get('mac') and x['ip'] in arp:
                    x['mac'] = arp[x['ip']]
                if not x.get('brand') or not x.get('family'):
                    b, f = brands.detect('', x.get('ports') or (), x.get('mac') or '')
                    x['brand'], x['family'] = x.get('brand') or b, x.get('family') or f


# ───────── actions on a device ─────────
class CamError(Exception):
    pass


def check_new_password(pw):
    """the rule Hikvision/Dahua firmware enforce for a first password: 8–16 chars, at least two kinds (letters / digits / symbols)"""
    if not 8 <= len(pw) <= 16:
        return 'Пароль должен быть от 8 до 16 знаков'
    kinds = sum(bool(re.search(rx, pw)) for rx in (r'[a-z]', r'[A-Z]', r'\d', r'[^A-Za-z0-9]'))
    if kinds < 2:
        return 'Камера примет пароль только из двух видов знаков: буквы и цифры (или символы)'
    return ''


def hik_activate(ip, port, pw):
    """Hikvision ISAPI: set the first password of a camera that was never activated. Newer firmware wants an encrypted
    exchange (challenge) and refuses this plain request — then SADP is the way."""
    if not private_ip(ip):
        raise CamError('Нужен адрес из домашней сети')
    if hik_activated(ip, port) is not False:
        raise CamError('Камера уже активирована (или не отвечает как Hikvision)')
    body = ('<?xml version="1.0" encoding="UTF-8"?><ActivateInfo version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema"><password>%s</password></ActivateInfo>' % onvif.esc(pw)).encode()
    req = urllib.request.Request('http://%s:%s/ISAPI/System/activate' % (ip, port), body, {'Content-Type': 'application/xml'}, method='PUT')
    try:
        r = urllib.request.urlopen(req, timeout=10).read().decode('utf-8', 'ignore')
    except urllib.error.HTTPError as e:
        raise CamError('Камера не приняла активацию (код %s). У новых прошивок так нельзя: активируй программой SADP от Hikvision.' % e.code)
    except OSError as e:
        raise CamError('Камера не отвечает (%s)' % e)
    if 'ok' not in r.lower() and '<statusCode>1' not in r:
        raise CamError('Камера не приняла активацию: ' + re.sub(r'<[^>]+>', ' ', r).strip()[:100])


def reboot(ip, user, pw):
    """ONVIF SystemReboot with the camera's saved login"""
    if not private_ip(ip):
        raise CamError('Нужен адрес из домашней сети')
    port = onvif.find_port(ip, list(onvif.PORTS))
    if not port:
        raise CamError('Камера не отвечает по ONVIF: перезагрузи её из её веб-страницы')
    cam = onvif.Onvif(ip, port, user, pw)
    cam.sync_clock()
    try:
        cam.call('<tds:SystemReboot/>')
    except onvif.OnvifError as e:
        raise CamError(str(e))


# ───────── one device: its real streams ─────────
def identify(ip, user, pw, hint=None):
    """-> {ok, error, device:{manufacturer, model,...}, streams:[{name, url, codec, width, height, fps, verified}], login_wrong}"""
    if not private_ip(ip):
        return {'ok': False, 'error': 'Нужен адрес из домашней сети (192.168.x.x, 10.x.x.x, 172.16–31.x.x)'}
    hint = hint or {}
    res = {'ok': False, 'error': '', 'device': {}, 'streams': [], 'via': ''}
    extra = int(hint.get('port') or 0) if 0 < int(hint.get('port') or 0) < 65536 else 0       # an ONVIF port typed by the owner
    open_ports = [p for p in IDENT_PORTS + ((extra,) if extra and extra not in IDENT_PORTS else ()) if _open(ip, p, .6)]
    if not open_ports:
        res['error'] = 'Камера не отвечает: проверь адрес и что она включена и в той же сети'
        return res
    rport = next((p for p in RTSP_PORTS if p in open_ports), 554)

    # 1. ONVIF — the camera tells its own streams
    op = onvif.find_port(ip, ([extra] if extra in open_ports else []) + [p for p in onvif.PORTS if p in open_ports and p != extra])
    if op and user:
        cam = onvif.Onvif(ip, op, user, pw)
        try:
            cam.sync_clock()
            res['device'] = cam.info()
            for p in cam.profiles()[:16]:
                url = cam.stream_uri(p['token'])
                if url.startswith('rtsp'):
                    res['streams'].append({'name': p['name'] or p['token'], 'url': url, 'codec': p['codec'], 'width': p['width'], 'height': p['height'], 'fps': p['fps'], 'from': 'onvif'})
            res['via'] = 'onvif'
        except onvif.OnvifError as e:
            if 'логин' in str(e):
                res['error'] = str(e) + '. Попыток больше не делаю, чтобы камера не заблокировала вход.'
                res['loginWrong'] = True
                return res
    # 2. no ONVIF (or it is empty): the maker's own RTSP paths
    if not res['streams']:
        brand, family = hint.get('brand') or '', hint.get('family') or ''
        if not brand:
            c = classify(ip, open_ports)
            brand, family = c['brand'], c['family']
        res['device'].setdefault('manufacturer', brand)
        tried = 0
        for label, path in brands.candidates(brand, family):
            if tried >= 16:
                break
            tried += 1
            d = rtsp_describe(ip, rport, path, user, pw)
            if d['code'] == 200:
                res['streams'].append({'name': label, 'url': 'rtsp://%s:%d%s' % (ip, rport, path), 'codec': d['codec'], 'width': 0, 'height': 0, 'fps': 0, 'from': 'path', 'verified': True})
                if len(res['streams']) >= 2:
                    break
            elif d['code'] == 401 and user:
                res['error'] = 'Камера не приняла логин или пароль. Попыток больше не делаю, чтобы камера не заблокировала вход.'
                res['loginWrong'] = True
                return res
            elif d['code'] == 401 and not user:
                res['error'] = 'Камера просит логин и пароль: введи их'
                res['needLogin'] = True
                return res
            elif d['code'] == 0:
                break
        res['via'] = 'path'
    # 3. check the ONVIF addresses really play (and learn the codec)
    for s in res['streams']:
        if s.get('verified'):
            continue
        p = re.match(r'rtsp://[^/]+?(?::(\d+))?(/.*)?$', s['url'])
        d = rtsp_describe(ip, int(p.group(1) or rport) if p else rport, (p.group(2) or '/') if p else '/', user, pw)
        s['verified'] = d['code'] == 200
        if d['codec'] and not s['codec']:
            s['codec'] = d['codec']
    if res['streams']:
        res['ok'] = True
        res['streams'].sort(key=lambda s: -(s['width'] * s['height']))
    else:
        res['error'] = res['error'] or 'Камера отвечает, но потоков не нашёл. Если знаешь адрес потока, добавь камеру вручную по RTSP-ссылке.'
    return res
