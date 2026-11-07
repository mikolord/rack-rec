"""ONVIF client (SOAP, WS-Security digest) — enough to ask a camera/recorder who it is and what RTSP streams it has.
Adapted from Rack Live's rackd/cameras.py (read-only reference). Only the standard library."""
import base64, calendar, hashlib, html, os, re, time, urllib.error, urllib.request
import xml.etree.ElementTree as ET

NS = {'s': 'http://www.w3.org/2003/05/soap-envelope'}
PORTS = (80, 8080, 8000, 8899, 2020, 5000, 8999, 10080)


class OnvifError(Exception):
    pass


def esc(s):
    return html.escape(str(s), quote=True)


def tag(e):
    return e.tag.rsplit('}', 1)[-1]


def _security(user, pw, skew):
    nonce = os.urandom(16)
    created = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() + skew))
    digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + pw.encode()).digest()).decode()
    return ('<s:Header><Security s:mustUnderstand="1" xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd">'
            '<UsernameToken><Username>%s</Username><Password Type="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest">%s</Password>'
            '<Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary">%s</Nonce>'
            '<Created xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd">%s</Created></UsernameToken></Security></s:Header>'
            % (esc(user), digest, base64.b64encode(nonce).decode(), created))


def soap(url, body, user='', pw='', skew=0, timeout=6):
    head = _security(user, pw, skew) if user else ''
    xml = ('<?xml version="1.0" encoding="utf-8"?><s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" xmlns:tds="http://www.onvif.org/ver10/device/wsdl" '
           'xmlns:tt="http://www.onvif.org/ver10/schema" xmlns:trt="http://www.onvif.org/ver10/media/wsdl">%s<s:Body>%s</s:Body></s:Envelope>' % (head, body))
    req = urllib.request.Request(url, xml.encode('utf-8'), {'Content-Type': 'application/soap+xml; charset=utf-8'})
    try:
        raw = urllib.request.urlopen(req, timeout=timeout).read()
    except urllib.error.HTTPError as e:
        raw = e.read()
        if e.code in (401, 403) and b'Fault' not in raw:
            raise OnvifError('Камера не пускает: неверный логин или пароль')
    except (urllib.error.URLError, OSError) as e:
        raise OnvifError('Камера не отвечает (%s)' % getattr(e, 'reason', e))
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        raise OnvifError('Камера ответила не по стандарту ONVIF')
    b = next((e for e in root if tag(e) == 'Body'), None)
    if b is None:
        raise OnvifError('Камера ответила не по стандарту ONVIF')
    f = next((e for e in b if tag(e) == 'Fault'), None)
    if f is not None:
        text = ' '.join(t.text or '' for t in f.iter() if tag(t) in ('Text', 'Value')).lower()
        if 'authorized' in text:
            raise OnvifError('Камера не пускает: неверный логин или пароль (или у пользователя нет прав)')
        raise OnvifError('Камера отказала: ' + (text.strip()[:140] or 'ошибка'))
    return b


class Onvif:
    def __init__(self, ip, port, user='', pw=''):
        self.ip, self.port, self.user, self.pw = ip, port, user, pw
        self.url = 'http://%s:%s/onvif/device_service' % (ip, port)
        self.skew = 0
        self._media = None

    def sync_clock(self):
        """cameras refuse a login when their clock differs from ours: read theirs first (this call needs no login)"""
        try:
            b = soap(self.url, '<tds:GetSystemDateAndTime/>', timeout=4)
            u = next((e for e in b.iter() if tag(e) == 'UTCDateTime'), None)
            if u is not None:
                g = lambda n: int(next((x.text for x in u.iter() if tag(x) == n), 0) or 0)
                self.skew = calendar.timegm((g('Year'), g('Month'), g('Day'), g('Hour'), g('Minute'), g('Second'), 0, 0, 0)) - time.time()
        except OnvifError:
            pass

    def call(self, body, url=None, timeout=7):
        return soap(url or self.url, body, self.user, self.pw, self.skew, timeout)

    def info(self):
        b = self.call('<tds:GetDeviceInformation/>')
        g = lambda n: next((e.text or '' for e in b.iter() if tag(e) == n), '').strip()
        return {'manufacturer': g('Manufacturer'), 'model': g('Model'), 'firmware': g('FirmwareVersion'), 'serial': g('SerialNumber')}

    def _fix(self, url):
        """a camera may name its internal address in links: keep talking to the one we reached it by"""
        m = re.match(r'^((?:https?|rtsp)://)(?:[^/@]*@)?([^/:]+)(:\d+)?(/.*)?$', url or '')
        return '%s%s%s%s' % (m.group(1), self.ip, m.group(3) or '', m.group(4) or '') if m else url

    def media_url(self):
        if not self._media:
            b = self.call('<tds:GetCapabilities><tds:Category>Media</tds:Category></tds:GetCapabilities>')
            x = next((e.text for e in b.iter() if tag(e) == 'XAddr' and e.text), '')
            self._media = self._fix(x) if x else 'http://%s:%s/onvif/media_service' % (self.ip, self.port)
        return self._media

    def profiles(self):
        """-> [{token, name, codec, width, height, fps}]"""
        b = self.call('<trt:GetProfiles/>', self.media_url())
        out = []
        for p in b.iter():
            if tag(p) != 'Profiles' or not p.get('token'):
                continue
            g = lambda n: next((e.text or '' for e in p.iter() if tag(e) == n), '').strip()
            if not g('Encoding'):
                continue                                  # an audio-only or metadata profile
            out.append({'token': p.get('token'), 'name': g('Name'), 'codec': g('Encoding').lower().replace('-', ''),
                        'width': int(g('Width') or 0), 'height': int(g('Height') or 0), 'fps': int(float(g('FrameRateLimit') or 0))})
        return out

    def stream_uri(self, token):
        b = self.call('<trt:GetStreamUri><trt:StreamSetup><tt:Stream>RTP-Unicast</tt:Stream><tt:Transport><tt:Protocol>RTSP</tt:Protocol></tt:Transport></trt:StreamSetup>'
                      '<trt:ProfileToken>%s</trt:ProfileToken></trt:GetStreamUri>' % esc(token), self.media_url())
        return self._fix(next((e.text for e in b.iter() if tag(e) == 'Uri' and e.text), ''))


def find_port(ip, ports=PORTS, timeout=.6):
    """the port where ONVIF answers (GetSystemDateAndTime needs no login), or 0"""
    import socket
    for p in ports:
        try:
            socket.create_connection((ip, p), timeout).close()
        except OSError:
            continue
        try:
            soap('http://%s:%s/onvif/device_service' % (ip, p), '<tds:GetSystemDateAndTime/>', timeout=3)
            return p
        except OnvifError as e:
            if 'не пускает' in str(e):                   # answered, wants a login even for the time: ONVIF anyway
                return p
    return 0
