"""ONVIF PTZ operations with bounded movement and per-camera serialization."""
from contextlib import contextmanager
import math
import threading
import time
import urllib.parse
import weakref

from . import ff, onvif

PTZ_NS = 'http://www.onvif.org/ver20/ptz/wsdl'
_locks = weakref.WeakValueDictionary()
_guard = threading.Lock()


class PTZError(onvif.OnvifError):
    pass


@contextmanager
def _session(ip, user, pw):
    with _guard:
        lock = _locks.get(ip)
        if lock is None:
            lock = threading.RLock()
            _locks[ip] = lock
    with lock:
        try:
            port = onvif.find_port(ip, onvif.PORTS)
            if not port:
                raise PTZError('Камера не отвечает по ONVIF')
            client = onvif.Onvif(ip, port, user, pw)
            client.sync_clock()
            yield client
        except PTZError:
            raise
        except onvif.OnvifError as exc:
            # SOAP fault text is untrusted and may contain even a truncated password.
            if 'не пускает' in str(exc):
                raise PTZError('Камера не пускает: неверный логин или пароль') from None
            raise PTZError('Камера не выполнила команду PTZ') from None
        except (OSError, ValueError):
            raise PTZError('Камера не отвечает или вернула неверный ответ PTZ') from None


def _call(client, name, content='', url=None):
    return client.call(f'<tptz:{name} xmlns:tptz="{PTZ_NS}">{content}</tptz:{name}>', url)


def _endpoint(client):
    body = client.call('<tds:GetCapabilities><tds:Category>PTZ</tds:Category></tds:GetCapabilities>')
    for element in body.iter():
        if onvif.tag(element) != 'PTZ':
            continue
        address = next((e.text for e in element.iter() if onvif.tag(e) == 'XAddr' and e.text), '')
        if address:
            parsed = urllib.parse.urlsplit(address)
            if parsed.scheme not in ('http', 'https'):
                raise PTZError('Камера вернула неверный адрес PTZ')
            # Keep the address we reached, even if XAddr advertises an internal host or credentials.
            host = f'[{client.ip}]' if ':' in client.ip else client.ip
            port = parsed.port or (443 if parsed.scheme == 'https' else 80)
            return urllib.parse.urlunsplit((parsed.scheme, f'{host}:{port}', parsed.path, parsed.query, ''))
    return None


def _required_endpoint(client):
    endpoint = _endpoint(client)
    if not endpoint:
        raise PTZError('Камера не поддерживает поворот')
    return endpoint


def _profile(token):
    if not isinstance(token, str) or not token or len(token) > 512:
        raise PTZError('Не выбран профиль камеры')
    return '<tptz:ProfileToken>' + onvif.esc(token) + '</tptz:ProfileToken>'


def ptz_info(ip, user, pw):
    with _session(ip, user, pw) as client:
        endpoint = _endpoint(client)
        empty = dict(ptz=False, token='', presets=[])
        if not endpoint:
            return empty
        nodes = _call(client, 'GetNodes', url=endpoint)
        if not any(onvif.tag(e) in ('PTZNode', 'PTZNodes') for e in nodes.iter()):
            return empty
        profiles = client.profiles()
        if not profiles:
            return empty
        token = profiles[0]['token']
        presets = []
        try:
            response = _call(client, 'GetPresets', _profile(token), endpoint)
            for preset in response.iter():
                if onvif.tag(preset) == 'Preset' and preset.get('token'):
                    name = next((e.text or '' for e in preset.iter() if onvif.tag(e) == 'Name'), '')
                    presets.append(dict(token=preset.get('token'), name=name))
        except onvif.OnvifError:
            pass  # Presets are optional and some cameras reject this request.
        result = dict(ptz=True, token=token, presets=presets)
        spaces = {onvif.tag(e) for e in nodes.iter() if onvif.tag(e).endswith('Space')}
        if spaces:
            result['pan_tilt'] = any('PanTilt' in name for name in spaces)
        for space in nodes.iter():
            if onvif.tag(space) != 'AbsoluteZoomPositionSpace':
                continue
            try:
                bounds = next(e for e in space.iter() if onvif.tag(e) == 'XRange')
                minimum = float(next(e.text for e in bounds if onvif.tag(e) == 'Min'))
                maximum = float(next(e.text for e in bounds if onvif.tag(e) == 'Max'))
                if math.isfinite(minimum) and math.isfinite(maximum) and maximum > minimum:
                    result['zoom_range'] = [minimum, maximum]
                    break
            except (StopIteration, ValueError, TypeError):
                continue
        return result


def zoom_status(ip, user, pw, token, bounds):
    profile = _profile(token)
    with _session(ip, user, pw) as client:
        response = _call(client, 'GetStatus', profile, _required_endpoint(client))
        position = next((e for e in response.iter() if onvif.tag(e) == 'Position'), None)
        zoom = next((e for e in position.iter() if onvif.tag(e) == 'Zoom'), None) if position is not None else None
        try:
            value = float(zoom.get('x'))
            if not math.isfinite(value):
                raise ValueError()
            return max(0, min(1, (value - bounds[0]) / (bounds[1] - bounds[0])))
        except (AttributeError, TypeError, ValueError, ZeroDivisionError):
            raise PTZError('Камера не сообщает положение зума') from None


def zoom_absolute(ip, user, pw, token, bounds, value):
    try:
        value = float(value)
        if not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError()
    except (ValueError, TypeError, OverflowError):
        raise PTZError('Неверное положение зума') from None
    target = bounds[0] + (bounds[1] - bounds[0]) * value
    with _session(ip, user, pw) as client:
        _call(client, 'AbsoluteMove', _profile(token) +
              f'<tptz:Position><tt:Zoom x="{target:.6f}"/></tptz:Position>', _required_endpoint(client))


def move(ip, user, pw, token, x, y, zoom=0, seconds=.5):
    try:
        x, y, zoom, seconds = map(float, (x, y, zoom, seconds))
    except (TypeError, ValueError, OverflowError):
        raise PTZError('Неверная скорость или длительность движения') from None
    if (not all(math.isfinite(v) for v in (x, y, zoom, seconds))
            or any(abs(v) > 1 for v in (x, y, zoom)) or not 0 < seconds <= 10):
        raise PTZError('Скорость: от -1 до 1, длительность: до 10 секунд')
    profile = _profile(token)
    with _session(ip, user, pw) as client:
        endpoint = _required_endpoint(client)
        _call(client, 'ContinuousMove', profile +
              f'<tptz:Velocity><tt:PanTilt x="{x:g}" y="{y:g}"/>'
              f'<tt:Zoom x="{zoom:g}"/></tptz:Velocity><tptz:Timeout>PT{seconds:g}S</tptz:Timeout>', endpoint)
        try:
            time.sleep(seconds)
        finally:
            _call(client, 'Stop', profile + '<tptz:PanTilt>true</tptz:PanTilt><tptz:Zoom>true</tptz:Zoom>', endpoint)


def goto_preset(ip, user, pw, token, preset):
    profile = _profile(token)
    if not isinstance(preset, str) or not preset or len(preset) > 512:
        raise PTZError('Не выбран пресет')
    with _session(ip, user, pw) as client:
        _call(client, 'GotoPreset', profile + '<tptz:PresetToken>' + onvif.esc(preset) + '</tptz:PresetToken>',
              _required_endpoint(client))


def set_preset(ip, user, pw, token, name):
    profile = _profile(token)
    if not isinstance(name, str) or not name.strip() or len(name) > 128:
        raise PTZError('Укажи имя пресета до 128 символов')
    with _session(ip, user, pw) as client:
        response = _call(client, 'SetPreset', profile + '<tptz:PresetName>' + onvif.esc(name) + '</tptz:PresetName>',
                         _required_endpoint(client))
        result = next((e.text for e in response.iter() if onvif.tag(e) == 'PresetToken' and e.text), None)
        if not result:
            raise PTZError('Камера не вернула номер пресета')
        return result
