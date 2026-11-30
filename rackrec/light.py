"""Night mode and lights of a camera over ONVIF (Claude):
- day / night / auto: the IR-cut filter of the Imaging service (IrCutFilter ON = day colour, OFF = night b/w, AUTO);
- lights: PTZ «auxiliary commands» the camera lists itself (Hikvision/Tiandy/Dahua name them tt:Light|On, tt:IRLamp|On,
  tt:Wiper|On …) and relay outputs (some cameras wire a white light or a siren to a relay).
Nothing is guessed: only what the camera reports is offered."""
import contextlib, re, time
from . import onvif, tiandy_light

IMG = 'http://www.onvif.org/ver20/imaging/wsdl'
PTZ = 'http://www.onvif.org/ver20/ptz/wsdl'
IRCUT = ('AUTO', 'ON', 'OFF')


@contextlib.contextmanager
def session(ip, user, pw):
    port = onvif.find_port(ip, onvif.PORTS)
    if not port:
        raise onvif.OnvifError('Камера не отвечает по ONVIF')
    c = onvif.Onvif(ip, port, user, pw)
    c.sync_clock()
    yield c


def _xaddr(client, category):
    try:
        b = client.call('<tds:GetCapabilities><tds:Category>%s</tds:Category></tds:GetCapabilities>' % category)
    except onvif.OnvifError:
        return ''
    for e in b.iter():
        if onvif.tag(e) == category:
            x = next((a.text for a in e.iter() if onvif.tag(a) == 'XAddr' and a.text), '')
            return client._fix(x) if x else ''
    return ''


def _source(client):
    b = client.call('<trt:GetVideoSources/>', client.media_url())
    return next((e.get('token') for e in b.iter() if onvif.tag(e) == 'VideoSources' and e.get('token')), '')


def _profile(client):
    b = client.call('<trt:GetProfiles/>', client.media_url())
    return next((e.get('token') for e in b.iter() if onvif.tag(e) == 'Profiles' and e.get('token')), '')


AUX_NAMES = [(r'irlamp|infrared|\bir\b', 'ИК-подсветка'), (r'white|light|lamp|led|illum', 'Подсветка'),
             (r'wiper', 'Дворник'), (r'washer', 'Омыватель'), (r'alarm|siren|audio', 'Сирена')]


def aux_label(cmd):
    """'tt:Light|On' -> ('Подсветка', 'on')"""
    low = cmd.lower()
    name = next((n for rx, n in AUX_NAMES if re.search(rx, low)), cmd.split(':')[-1].split('|')[0])
    state = 'on' if re.search(r'\|on\b|on$', low) else 'off' if re.search(r'\|off\b|off$', low) else ''
    return name, state


def state(ip, user, pw):
    """-> {ircut: {mode, modes}|None, aux: [{cmd, name, state}], relays: [{token, mode}]}"""
    out = {'ircut': None, 'aux': [], 'relays': []}
    with session(ip, user, pw) as c:
        img = _xaddr(c, 'Imaging')
        src = ''
        try:
            src = _source(c)
        except onvif.OnvifError:
            pass
        if img and src:
            try:
                b = c.call('<timg:GetImagingSettings xmlns:timg="%s"><timg:VideoSourceToken>%s</timg:VideoSourceToken></timg:GetImagingSettings>' % (IMG, onvif.esc(src)), img)
                mode = next((e.text.strip().upper() for e in b.iter() if onvif.tag(e) == 'IrCutFilter' and e.text), '')
                modes = []
                try:
                    o = c.call('<timg:GetOptions xmlns:timg="%s"><timg:VideoSourceToken>%s</timg:VideoSourceToken></timg:GetOptions>' % (IMG, onvif.esc(src)), img)
                    modes = [e.text.strip().upper() for e in o.iter() if onvif.tag(e) == 'IrCutFilterModes' and e.text]
                except onvif.OnvifError:
                    pass
                if mode or modes:
                    out['ircut'] = {'mode': mode, 'modes': [m for m in IRCUT if m in (modes or IRCUT)]}
            except onvif.OnvifError:
                pass
        if out['ircut']:
            try:
                if 'tiandy' in c.info().get('manufacturer', '').lower():
                    vendor_state = tiandy_light.state(c)
                    if vendor_state:
                        out['ircut'] = vendor_state
            except onvif.OnvifError:
                pass
        ptz = _xaddr(c, 'PTZ')
        if ptz:
            try:
                b = c.call('<tptz:GetNodes xmlns:tptz="%s"/>' % PTZ, ptz)
                seen = set()
                for e in b.iter():
                    if onvif.tag(e) == 'AuxiliaryCommands' and e.text and e.text.strip() not in seen:
                        cmd = e.text.strip()[:64]
                        seen.add(cmd)
                        name, st = aux_label(cmd)
                        out['aux'].append({'cmd': cmd, 'name': name, 'state': st})
            except onvif.OnvifError:
                pass
        try:
            b = c.call('<tds:GetRelayOutputs/>')
            for e in b.iter():
                if onvif.tag(e) == 'RelayOutputs' and e.get('token'):
                    out['relays'].append({'token': e.get('token')[:64], 'mode': next((x.text for x in e.iter() if onvif.tag(x) == 'Mode' and x.text), '')})
        except onvif.OnvifError:
            pass
    return out


def set_ircut(ip, user, pw, mode):
    if mode not in IRCUT:
        raise ValueError('Режим: AUTO | ON | OFF')
    with session(ip, user, pw) as c:
        try:
            vendor = 'tiandy' in c.info().get('manufacturer', '').lower()
            vendor_state = tiandy_light.state(c) if vendor else None
        except onvif.OnvifError:
            vendor_state = None
        if vendor_state:
            tiandy_light.set_mode(c, mode)
            return
        img, src = _xaddr(c, 'Imaging'), _source(c)
        if not img or not src:
            raise onvif.OnvifError('Камера не даёт менять изображение по ONVIF')
        c.call('<timg:SetImagingSettings xmlns:timg="%s"><timg:VideoSourceToken>%s</timg:VideoSourceToken>'
               '<timg:ImagingSettings><tt:IrCutFilter>%s</tt:IrCutFilter></timg:ImagingSettings>'
               '<timg:ForcePersistence>true</timg:ForcePersistence></timg:SetImagingSettings>' % (IMG, onvif.esc(src), mode), img)
        # Some devices acknowledge the write but silently keep the previous mode.
        observed = ''
        for attempt in range(3):
            if attempt:
                time.sleep(0.4)
            try:
                state = c.call('<timg:GetImagingSettings xmlns:timg="%s"><timg:VideoSourceToken>%s</timg:VideoSourceToken></timg:GetImagingSettings>' % (IMG, onvif.esc(src)), img)
                observed = next((e.text.strip().upper() for e in state.iter() if onvif.tag(e) == 'IrCutFilter' and e.text), '')
                if observed == mode:
                    return
            except onvif.OnvifError:
                continue
        raise onvif.OnvifError('Камера приняла команду, но не подтвердила смену режима день/ночь')


def aux(ip, user, pw, cmd):
    if not cmd or len(cmd) > 64:
        raise ValueError('Неверная команда')
    with session(ip, user, pw) as c:
        ptz = _xaddr(c, 'PTZ')
        if not ptz:
            raise onvif.OnvifError('У камеры нет таких команд')
        c.call('<tptz:SendAuxiliaryCommand xmlns:tptz="%s"><tptz:ProfileToken>%s</tptz:ProfileToken><tptz:AuxiliaryData>%s</tptz:AuxiliaryData></tptz:SendAuxiliaryCommand>'
               % (PTZ, onvif.esc(_profile(c)), onvif.esc(cmd)), ptz)


def relay(ip, user, pw, token, on):
    if not token or len(token) > 64:
        raise ValueError('Неверное реле')
    with session(ip, user, pw) as c:
        c.call('<tds:SetRelayOutputState><tds:RelayOutputToken>%s</tds:RelayOutputToken><tds:LogicalState>%s</tds:LogicalState></tds:SetRelayOutputState>'
               % (onvif.esc(token), 'active' if on else 'inactive'))
