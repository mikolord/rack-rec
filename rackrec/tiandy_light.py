"""Tiandy day/night settings through the camera's own image interface."""
import threading
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

from . import onvif

PATH = '/CGI/Image/channels/1/irLight'
AUTO_MODES = ('inside', 'outside', 'self-adaptive', 'auto')
_lock = threading.RLock()
_auto_preference = {}


def _opener(client):
    base = 'http://%s:%s' % (client.ip, client.port)
    passwords = urllib.request.HTTPPasswordMgrWithDefaultRealm()
    passwords.add_password(None, base, client.user, client.pw)
    return base + PATH, urllib.request.build_opener(urllib.request.HTTPDigestAuthHandler(passwords),
                                                    urllib.request.HTTPBasicAuthHandler(passwords))


def _read(opener, url):
    try:
        with opener.open(url, timeout=7) as response:
            raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError('response too large')
        root = ET.fromstring(raw)
    except (urllib.error.URLError, OSError, ValueError, ET.ParseError) as e:
        raise onvif.OnvifError('Камера не отдала настройки Tiandy') from e
    mode = next((e for e in root.iter() if onvif.tag(e) == 'mode'), None)
    if onvif.tag(root) != 'IrLight' or mode is None:
        raise onvif.OnvifError('Камера не отдала режим Tiandy')
    return root, mode


def _standard(value):
    if value == 'color':
        return 'ON'
    if value == 'gray':
        return 'OFF'
    if value in AUTO_MODES:
        return 'AUTO'
    return ''


def _available(mode):
    options = (mode.get('opt') or '').split(',')
    choices = []
    if any(x in options for x in AUTO_MODES):
        choices.append('AUTO')
    if 'color' in options:
        choices.append('ON')
    if 'gray' in options:
        choices.append('OFF')
    return options, choices


def state(client):
    url, opener = _opener(client)
    _, mode = _read(opener, url)
    _, choices = _available(mode)
    current = _standard((mode.text or '').strip())
    if not current or not choices:
        return None
    if current == 'AUTO':
        with _lock:
            _auto_preference[(client.ip, client.port)] = (mode.text or '').strip()
    return {'mode': current, 'modes': choices}


def set_mode(client, target):
    with _lock:
        return _set_mode(client, target)


def _set_mode(client, target):
    url, opener = _opener(client)
    root, mode = _read(opener, url)
    options, choices = _available(mode)
    if target not in choices:
        raise onvif.OnvifError('Этот режим не поддерживается камерой Tiandy')
    previous = (mode.text or '').strip()
    key = (client.ip, client.port)
    if previous in AUTO_MODES:
        _auto_preference[key] = previous
    if _standard(previous) == target:
        return
    if target == 'AUTO':
        saved = _auto_preference.get(key)
        desired = saved if saved in options else next(x for x in AUTO_MODES if x in options)
    else:
        desired = 'color' if target == 'ON' else 'gray'
    mode.text = desired
    # Match the camera's own interface: discard read-only metadata, keep all settings.
    for element in root.iter():
        for key in ('opt', 'max', 'size', 'min', 'display'):
            element.attrib.pop(key, None)
    request = urllib.request.Request(url, data=ET.tostring(root, encoding='utf-8', xml_declaration=True),
                                     method='PUT', headers={'Content-Type': 'application/xml'})
    try:
        with opener.open(request, timeout=7) as response:
            response.read(65536)
    except (urllib.error.URLError, OSError) as e:
        raise onvif.OnvifError('Камера не приняла настройку Tiandy') from e
    _, observed = _read(opener, url)
    if (observed.text or '').strip() != desired:
        raise onvif.OnvifError('Камера не подтвердила смену режима Tiandy')
