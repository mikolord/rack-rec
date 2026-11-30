"""Do not report success when a camera acknowledges but ignores IR-cut changes."""
import contextlib
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from rackrec import light, onvif


class FakeCamera:
    def __init__(self, modes):
        self.modes = list(modes)
        self.last = ''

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
print('ВСЁ OK')
