"""Read-only SSDP and DVRIP LAN discovery, no login or address changes.

DVRIP wire reference: github.com/alexshpilkin/dvrip (io.py, packet.py, discover.py).
"""
import ipaddress
import json
import re
import socket
import struct
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

_HEADER=struct.Struct('<BB2xIIBBHI')
_CAMERA=re.compile(r'camera|networkvideo|onvif|surveillance|\bdvr\b|\bnvr\b|hikvision|dahua|xmeye',re.I)


def _private(value):
    try:
        ip=ipaddress.IPv4Address(value)
        return ip.is_private and not ip.is_multicast and not ip.is_unspecified
    except (ValueError,TypeError):return False


def _interfaces(ips):
    return list(dict.fromkeys(ip for ip in ips if _private(ip)))[:16]


def _listen(sock,wait):
    deadline=time.monotonic()+max(0,min(10,float(wait)))
    while time.monotonic()<deadline:
        sock.settimeout(max(.001,deadline-time.monotonic()))
        try:yield sock.recvfrom(65507)
        except OSError:break


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


def _description(location,peer):
    try:
        parsed=urllib.parse.urlsplit(location)
        # Never fetch an arbitrary location supplied by a discovery datagram.
        if parsed.scheme not in ('http','https') or parsed.hostname!=peer or parsed.username or parsed.password:return ''
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),_NoRedirect())
        with opener.open(location,timeout=1) as response:
            raw=response.read(65537)
        if len(raw)>65536:return ''
        return raw.decode('utf-8',errors='replace')
    except (OSError,ValueError):return ''


def _ssdp(data,peer):
    if not _private(peer):return None
    lines=data.decode('utf-8',errors='replace').splitlines()
    if not lines or not re.match(r'HTTP/1\.[01] 200\b',lines[0]):return None
    headers={}
    for line in lines[1:]:
        if ':' in line:
            key,value=line.split(':',1);headers[key.lower()]=value.strip()
    banner=headers.get('server','')+' '+headers.get('st','')
    description=_description(headers.get('location',''),peer) if headers.get('location') else ''
    if not _CAMERA.search(banner+' '+description):return None
    model=headers.get('server','')[:128];brand=''
    if description:
        try:
            root=ET.fromstring(description)
            def text(name):return next((e.text or '' for e in root.iter() if e.tag.rsplit('}',1)[-1]==name),'')
            model=text('modelName') or text('friendlyName') or model;brand=text('manufacturer')
        except ET.ParseError:pass
    if not brand:
        brand=next((b for b in ('Hikvision','Dahua','Axis','Xiongmai','Reolink','Hanwha') if b.lower() in banner.lower()),'')
    return dict(ip=peer,model=model[:128],brand=brand[:128],source='ssdp')


def ssdp(ips,wait=3.0,address='239.255.255.250',port=1900):
    found={}
    request=(f'M-SEARCH * HTTP/1.1\r\nHOST: {address}:{port}\r\nMAN: "ssdp:discover"\r\nMX: 2\r\nST: ssdp:all\r\n\r\n').encode()
    for ip in _interfaces(ips):
        try:
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
                sock.bind((ip,0));sock.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_IF,socket.inet_aton(ip))
                sock.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_TTL,2)
                sock.sendto(request,(address,port))
                # One bounded description fetch per host avoids repeated HTTP probes.
                seen=set()
                for data,(peer,_) in _listen(sock,wait):
                    if peer in seen:continue
                    row=_ssdp(data,peer)
                    if row:found[peer]=row;seen.add(peer)
        except (OSError,ValueError):continue
    return list(found.values())


def _host_ip(value):
    if isinstance(value,str) and value.lower().startswith('0x'):
        return socket.inet_ntoa(struct.pack('<I',int(value,16)))
    if isinstance(value,int):return socket.inet_ntoa(struct.pack('<I',value))
    return value


def _xmeye(data,peer):
    try:
        if not _private(peer) or len(data)<_HEADER.size:return None
        magic,version,session,sequence,parts,index,message,length=_HEADER.unpack_from(data)
        if magic!=255 or version not in (0,1) or message!=1531 or parts>1 or index!=0 or len(data)!=20+length:return None
        payload=json.loads(data[20:].rstrip(b'\r\n\x00'))
        if not isinstance(payload,dict) or payload.get('Ret')!=100:return None
        common=payload.get('NetWork.NetCommon',payload.get('NetCommon',{}))
        if not isinstance(common,dict):return None
        host=_host_ip(common.get('HostIP'))
        if host!=peer or not _private(host):return None
        model=common.get('DeviceType')
        if not isinstance(model,str):model=common.get('HostName','')
        mac=str(common.get('MAC','')).replace('-',':').lower()
        if not re.fullmatch(r'(?:[0-9a-f]{2}:){5}[0-9a-f]{2}',mac):mac=''
        return dict(ip=host,mac=mac,model=str(model)[:128],source='xmeye',brand='Xiongmai (XMEye)')
    except (ValueError,TypeError,OSError,struct.error):return None


def xmeye(ips,wait=3.0,address='255.255.255.255',port=34569,local_port=None,version=1):
    found={}
    if version not in (0,1):raise ValueError('Неверная версия DVRIP')
    request=_HEADER.pack(255,version,0,0,0,0,1530,0)
    for ip in _interfaces(ips):
        try:
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
                sock.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1)
                sock.bind((ip,port if local_port is None else local_port))
                sock.sendto(request,(address,port))
                for data,(peer,_) in _listen(sock,wait):
                    row=_xmeye(data,peer)
                    if row:found[peer]=row
        except (OSError,ValueError):continue
    return list(found.values())
