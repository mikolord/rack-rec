"""Private-network camera maintenance through ONVIF and Dahua CGI."""
from contextlib import contextmanager
import errno
import ipaddress
from pathlib import Path
import socket
import urllib.parse
import urllib.request
from . import onvif


def _private(ip):
    try:
        address=ipaddress.IPv4Address(ip)
        if not address.is_private or address.is_multicast or address.is_unspecified:raise ValueError()
        return address
    except (ValueError,TypeError):raise ValueError('Нужен частный IPv4-адрес камеры') from None


@contextmanager
def _session(ip,user,pw):
    _private(ip)
    try:
        port=onvif.find_port(ip,onvif.PORTS)
        if not port:raise onvif.OnvifError('Нет ONVIF')
        client=onvif.Onvif(ip,port,user,pw);client.sync_clock()
        yield client
    except (onvif.OnvifError,OSError):
        raise onvif.OnvifError('Камера не выполнила команду: проверь связь и права пользователя') from None


def _text(node,name,default=''):
    return next((e.text or default for e in node.iter() if onvif.tag(e)==name),default)


def _network(client):
    body=client.call('<tds:GetNetworkInterfaces/>')
    node=next((e for e in body.iter() if onvif.tag(e)=='NetworkInterfaces'),None)
    if node is None:raise onvif.OnvifError('Камера не вернула сетевые настройки')
    dhcp=_text(node,'DHCP').lower() in ('true','1')
    config=next((e for e in node.iter() if onvif.tag(e)=='Config' and any(onvif.tag(c)=='DHCP' for c in e)),node)
    address=None
    for kind in (('FromDHCP','Manual','LinkLocal') if dhcp else ('Manual','FromDHCP','LinkLocal')):
        address=next((e for e in config.iter() if onvif.tag(e)==kind),None)
        if address is not None:break
    gateway=''
    try:gateway=_text(client.call('<tds:GetNetworkDefaultGateway/>'),'IPv4Address')
    except onvif.OnvifError:pass
    return dict(token=node.get('token',''),mac=_text(node,'HwAddress').lower(),dhcp=dhcp,
                ip=_text(address,'Address') if address is not None else '',
                prefix=int(_text(address,'PrefixLength','24')) if address is not None else 24,gateway=gateway)


def info(ip,user,pw):
    with _session(ip,user,pw) as client:
        result=client.info();result['mac']=_network(client)['mac'];return result


def network(ip,user,pw):
    with _session(ip,user,pw) as client:
        result=_network(client);result.pop('token');return result


def _occupied(ip):
    # A TCP refusal is a host response too. Never infer that a closed port means a free IP.
    for port in (80,554,443):
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as sock:
            sock.settimeout(.3)
            result=sock.connect_ex((ip,port))
            if result in (0,errno.ECONNREFUSED,10061):return True
    try:
        for line in Path('/proc/net/arp').read_text(encoding='ascii').splitlines()[1:]:
            fields=line.split()
            if fields[0]==ip and int(fields[2],16)&2:return True
    except (OSError,ValueError,IndexError):pass
    return False


def set_network(ip,user,pw,dhcp,ip_new='',prefix=24,gateway=''):
    current=_private(ip)
    if not isinstance(dhcp,bool):raise ValueError('DHCP должен быть включён или выключен')
    if not dhcp:
        address=_private(ip_new)
        if not isinstance(prefix,int) or isinstance(prefix,bool) or not 1<=prefix<=30:
            raise ValueError('Маска сети: от 1 до 30')
        net=ipaddress.IPv4Network((address,prefix),strict=False)
        if address in (net.network_address,net.broadcast_address):raise ValueError('Это адрес сети или широковещательный адрес')
        if gateway:
            gw=_private(gateway)
            if gw not in net or gw in (net.network_address,net.broadcast_address,address):
                raise ValueError('Шлюз должен быть в той же сети и отличаться от адреса камеры')
        if address != current and _occupied(str(address)):raise ValueError('Этот IP-адрес уже занят')
    with _session(ip,user,pw) as client:
        settings=_network(client)
        if not settings['token']:raise onvif.OnvifError('Камера не вернула номер интерфейса')
        ipv4='<tt:Enabled>true</tt:Enabled>'
        if not dhcp:ipv4+=f'<tt:Manual><tt:Address>{ip_new}</tt:Address><tt:PrefixLength>{prefix}</tt:PrefixLength></tt:Manual>'
        ipv4+='<tt:DHCP>'+str(dhcp).lower()+'</tt:DHCP>'
        body=client.call('<tds:SetNetworkInterfaces><tds:InterfaceToken>'+onvif.esc(settings['token'])+
                         '</tds:InterfaceToken><tds:NetworkInterface><tt:Enabled>true</tt:Enabled><tt:IPv4>'+ipv4+
                         '</tt:IPv4></tds:NetworkInterface></tds:SetNetworkInterfaces>')
        reboot_needed=_text(body,'RebootNeeded').lower() in ('true','1')
        if gateway and not dhcp:
            destination=client
            if ip_new != ip and not reboot_needed:
                destination=onvif.Onvif(ip_new,client.port,user,pw);destination.skew=client.skew
            destination.call('<tds:SetNetworkDefaultGateway><tds:IPv4Address>'+gateway+'</tds:IPv4Address></tds:SetNetworkDefaultGateway>')
        return {'reboot':reboot_needed}


def _users(client):
    body=client.call('<tds:GetUsers/>')
    return [dict(name=_text(e,'Username'),level=_text(e,'UserLevel','User')) for e in body.iter() if onvif.tag(e)=='User']


def users(ip,user,pw):
    with _session(ip,user,pw) as client:return _users(client)


def _dahua(ip,port,user,pw,name,new):
    manager=urllib.request.HTTPPasswordMgrWithDefaultRealm()
    base=f'http://{ip}:{port}'
    manager.add_password(None,base+'/',user,pw)
    opener=urllib.request.build_opener(urllib.request.HTTPDigestAuthHandler(manager),urllib.request.HTTPBasicAuthHandler(manager))
    query=urllib.parse.urlencode(dict(action='modifyPassword',name=name,pwd=new,pwdOld=pw))
    try:
        with opener.open(base+'/cgi-bin/userManager.cgi?'+query,timeout=8) as response:
            if response.read(1024).strip().lower()!=b'ok':raise OSError()
    except (OSError,ValueError):raise onvif.OnvifError('Камера Dahua не приняла смену пароля') from None


def set_password(ip,user,pw,name,new,family=''):
    if not isinstance(new,str) or len(new)<8:raise ValueError('Новый пароль: хотя бы 8 символов')
    with _session(ip,user,pw) as client:
        target=next((u for u in _users(client) if u['name']==name),None)
        if target is None:raise ValueError('Пользователь камеры не найден')
        try:
            client.call('<tds:SetUser><tds:User><tt:Username>'+onvif.esc(name)+'</tt:Username><tt:Password>'+onvif.esc(new)+
                        '</tt:Password><tt:UserLevel>'+onvif.esc(target['level'])+'</tt:UserLevel></tds:User></tds:SetUser>')
        except onvif.OnvifError:
            if family.lower()!='dahua':raise
            _dahua(ip,client.port,user,pw,name,new)


def reboot(ip,user,pw):
    with _session(ip,user,pw) as client:client.call('<tds:SystemReboot/>')
