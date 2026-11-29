"""ONVIF PTZ SOAP stub, including real WS-Security password-digest validation."""
import base64
import hashlib
import http.server
import json
from pathlib import Path
import sys
import threading
from unittest.mock import patch
import uuid
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import onvif, ptz

fails, requests = [], []
password = uuid.uuid4().hex
state = {'ptz': True, 'fault': False, 'zoom': False, 'preset_fault': False}


def check(name, ok):
    print(('ok   ' if ok else 'FAIL ') + name)
    if not ok:
        fails.append(name)


def raises(fn):
    try:
        fn()
    except ptz.PTZError:
        return True
    return False


def local(element, name):
    return next((e for e in element.iter() if onvif.tag(e) == name), None)


class Camera(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def out(self, body, code=200):
        envelope = ('<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" '
                    'xmlns:tds="http://www.onvif.org/ver10/device/wsdl" '
                    'xmlns:tt="http://www.onvif.org/ver10/schema" '
                    'xmlns:trt="http://www.onvif.org/ver10/media/wsdl" '
                    'xmlns:tptz="http://www.onvif.org/ver20/ptz/wsdl"><s:Body>' + body + '</s:Body></s:Envelope>')
        self.send_response(code)
        self.end_headers()
        self.wfile.write(envelope.encode())

    def do_POST(self):
        raw = self.rfile.read(int(self.headers['Content-Length']))
        root = ET.fromstring(raw)
        body = local(root, 'Body')
        operation = onvif.tag(body[0])
        if operation == 'GetSystemDateAndTime':
            return self.out('<tds:GetSystemDateAndTimeResponse/>')
        good = False
        try:
            nonce = base64.b64decode(local(root, 'Nonce').text)
            created = local(root, 'Created').text
            expected = base64.b64encode(hashlib.sha1(nonce+created.encode()+password.encode()).digest()).decode()
            good = local(root, 'Username').text == 'tester' and local(root, 'Password').text == expected
        except (AttributeError, TypeError, ValueError):
            pass
        if not good:
            return self.out('<s:Fault><s:Reason><s:Text>Not Authorized</s:Text></s:Reason></s:Fault>', 400)
        requests.append((operation, self.path, body[0]))
        if operation == 'GetCapabilities':
            category = local(root, 'Category').text
            if category == 'PTZ':
                cap = (f'<tt:PTZ><tt:XAddr>http://192.0.2.5:{self.server.server_port}/onvif/ptz_service</tt:XAddr></tt:PTZ>'
                       if state['ptz'] else '')
            else:
                cap = f'<tt:Media><tt:XAddr>http://192.0.2.5:{self.server.server_port}/onvif/media_service</tt:XAddr></tt:Media>'
            return self.out('<tds:GetCapabilitiesResponse><tds:Capabilities>' + cap + '</tds:Capabilities></tds:GetCapabilitiesResponse>')
        if operation == 'GetNodes':
            space = ('<tt:SupportedPTZSpaces><tt:AbsoluteZoomPositionSpace><tt:URI>zoom</tt:URI>'
                     '<tt:XRange><tt:Min>0</tt:Min><tt:Max>10</tt:Max></tt:XRange>'
                     '</tt:AbsoluteZoomPositionSpace></tt:SupportedPTZSpaces>' if state['zoom'] else '')
            return self.out('<tptz:GetNodesResponse><tptz:PTZNode token="node">' + space + '</tptz:PTZNode></tptz:GetNodesResponse>')
        if operation == 'GetStatus':
            return self.out('<tptz:GetStatusResponse><tptz:PTZStatus><tt:Position><tt:Zoom x="4"/>'
                            '</tt:Position></tptz:PTZStatus></tptz:GetStatusResponse>')
        if operation == 'GetProfiles':
            return self.out('<trt:GetProfilesResponse><trt:Profiles token="Profile_1"><tt:Name>Main</tt:Name>'
                            '<tt:VideoEncoderConfiguration><tt:Encoding>H264</tt:Encoding>'
                            '</tt:VideoEncoderConfiguration></trt:Profiles></trt:GetProfilesResponse>')
        if operation == 'GetPresets' and state['preset_fault']:
            return self.out('<s:Fault><s:Reason><s:Text>unsupported</s:Text></s:Reason></s:Fault>', 400)
        if operation == 'GetPresets':
            return self.out('<tptz:GetPresetsResponse><tptz:Preset token="one"><tt:Name>Дверь</tt:Name>'
                            '</tptz:Preset></tptz:GetPresetsResponse>')
        if operation == 'SetPreset':
            return self.out('<tptz:SetPresetResponse><tptz:PresetToken>new</tptz:PresetToken></tptz:SetPresetResponse>')
        if operation == 'GotoPreset' and state['fault']:
            return self.out('<s:Fault><s:Reason><s:Text>failure '+password+'</s:Text></s:Reason></s:Fault>', 400)
        return self.out(f'<tptz:{operation}Response/>')


def main():
    ip, user = '127.0.0.1', 'tester'
    state['ptz'] = False
    check('камера без PTZ', ptz.ptz_info(ip, user, password) == dict(ptz=False, token='', presets=[]))
    state['ptz'] = True
    info = ptz.ptz_info(ip, user, password)
    check('PTZ: профиль и пресеты', info == dict(ptz=True, token='Profile_1', presets=[dict(token='one', name='Дверь')]))
    state['preset_fault'] = True
    check('PTZ и зум доступны без списка пресетов', ptz.ptz_info(ip, user, password).get('ptz'))
    state['preset_fault'] = False
    state['zoom'] = True
    zoom_info = ptz.ptz_info(ip, user, password)
    check('оптический диапазон камеры', zoom_info.get('zoom_range') == [0, 10])
    check('оптическая позиция', ptz.zoom_status(ip, user, password, 'Profile_1', zoom_info['zoom_range']) == .4)
    ptz.zoom_absolute(ip, user, password, 'Profile_1', zoom_info['zoom_range'], .7)
    check('оптическая команда в диапазоне камеры', requests[-1][0] == 'AbsoluteMove'
          and float(local(requests[-1][2], 'Zoom').get('x')) == 7)
    check('некорректная оптическая позиция запрещена', raises(lambda: ptz.zoom_absolute(ip, user, password, 'Profile_1', [0, 10], 2)))
    state['zoom'] = False
    check('XAddr: используется доступный IP, путь PTZ сохранён', any(path == '/onvif/ptz_service' for _, path, _ in requests))
    before = len(requests)
    with patch('rackrec.ptz.time.sleep') as sleep:
        ptz.move(ip, user, password, 'main', .5, -.5, .2, .25)
        check('движение: выдержка задана', sleep.call_args.args == (.25,))
    movement = [(op, body) for op, _, body in requests[before:] if op in ('ContinuousMove', 'Stop')]
    check('ContinuousMove затем Stop', [op for op, _ in movement] == ['ContinuousMove', 'Stop'])
    velocity = local(movement[0][1], 'PanTilt')
    check('скорость, zoom, Timeout', velocity.attrib == {'x': '0.5', 'y': '-0.5'}
          and local(movement[0][1], 'Zoom').get('x') == '0.2'
          and local(movement[0][1], 'Timeout').text == 'PT0.25S')
    with patch('rackrec.ptz.time.sleep', side_effect=RuntimeError('interrupted')):
        try:
            ptz.move(ip, user, password, 'main', 1, 0)
        except RuntimeError:
            pass
    check('Stop даже при прерывании ожидания', requests[-1][0] == 'Stop')
    check('пределы скорости/времени', raises(lambda: ptz.move(ip, user, password, 'main', 2, 0))
          and raises(lambda: ptz.move(ip, user, password, 'main', 0, 0, seconds=0))
          and raises(lambda: ptz.move(ip, user, password, 'main', float('nan'), 0)))
    ptz.goto_preset(ip, user, password, 'main', 'one')
    check('GotoPreset: номер', requests[-1][0] == 'GotoPreset' and local(requests[-1][2], 'PresetToken').text == 'one')
    result = ptz.set_preset(ip, user, password, 'main', '<Дверь & окно>')
    check('SetPreset: имя экранировано, токен получен', result == 'new'
          and local(requests[-1][2], 'PresetName').text == '<Дверь & окно>')
    check('неверный пароль: отказ', raises(lambda: ptz.ptz_info(ip, user, 'wrong')))
    state['fault'] = True
    error = ''
    try:
        ptz.goto_preset(ip, user, password, 'main', 'one')
    except ptz.PTZError as exc:
        error = str(exc)
    check('пароль скрыт в SOAP Fault', bool(error) and password not in error)
    check('пароля нет в результате info', password not in json.dumps(info))
    state['fault'] = False
    with patch(__name__ + '.password', '1'), patch('rackrec.ptz.time.sleep'):
        short = ptz.ptz_info(ip, user, '1')
        ptz.move(ip, user, '1', short['token'], .1, 0)
        check('короткий пароль не меняет Profile_1', short['token'] == 'Profile_1'
              and local(requests[-1][2], 'ProfileToken').text == 'Profile_1')


if __name__ == '__main__':
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Camera)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with patch.object(onvif, 'PORTS', (server.server_port,)):
            main()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: ' + '; '.join(fails))
    sys.exit(bool(fails))
