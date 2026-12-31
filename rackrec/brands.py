"""Camera makers: how to recognise them without a login (taken from Rack Live's rackd/camera_brands.py) and where each one keeps its RTSP streams.
`family` = the makers that share one firmware/API: Hikvision (+HiWatch, HiLook, EZVIZ...) and Dahua (+Imou, Amcrest, Lorex, RVi, KBVision...)."""
import re

# name, family, regex over the lower-cased «blob» (server name, login realm, page title, RTSP server, page text), OUI prefixes (only sure ones)
BRANDS = [
    ('EZVIZ', 'hikvision', r'ezviz', ()),
    ('HiWatch', 'hikvision', r'hiwatch', ()),
    ('HiLook', 'hikvision', r'hilook', ()),
    ('Hikvision', 'hikvision', r'hikvision|dnvrs-webs|app-webs|/isapi/|\bdvrdvs\b', ('44:19:b6', 'bc:ad:28', 'c0:56:e3', '28:57:be', 'a4:14:37', '54:c4:15', '4c:bd:8f')),
    ('Imou', 'dahua', r'imou', ()),
    ('Amcrest', 'dahua', r'amcrest', ()),
    ('Lorex', 'dahua', r'lorex', ()),
    ('RVi', 'dahua', r'\brvi\b|rvi-', ()),
    ('KBVision', 'dahua', r'kbvision', ()),
    ('Dahua', 'dahua', r'dahua|dh-ipc|dh-sd|dhwebclient|rpc2_login|login to [0-9a-z]{10,}', ('3c:ef:8c', '4c:11:bf', '90:02:a9', 'e0:50:8b')),
    ('Tiandy', '', r'tiandy|easy7', ()),
    ('Tapo (TP-Link)', '', r'tapo', ()),
    ('TP-Link VIGI', '', r'vigi', ()),
    ('Reolink', '', r'reolink', ('ec:71:db',)),
    ('Trassir', '', r'trassir', ()),
    ('Tracer', '', r'tracer|трейсер', ()),
    ('Uniview (UNV)', '', r'uniview|\bunv\b|ipc[0-9a-z]{3,4}-[0-9a-z]', ()),
    ('Uniarch', '', r'uniarch', ()),
    ('TVT', '', r'\btvt\b|td-\d{4}', ()),
    ('Hanwha Wisenet', '', r'hanwha|wisenet|samsung techwin', ('00:09:18',)),
    ('Axis', '', r'\baxis\b', ('00:40:8c', 'ac:cc:8e', 'b8:a4:4f')),
    ('Bosch', '', r'bosch', ('00:04:63',)),
    ('Vivotek', '', r'vivotek', ('00:02:d1',)),
    ('Mobotix', '', r'mobotix', ('00:03:c5',)),
    ('Milesight', '', r'milesight', ()),
    ('Foscam', '', r'foscam|fosbaby', ()),
    ('Xiongmai (XMEye)', '', r'xmeye|xiongmai|dvrip|netsurveillance|sofia', ()),
    ('Beward', '', r'beward', ()),
    ('Optimus', '', r'optimus', ()),
    ('Falcon Eye', '', r'falcon ?eye', ()),
    ('Ivideon', '', r'ivideon', ()),
    ('Rubetek', '', r'rubetek', ()),
    ('Annke', '', r'annke', ()),
    ('Longse', '', r'longse', ()),
    ('Smartec', '', r'smartec', ()),
    ('Polyvision', '', r'polyvision', ()),
]
_RX = [(n, f, re.compile(rx), oui) for n, f, rx, oui in BRANDS]
FAMILY = {n: f for n, f, _, _ in BRANDS}

# RTSP paths: label, path. {ch} = channel number (recorders have several). First entry = the main stream.
_DAHUA = [('Основной', '/cam/realmonitor?channel={ch}&subtype=0'), ('Дополнительный', '/cam/realmonitor?channel={ch}&subtype=1')]
_HIK = [('Основной', '/Streaming/Channels/{ch}01'), ('Дополнительный', '/Streaming/Channels/{ch}02'),
        ('Основной (старые модели)', '/h264/ch{ch}/main/av_stream'), ('Дополнительный (старые модели)', '/h264/ch{ch}/sub/av_stream')]
PATHS = {
    'dahua': _DAHUA,
    'hikvision': _HIK,
    'Tiandy': [('Основной', '/{ch}/1'), ('Дополнительный', '/{ch}/2')],
    'Xiongmai (XMEye)': [('Основной', '/user=&password=&channel={ch}&stream=0.sdp?real_stream'),
                         ('Дополнительный', '/user=&password=&channel={ch}&stream=1.sdp?real_stream')],
    'Reolink': [('Основной', '/h264Preview_{ch:02d}_main'), ('Дополнительный', '/h264Preview_{ch:02d}_sub')],
    'Tapo (TP-Link)': [('Основной', '/stream1'), ('Дополнительный', '/stream2')],
    'TP-Link VIGI': [('Основной', '/stream1'), ('Дополнительный', '/stream2')],
    'Uniview (UNV)': [('Основной', '/media/video1'), ('Дополнительный', '/media/video2')],
    'Uniarch': [('Основной', '/media/video1'), ('Дополнительный', '/media/video2')],
    'Axis': [('Основной', '/axis-media/media.amp')],
    'Foscam': [('Основной', '/videoMain'), ('Дополнительный', '/videoSub')],
    'Hanwha Wisenet': [('Основной', '/profile2/media.smp'), ('Дополнительный', '/profile3/media.smp')],
    'Vivotek': [('Основной', '/live.sdp'), ('Дополнительный', '/live2.sdp')],
    'Milesight': [('Основной', '/main'), ('Дополнительный', '/sub')],
}
# the long tail of OEM cameras (Longse, Optimus, no-name): the usual guesses, tried when nothing better is known
GENERIC = [('Основной', '/stream1'), ('Дополнительный', '/stream2'), ('Основной', '/live'), ('Основной', '/live/ch0'), ('Основной', '/live/ch00_0'),
           ('Основной', '/ch0_0.h264'), ('Основной', '/1'), ('Основной', '/11'), ('Основной', '/h264'), ('Основной', '/onvif1'),
           ('Основной', '/cam1/h264'), ('Основной', '/live1.sdp'), ('Основной', '/media/video1'), ('Основной', '/profile1/media.smp')]


def detect(blob, ports=(), mac=''):
    """-> (brand, family) or ('', '')"""
    blob = (blob or '').lower()
    for n, f, rx, oui in _RX:
        if rx.search(blob):
            return n, f
    m = (mac or '').lower()[:8]
    if m:
        for n, f, rx, oui in _RX:
            if m in oui:
                return n, f
    ports = set(ports or ())
    if 37777 in ports:
        return 'Dahua', 'dahua'
    if 8000 in ports:
        return 'Hikvision', 'hikvision'
    if 34567 in ports:
        return 'Xiongmai (XMEye)', ''
    if 2020 in ports:
        return 'Tapo (TP-Link)', ''
    return '', ''


def candidates(brand, family, ch=1):
    """RTSP paths worth trying for this maker, then the generic ones (no duplicates)"""
    lst = PATHS.get(brand) or PATHS.get(family) or []
    seen, out = set(), []
    for label, p in list(lst) + GENERIC:
        p = p.format(ch=ch)
        if p not in seen:
            seen.add(p)
            out.append((label, p))
    return out


def templates():
    """for the manual form: [{name, path}] — the main-stream path of every maker that has its own"""
    out = [{'name': 'Dahua / Imou / Amcrest / Lorex / RVi', 'path': PATHS['dahua'][0][1].format(ch=1)},
           {'name': 'Hikvision / HiWatch / HiLook / EZVIZ', 'path': PATHS['hikvision'][0][1].format(ch=1)}]
    for n, v in PATHS.items():
        if n not in ('dahua', 'hikvision'):
            out.append({'name': n, 'path': v[0][1].format(ch=1)})
    out.append({'name': 'Другая (частые варианты)', 'path': '/stream1'})
    return out


def clean(manufacturer):
    """the maker's own ONVIF name -> our short name ('Tiandy Tech' -> 'Tiandy'). It beats a guess from ports and web pages:
    Tiandy cameras answer the Hikvision way (ISAPI, port 8000), so the fingerprint calls them Hikvision."""
    m = (manufacturer or '').strip()
    if not m:
        return ''
    low = m.lower()
    for n, f, rx, oui in _RX:
        if rx.search(low):
            return n
    return re.sub(r'\s+(tech(nolog(y|ies))?|co\.?,?\s*ltd\.?|inc\.?|corp\.?)$', '', m, flags=re.I).strip()[:30]
