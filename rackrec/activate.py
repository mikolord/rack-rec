"""Camera activation: legacy Hikvision and modern RSA capability detection.

Modern Hikvision activation also needs AES, which is outside the stdlib-only runtime.
Reference: Hikvision ISAPI developer guide, Direct Activation; xunlbz/hikvision auto_active.py.
"""
import base64
import ipaddress
import math
import secrets
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET


def _validate(ip,port,password):
    try:
        address=ipaddress.IPv4Address(ip)
        if not address.is_private or address.is_multicast or address.is_unspecified:raise ValueError()
        if type(port) is not int or not 1<=port<=65535:raise ValueError()
    except (ValueError,TypeError):raise ValueError('Нужен частный IPv4-адрес и правильный порт') from None
    if (not isinstance(password,str) or not 8<=len(password)<=16 or any(ord(c)<32 for c in password)
            or sum((any(c.islower() for c in password),any(c.isupper() for c in password),
                    any(c.isdigit() for c in password),any(not c.isalnum() for c in password)))<2):
        raise ValueError('Пароль: 8–16 знаков, хотя бы два вида букв, цифр или символов')


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


def _request(ip,port,path,method='GET',body=None):
    try:
        req=urllib.request.Request(f'http://{ip}:{port}{path}',body,{'Content-Type':'application/xml'},method=method)
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),_NoRedirect())
        with opener.open(req,timeout=10) as response:return response.status,response.read(65536)
    except urllib.error.HTTPError as exc:
        code=exc.code;exc.close();return code,b''
    except (OSError,ValueError):raise ValueError('Камера не ответила на запрос активации') from None


def _prime(n):
    for p in (2,3,5,7,11,13,17,19,23,29,31,37):
        if n%p==0:return n==p
    d=n-1;s=0
    while d%2==0:s+=1;d//=2
    for _ in range(32):
        x=pow(secrets.randbelow(n-3)+2,d,n)
        if x in (1,n-1):continue
        for _ in range(s-1):
            x=pow(x,2,n)
            if x==n-1:break
        else:return False
    return True


def _rsa_key():
    def prime():
        while True:
            value=secrets.randbits(512)|(1<<511)|1
            if math.gcd(value-1,65537)==1 and _prime(value):return value
    while True:
        p,q=prime(),prime();n=p*q
        if p!=q and n.bit_length()==1024:return n,pow(65537,-1,(p-1)*(q-1))


def _decrypt(encoded,n,d):
    try:
        raw=base64.b64decode(encoded,validate=True)
        if len(raw)==256:raw=bytes.fromhex(raw.decode('ascii'))
        if len(raw)!=128 or int.from_bytes(raw,'big')>=n:raise ValueError()
        block=pow(int.from_bytes(raw,'big'),d,n).to_bytes(128,'big')
        separator=block.find(b'\x00',2)
        if not block.startswith(b'\x00\x02') or separator<10:raise ValueError()
        return block[separator+1:]
    except (ValueError,UnicodeError):raise ValueError('Камера вернула неверный RSA challenge') from None


def hikvision(ip,port,password):
    _validate(ip,port,password)
    status,body=_request(ip,port,'/SDK/activateStatus')
    if status==200:
        try:
            root=ET.fromstring(body)
            if any(e.tag.rsplit('}',1)[-1]=='Activated' and (e.text or '').lower()=='true' for e in root.iter()):
                raise ValueError('Камера уже активирована')
        except ET.ParseError:raise ValueError('Камера вернула непонятный статус активации') from None
    n,d=_rsa_key()
    key=base64.b64encode(f'{n:0256x}'.encode()).decode()
    code,response=_request(ip,port,'/ISAPI/Security/challenge','POST',f'<PublicKey><key>{key}</key></PublicKey>'.encode())
    if code==200:
        try:
            root=ET.fromstring(response)
            encrypted=next(e.text for e in root.iter() if e.tag.rsplit('}',1)[-1]=='key' and e.text)
        except (ET.ParseError,StopIteration):raise ValueError('Камера не вернула RSA challenge') from None
        _decrypt(encrypted,n,d)
        raise NotImplementedError('Новая активация Hikvision требует AES128: активируй камеру через SADP или её веб-страницу')
    if code not in (400,401,403,404,405,501):raise ValueError('Камера отказала в обмене ключами активации')
    root=ET.Element('ActivateInfo',version='2.0',xmlns='http://www.isapi.org/ver20/XMLSchema')
    ET.SubElement(root,'password').text=password
    code,response=_request(ip,port,'/ISAPI/System/activate','PUT',ET.tostring(root,encoding='utf-8'))
    try:
        root=ET.fromstring(response)
        success=any((e.tag.rsplit('}',1)[-1]=='statusCode' and (e.text or '').strip()=='1') or
                    (e.tag.rsplit('}',1)[-1]=='statusString' and (e.text or '').lower()=='ok') for e in root.iter())
    except ET.ParseError:success=False
    if code!=200 or not success:raise ValueError('Камера не приняла активацию: используй SADP или её веб-страницу')


def dahua(ip,port,password):
    _validate(ip,port,password)
    raise NotImplementedError('Инициализация Dahua требует зашифрованного обмена: используй ConfigTool или веб-страницу камеры')
