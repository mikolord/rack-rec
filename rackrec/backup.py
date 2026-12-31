"""Versioned settings backup; session and authentication secrets never travel."""
import copy
import json
import math
import re
import secrets
from . import ff

_FORMAT='rack-rec-backup'
_VERSION='1'
_NEVER={'auth','hash','salt','secret','epoch','iter'}


def _filtered(value,with_passwords):
    if isinstance(value,dict):
        return {k:_filtered(v,with_passwords) for k,v in value.items()
                if k.lower() not in _NEVER and (with_passwords or not re.search(r'password|passwd|token|^pw$',k,re.I))}
    if isinstance(value,list):return [_filtered(v,with_passwords) for v in value]
    return copy.deepcopy(value)


def export(store,with_passwords=False):
    with store.lock:
        cameras=copy.deepcopy(store.data.get('cameras',[]))
        for cam in cameras:
            # Repair any legacy embedded URL credentials before redaction.
            clean,user,pw=ff.normalize(cam.get('url'),cam.get('user',''),cam.get('password',''))
            cam.update(url=clean,user=user,password=pw)
            if cam.get('sub'):
                cam['sub']=ff.normalize(cam['sub'])[0]
        users=[{k:copy.deepcopy(u.get(k)) for k in ('name','role','cams')} for u in store.data.get('users',[])]
        settings=copy.deepcopy(store.data.get('settings',{}))
        webhook=settings.get('webhook')
        if isinstance(webhook,dict) and isinstance(webhook.get('headers'),dict):
            webhook['headers']=list(webhook['headers'].keys())     # header values are secrets: only the names travel
        data=dict(format=_FORMAT,version=_VERSION,cameras=cameras,settings=settings,users=users)
        return json.dumps(_filtered(data,with_passwords),ensure_ascii=False,allow_nan=False).encode('utf-8')


def _pairs(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError()
        result[key]=value
    return result


def _load(data):
    try:
        if not isinstance(data,(bytes,str)) or len(data)>10*1024*1024:raise ValueError()
        obj=json.loads(data,object_pairs_hook=_pairs,parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))
        if not isinstance(obj,dict) or set(obj)!={'format','version','cameras','settings','users'}:raise ValueError()
        if obj['format']!=_FORMAT or obj['version']!=_VERSION:raise ValueError()
        if not isinstance(obj['cameras'],list) or not isinstance(obj['users'],list) or not isinstance(obj['settings'],dict):raise ValueError()
        if len(obj['cameras'])>1024 or len(obj['users'])>1024:raise ValueError()
        addresses=set();names=set()
        for cam in obj['cameras']:
            if not isinstance(cam,dict) or not isinstance(cam.get('url'),str):raise ValueError()
            if any(k in cam for k in _NEVER):raise ValueError()
            for key in ('user','password','name','sub','id'):
                if key in cam and not isinstance(cam[key],str):raise ValueError()
            clean,user,pw=ff.normalize(cam['url'],cam.get('user',''),cam.get('password',''))
            if clean!=cam['url'] or clean in addresses:raise ValueError()
            addresses.add(clean)
            if cam.get('sub') and ff.normalize(cam['sub'])[0]!=cam['sub']:raise ValueError()
            if 'enabled' in cam and not isinstance(cam['enabled'],bool):raise ValueError()
            if cam.get('record','off') not in ('off','continuous','motion','schedule'):raise ValueError()
            if cam.get('transport','tcp') not in ('tcp','udp'):raise ValueError()
            audio=cam.get('audio')
            if audio is not None and not (audio in ('off','on') or (isinstance(audio,str) and len(audio)<=32)):
                raise ValueError()   # null = the camera stream has no sound; otherwise the audio codec name
            if 'audio_rec' in cam and not isinstance(cam['audio_rec'],bool):raise ValueError()
            for key,maximum in (('pre_rec',120),('post_rec',600)):
                if key in cam:
                    value=cam[key]
                    if isinstance(value,bool) or not isinstance(value,int) or not 0<=value<=maximum:raise ValueError()
            quota_gb=cam.get('quota_gb')
            if quota_gb is not None:
                if isinstance(quota_gb,bool) or not isinstance(quota_gb,(int,float)) or not math.isfinite(quota_gb) or not 0<quota_gb<=100000:raise ValueError()
            for key in ('codec','audio_codec'):
                if cam.get(key) is not None and (not isinstance(cam[key],str) or len(cam[key])>64):raise ValueError()
            for key,maximum in (('width',32768),('height',32768),('fps',240)):
                if key in cam:
                    value=cam[key]
                    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not 0<=value<=maximum:raise ValueError()
                    if key!='fps' and value!=int(value):raise ValueError()
            motion=cam.get('motion')
            if motion not in (None,False):
                if not isinstance(motion,dict):raise ValueError()
                sens=motion.get('sens',5)
                if isinstance(sens,bool) or not isinstance(sens,int) or not 1<=sens<=10:raise ValueError()
                masks=motion.get('mask',[])
                if not isinstance(masks,list) or len(masks)>64:raise ValueError()
                for rect in masks:
                    if not isinstance(rect,list) or len(rect)!=4 or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not 0<=v<=1 for v in rect):raise ValueError()
            schedule=cam.get('schedule')
            if schedule is not None:
                if not isinstance(schedule,dict) or schedule.get('default','off') not in ('off','continuous','motion'):raise ValueError()
                rules=schedule.get('rules',[])
                if not isinstance(rules,list) or len(rules)>1000:raise ValueError()
                for rule in rules:
                    if not isinstance(rule,dict) or rule.get('mode') not in ('off','continuous','motion'):raise ValueError()
                    if not isinstance(rule.get('days'),list) or any(type(d) is not int or not 0<=d<=6 for d in rule['days']):raise ValueError()
                    if any(not isinstance(rule.get(k),str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',rule[k]) for k in ('from','to')):raise ValueError()
        for user in obj['users']:
            if not isinstance(user,dict) or set(user)!={'name','role','cams'}:raise ValueError()
            name=user['name']
            if not isinstance(name,str) or not 2<=len(name)<=32 or not all(c.isalnum() or c in '._-' for c in name):raise ValueError()
            if name.casefold() in names or user['role'] not in ('admin','viewer'):raise ValueError()
            names.add(name.casefold())
            if user['cams'] is not None and (not isinstance(user['cams'],list) or any(not isinstance(c,str) for c in user['cams'])):raise ValueError()
        if any(k in obj['settings'] for k in _NEVER):raise ValueError()
        telegram=obj['settings'].get('telegram',{})
        if not isinstance(telegram,dict):raise ValueError()
        if 'token' in telegram and not isinstance(telegram['token'],str):raise ValueError()
        if 'enabled' in telegram and not isinstance(telegram['enabled'],bool):raise ValueError()
        chats=telegram.get('chats',[])
        if not isinstance(chats,list) or any(isinstance(c,bool) or not isinstance(c,(str,int)) for c in chats):raise ValueError()
        rules=obj['settings'].get('actionRules')
        if rules is not None:
            if not isinstance(rules,list) or len(rules)>50:raise ValueError()
            for rule in rules:
                if not isinstance(rule,dict):raise ValueError()
                name=rule.get('name','')
                if not isinstance(name,str) or len(name)>60:raise ValueError()
                if rule.get('trigger') not in ('motion','object','alarm','offline','online','system'):raise ValueError()
                acts=rule.get('actions')
                if not isinstance(acts,list) or not acts or len(acts)>10:raise ValueError()
                for act in acts:
                    if not isinstance(act,dict) or act.get('type') not in ('light','snapshot','bookmark','notify','ptz'):raise ValueError()
        return obj
    except (ValueError,TypeError,UnicodeError,KeyError,OverflowError,RecursionError):
        raise ValueError('Это не поддерживаемая резервная копия Rack Rec или файл повреждён') from None


def preview(data):
    obj=_load(data)
    creds=sum(bool(c.get('password')) for c in obj['cameras'])
    telegram=obj['settings'].get('telegram',{})
    if isinstance(telegram,dict):creds+=bool(telegram.get('token'))
    email=obj['settings'].get('email',{})
    if isinstance(email,dict):creds+=bool(email.get('password'))
    warnings=['Пароли пользователей не входят в копию; новые учётные записи нужно настроить отдельно'] if obj['users'] else []
    if creds:warnings.append('Копия содержит сохранённые пароли или токен Telegram')
    return dict(cameras=len(obj['cameras']),users=len(obj['users']),creds=creds,version=obj['version'],warnings=warnings)


def _merge(old,new):
    result=copy.deepcopy(old)
    for key,value in new.items():
        if key.lower() in _NEVER:continue
        result[key]=_merge(result.get(key,{}),value) if isinstance(value,dict) and isinstance(result.get(key,{}),dict) else copy.deepcopy(value)
    return result


def restore(store,data,replace=False):
    obj=_load(data)
    with store.lock:
        before=copy.deepcopy(store.data)
        try:
            original=store.data.get('cameras',[])
            by_url={c['url']:c for c in original}
            result=[] if replace else copy.deepcopy(original)
            ids={c['id'] for c in result};idmap={};added=skipped=0
            for cam in obj['cameras']:
                old=by_url.get(cam['url'])
                if old and not replace:
                    skipped+=1;idmap.setdefault(cam.get('id'),old['id']);continue
                imported=_merge(old or {},cam)
                cid=old['id'] if old else imported.get('id','')
                if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',cid) or cid in ids:
                    cid=secrets.token_hex(6)
                    while cid in ids:cid=secrets.token_hex(6)
                idmap.setdefault(cam.get('id'),cid);ids.add(cid);imported['id']=cid
                imported.setdefault('password','');result.append(imported);added+=1
            store.data['cameras']=result
            store.data['settings']=_merge(store.data.get('settings',{}),obj['settings'])
            # Existing credentials, roles and admins remain intact. New users require a new password.
            existing=store.data.setdefault('users',[])
            names={u['name'].casefold() for u in existing}
            for user in obj['users']:
                if user['name'].casefold() in names or user['role']=='admin':continue
                row=copy.deepcopy(user)
                if row['cams'] is not None:row['cams']=[idmap[c] for c in row['cams'] if c in idmap]
                row['auth']=None;row['epoch']=secrets.randbits(96)+1;existing.append(row);names.add(row['name'].casefold())
            store.save()
            return dict(added=added,skipped=skipped)
        except Exception:
            store.data=before
            raise
