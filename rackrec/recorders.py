"""Group imported NVR channels by their real RTSP endpoint, without exposing
addresses to viewers. Standalone cameras belong to the local Viora server.
"""
import hmac
import ipaddress
import re
from urllib.parse import urlsplit

BRANDS = {'dahua': 'Dahua', 'tiandy': 'Tiandy', 'hikvision': 'Hikvision', 'xmeye': 'XMEye',
          'onvif': 'ONVIF', 'manual': 'Регистратор'}


def endpoint(cam):
    info = cam.get('nvr')
    if not isinstance(info, dict):
        return None
    try:
        host = str(ipaddress.ip_address(info['host']))
        url = urlsplit(cam['url'])
        if url.scheme in ('rtsp', 'rtsps') and url.hostname == host and url.username is None and url.password is None:
            return host, url.port or (322 if url.scheme == 'rtsps' else 554)
    except (ValueError, KeyError, TypeError):
        pass
    return None


def identity(cfg, cam):
    target = endpoint(cam)
    if not target:
        return 'local'
    key = ('nvr/%s/%s' % target).encode()
    return 'nvr-' + hmac.digest(cfg.data['secret'].encode(), key, 'sha256').hex()[:16]


def name(value, optional=False):
    if not isinstance(value, str) or re.search(r'[\x00-\x1f\x7f]', value) or len(value.strip()) > 48:
        raise ValueError('Название должно содержать до 48 знаков')
    if not optional and not value.strip():
        raise ValueError('Дай регистратору название')
    return value.strip()


def list_for(cfg, cameras):
    """Neither hidden channels nor recorders with no visible channels contribute."""
    objects = {}
    for c in cameras:
        rid = identity(cfg, c)
        if rid == 'local':
            s = cfg.data['settings']
            title = s.get('localRecorderName') or s.get('name') or 'Viora'
        else:
            info = c['nvr']
            title = info.get('name') or BRANDS.get(info.get('family'), 'Регистратор')
        objects.setdefault(rid, {'id': rid, 'name': title})
    used = set()
    for item in objects.values():
        base = item['name']
        n = 1
        while item['name'].casefold() in used:
            n += 1
            item['name'] = '%s %d' % (base, n)
        used.add(item['name'].casefold())
    return list(objects.values())


def set_import_name(existing, new, proposed):
    target = endpoint(new[0])
    same = [c for c in existing if target and endpoint(c) == target]
    # Adding channels later must never silently rename an existing recorder.
    saved = next((c['nvr']['name'] for c in same if c['nvr'].get('name')), '')
    title = saved or (proposed if not same else '')
    if title:
        for c in new:
            c['nvr']['name'] = title


def safe_access(cam):
    """A channel with a manually changed secondary host must not receive the
    credentials for a recorder. Reject the entire change, including the probe.
    """
    target = endpoint(cam)
    if not target:
        return False
    if not cam.get('sub'):
        return True
    return endpoint(dict(cam, url=cam['sub'])) == target
