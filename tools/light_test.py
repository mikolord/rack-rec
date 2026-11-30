"""Do not report success when a camera acknowledges but ignores IR-cut changes."""
import contextlib
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from rackrec import light, onvif, tiandy_light


class FakeCamera:
    def __init__(self, modes):
        self.modes = list(modes)
        self.last = ''

    def info(self):
        return {'manufacturer': 'Other'}

    def call(self, body, url=None):
        if 'SetImagingSettings' in body:
            return ET.fromstring('<SetImagingSettingsResponse/>')
        if self.modes:
            self.last = self.modes.pop(0)
        return ET.fromstring('<Response><IrCutFilter>' + self.last + '</IrCutFilter></Response>')


def run(camera, target):
    with patch.object(light, 'session', return_value=contextlib.nullcontext(camera)), \
         patch.object(light, '_xaddr', return_value='imaging'), \
         patch.object(light, '_source', return_value='source'), \
         patch.object(light.time, 'sleep'):
        return light.set_ircut('192.0.2.4', 'user', 'test-password', target)


run(FakeCamera(['AUTO', 'OFF']), 'OFF')
print('ok   delayed camera confirmation succeeds')
try:
    run(FakeCamera(['AUTO', 'AUTO', 'AUTO']), 'OFF')
except onvif.OnvifError as e:
    assert 'не подтвердила' in str(e)
    print('ok   silently ignored command is reported as failure')
else:
    raise AssertionError('camera did not confirm the requested mode')
# A Tiandy can claim success in ONVIF but keep returning AUTO, including after a
# successful native change. Its own state must win for both reads and writes.
class Client:
    ip = '192.0.2.5'
    port = 80
    user = 'user'
    pw = 'test-password'

    def info(self):
        return {'manufacturer': 'Tiandy Tech'}


class Response:
    def __init__(self, data):
        self.data = data
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self, size):
        return self.data


class Opener:
    def __init__(self):
        self.mode = 'outside'
        self.changed = []
    def open(self, request, timeout=7):
        if not isinstance(request, str):
            root = ET.fromstring(request.data)
            assert root.find('brightnessLevel').text == '60'
            assert root.find('infraredLampMode').text == '2'
            assert not root.find('mode').attrib
            self.mode = root.find('mode').text
            self.changed.append(self.mode)
        text = '<IrLight><mode opt="inside,outside,gray,color">' + self.mode + '</mode><brightnessLevel>60</brightnessLevel><infraredLampMode>2</infraredLampMode></IrLight>'
        return Response(text.encode())


client = Client()
fake = Opener()
with patch.object(tiandy_light, '_opener', return_value=('http://192.0.2.5/test', fake)):
    assert tiandy_light.state(client)['mode'] == 'AUTO'
    tiandy_light.set_mode(client, 'OFF')
    assert tiandy_light.state(client)['mode'] == 'OFF'
    tiandy_light.set_mode(client, 'ON')
    tiandy_light.set_mode(client, 'AUTO')
    assert fake.changed == ['gray', 'color', 'outside']
print('ok   Tiandy mode verified and original auto preference preserved')
with patch.object(light, 'session', return_value=contextlib.nullcontext(client)), \
     patch.object(tiandy_light, 'state', return_value={'mode': 'AUTO', 'modes': ['AUTO', 'ON', 'OFF']}), \
     patch.object(tiandy_light, 'set_mode') as set_native:
    light.set_ircut('192.0.2.5', 'user', 'test-password', 'OFF')
    set_native.assert_called_once_with(client, 'OFF')
print('ok   Tiandy uses its native mode before misleading ONVIF status')
print('ВСЁ OK')
