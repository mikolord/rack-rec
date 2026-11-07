"""Read and configure camera clocks through ONVIF device management."""
import calendar
from contextlib import contextmanager
from datetime import datetime, timezone
import ipaddress
import re
import time
from . import onvif


@contextmanager
def _session(ip, user, pw):
    try:
        port = onvif.find_port(ip, onvif.PORTS)
        if not port: raise onvif.OnvifError('Нет ONVIF')
        client = onvif.Onvif(ip, port, user, pw)
        client.sync_clock()
        yield client
    except (onvif.OnvifError, ValueError, OSError):
        raise onvif.OnvifError('Не удалось прочитать или изменить время камеры') from None


def _text(body, name, default=''):
    return next((e.text or default for e in body.iter() if onvif.tag(e)==name), default)


def check(ip, user, pw):
    with _session(ip,user,pw) as client:
        before=time.time()
        body=client.call('<tds:GetSystemDateAndTime/>')
        after=time.time()
        utc=next((e for e in body.iter() if onvif.tag(e)=='UTCDateTime'),None)
        if utc is None: raise onvif.OnvifError('Камера не вернула время UTC')
        stamp=calendar.timegm(tuple(int(_text(utc,n)) for n in ('Year','Month','Day','Hour','Minute','Second')))
        return dict(camera=stamp, drift=stamp-(before+after)/2,
                    ntp=_text(body,'DateTimeType')=='NTP',tz=_text(body,'TZ'))


def _set_time(client, kind, tz, dt=None):
    utc=''
    if dt is not None:
        utc=(f'<tds:UTCDateTime><tt:Time><tt:Hour>{dt.hour}</tt:Hour><tt:Minute>{dt.minute}</tt:Minute>'
             f'<tt:Second>{dt.second}</tt:Second></tt:Time><tt:Date><tt:Year>{dt.year}</tt:Year>'
             f'<tt:Month>{dt.month}</tt:Month><tt:Day>{dt.day}</tt:Day></tt:Date></tds:UTCDateTime>')
    client.call(f'<tds:SetSystemDateAndTime><tds:DateTimeType>{kind}</tds:DateTimeType>'
                '<tds:DaylightSavings>false</tds:DaylightSavings><tds:TimeZone><tt:TZ>'+onvif.esc(tz)+
                '</tt:TZ></tds:TimeZone>'+utc+'</tds:SetSystemDateAndTime>')


def set_ntp(ip,user,pw,server='pool.ntp.org'):
    if not isinstance(server,str) or not re.fullmatch(r'[A-Za-z0-9:._-]{1,253}',server):
        raise ValueError('Неверный адрес сервера времени')
    try:
        address=ipaddress.ip_address(server)
        kind, tag=('IPv4','IPv4Address') if address.version==4 else ('IPv6','IPv6Address')
    except ValueError: kind,tag='DNS','DNSname'
    with _session(ip,user,pw) as client:
        current=client.call('<tds:GetSystemDateAndTime/>')
        client.call('<tds:SetNTP><tds:FromDHCP>false</tds:FromDHCP><tds:NTPManual><tt:Type>'+kind+
                    f'</tt:Type><tt:{tag}>'+onvif.esc(server)+f'</tt:{tag}></tds:NTPManual></tds:SetNTP>')
        _set_time(client,'NTP',_text(current,'TZ','UTC0'))


def set_now(ip,user,pw,tz='MSK-3'):
    if not isinstance(tz,str) or not tz or len(tz)>128 or any(ord(c)<32 for c in tz):
        raise ValueError('Неверный часовой пояс')
    with _session(ip,user,pw) as client:
        _set_time(client,'Manual',tz,datetime.now(timezone.utc))
