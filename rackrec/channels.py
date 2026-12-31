"""NVR video profiles grouped into independent physical sources."""
import ipaddress
import re
from . import brands, ff, onvif


def _text(node,name,default=''):
    return next((e.text or default for e in node.iter() if onvif.tag(e)==name),default).strip()


def _host(ip):
    try:
        address=ipaddress.ip_address(ip)
        return f'[{address}]' if address.version==6 else str(address)
    except ValueError:raise ValueError('Неверный IP-адрес') from None


def channels(ip,user,pw):
    _host(ip)
    try:
        port=onvif.find_port(ip,onvif.PORTS)
        if not port:raise onvif.OnvifError('Нет ONVIF')
        client=onvif.Onvif(ip,port,user,pw);client.sync_clock()
        profiles=client.call('<trt:GetProfiles/>',client.media_url())
        groups={}
        for p in profiles.iter():
            if onvif.tag(p)!='Profiles' or not p.get('token'):continue
            source=next((e for e in p if onvif.tag(e)=='VideoSourceConfiguration'),None)
            encoder=next((e for e in p if onvif.tag(e)=='VideoEncoderConfiguration'),None)
            if source is None or encoder is None:continue
            token=_text(source,'SourceToken')
            if not token or _text(source,'Enabled').lower() in ('false','0'):continue
            width,height=int(_text(encoder,'Width','0')),int(_text(encoder,'Height','0'))
            codec=_text(encoder,'Encoding').lower().replace('-','')
            if not codec or width<=0 or height<=0:continue
            groups.setdefault(token,[]).append(dict(token=p.get('token'),width=width,height=height,codec=codec,
                                                     name=_text(source,'Name') or _text(p,'Name') or token))
        def natural(value):return [(0,int(x)) if x.isdigit() else (1,x.lower()) for x in re.split(r'(\d+)',value)]
        result=[]
        for ch,source in enumerate(sorted(groups,key=natural),1):
            options=sorted(groups[source],key=lambda p:p['width']*p['height'],reverse=True)
            streams=[]
            for profile in options:
                uri=client.stream_uri(profile['token'])
                if uri:
                    clean=ff.normalize(uri)[0]
                    if clean.startswith(('rtsp://','rtsps://')):streams.append((profile,clean))
            if not streams:continue
            main,url=streams[0]
            sub=next((u for _,u in reversed(streams) if u!=url),'')
            result.append(dict(ch=ch,source=source,name=main['name'],main=url,sub=sub,width=main['width'],height=main['height'],codec=main['codec']))
        return result
    except (onvif.OnvifError,OSError,ValueError):
        raise onvif.OnvifError('Не удалось получить каналы: проверь связь и логин регистратора') from None


def guess(ip,brand,family,count=16):
    host=_host(ip)
    if not isinstance(count,int) or isinstance(count,bool) or not 1<=count<=256:raise ValueError('Число каналов: от 1 до 256')
    result=[];seen=set()
    for ch in range(1,count+1):
        paths=brands.candidates(brand,family,ch)
        if not paths:continue
        main='rtsp://'+host+paths[0][1]
        sub=next(('rtsp://'+host+p for label,p in paths if label.startswith('Дополнительный')),'')
        if main in seen:continue
        seen.add(main);result.append(dict(ch=ch,main=main,sub=sub))
    return result
