"""ONVIF Media1 encoder configurations and validated persistent updates."""
import copy
from contextlib import contextmanager
import math
import xml.etree.ElementTree as ET
from . import onvif

TT='http://www.onvif.org/ver10/schema'
TRT='http://www.onvif.org/ver10/media/wsdl'


@contextmanager
def _session(ip,user,pw):
    try:
        port=onvif.find_port(ip,onvif.PORTS)
        if not port:raise onvif.OnvifError('Нет ONVIF')
        client=onvif.Onvif(ip,port,user,pw);client.sync_clock()
        yield client
    except onvif.OnvifError:
        raise onvif.OnvifError('Не удалось прочитать или изменить видео камеры') from None


def _text(node,name,default=''):
    return next((e.text or default for e in node.iter() if onvif.tag(e)==name),default)


def _num(node,name,default=0):
    try:return float(_text(node,name))
    except ValueError:return default


def _options(body):
    result={}
    for group in body.iter():
        codec=onvif.tag(group)
        if codec not in ('JPEG','H264','MPEG4','H265'):continue
        out=result.setdefault(codec.lower(),dict(resolutions=[],fps=[None,None],bitrate=[None,None],gop=[None,None]))
        for child in group.iter():
            tag=onvif.tag(child)
            if tag=='ResolutionsAvailable':
                resolution=[int(_num(child,'Width')),int(_num(child,'Height'))]
                if resolution not in out['resolutions']:out['resolutions'].append(resolution)
            for field,key in (('FrameRateRange','fps'),('BitrateRange','bitrate'),('GovLengthRange','gop')):
                if tag==field:out[key]=[_num(child,'Min'),_num(child,'Max')]
    return result


def _load(client):
    url=client.media_url()
    body=client.call('<trt:GetVideoEncoderConfigurations/>',url)
    configs=[]
    for node in body.iter():
        if onvif.tag(node)!='Configurations' or not node.get('token'):continue
        options=client.call('<trt:GetVideoEncoderConfigurationOptions><trt:ConfigurationToken>'+onvif.esc(node.get('token'))+
                            '</trt:ConfigurationToken></trt:GetVideoEncoderConfigurationOptions>',url)
        configs.append((node,_options(options)))
    return url,configs


def get(ip,user,pw):
    with _session(ip,user,pw) as client:
        _,configs=_load(client)
        result=[]
        for node,options in configs:
            codec=_text(node,'Encoding').lower()
            opt=copy.deepcopy(options.get(codec,dict(resolutions=[],fps=[None,None],bitrate=[None,None])))
            opt.pop('gop',None);opt['codecs']=list(options);opt['all']=copy.deepcopy(options)
            result.append(dict(token=node.get('token'),name=_text(node,'Name'),codec=codec,
                               width=int(_num(node,'Width')),height=int(_num(node,'Height')),
                               fps=_num(node,'FrameRateLimit'),bitrate=_num(node,'BitrateLimit'),
                               gop=int(_num(node,'GovLength')),options=opt))
        return result


def _child(node,name):
    found=next((e for e in node if onvif.tag(e)==name),None)
    return found if found is not None else ET.SubElement(node,f'{{{TT}}}{name}')


def set(ip,user,pw,token,width=None,height=None,fps=None,bitrate=None,codec=None,gop=None):
    with _session(ip,user,pw) as client:
        url,configs=_load(client)
        selected=next(((n,o) for n,o in configs if n.get('token')==token),None)
        if selected is None:raise ValueError('Профиль видео не найден')
        original,options=selected
        encoding=str(codec or _text(original,'Encoding')).lower().replace('-','')
        if encoding not in options:raise ValueError('Камера так не умеет: кодек')
        opt=options[encoding]
        w=int(_num(original,'Width')) if width is None else width
        h=int(_num(original,'Height')) if height is None else height
        if (width is not None or height is not None or codec is not None) and [w,h] not in opt['resolutions']:
            raise ValueError('Камера так не умеет: разрешение')
        for value,key,label in ((fps,'fps','частота кадров'),(bitrate,'bitrate','битрейт'),(gop,'gop','интервал ключевых кадров')):
            if value is None:continue
            limits=opt[key]
            if (not isinstance(value,(int,float)) or isinstance(value,bool) or not math.isfinite(value) or value!=int(value) or
                    limits[0] is None or not limits[0]<=value<=limits[1]):
                raise ValueError('Камера так не умеет: '+label)
        node=copy.deepcopy(original);node.tag=f'{{{TRT}}}Configuration'
        _child(node,'Encoding').text=encoding.upper()
        resolution=_child(node,'Resolution')
        _child(resolution,'Width').text=str(w);_child(resolution,'Height').text=str(h)
        rate=_child(node,'RateControl')
        for value,name in ((fps,'FrameRateLimit'),(bitrate,'BitrateLimit')):
            if value is not None:_child(rate,name).text=f'{value:g}'
        if codec is not None:
            for child in list(node):
                if onvif.tag(child) in ('H264','MPEG4','H265') and onvif.tag(child).lower()!=encoding:node.remove(child)
        if gop is not None:_child(_child(node,encoding.upper()),'GovLength').text=f'{gop:g}'
        # New elements must respect the Media1 schema sequence as well as its values.
        order={name:i for i,name in enumerate(('Name','UseCount','Encoding','Resolution','Quality','RateControl',
                                               'MPEG4','H264','Multicast','SessionTimeout','Extension'))}
        node[:]=sorted(node,key=lambda e:order.get(onvif.tag(e),len(order)))
        client.call('<trt:SetVideoEncoderConfiguration>'+ET.tostring(node,encoding='unicode')+
                    '<trt:ForcePersistence>true</trt:ForcePersistence></trt:SetVideoEncoderConfiguration>',url)
