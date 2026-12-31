"""Everything that touches ffmpeg/ffprobe: input arguments, probing, snapshots, the HLS command.
A camera is {url (no credentials), user, password, transport, codec, ...}; the password is only put into the address at the last moment
and is masked out of every error text."""
import json, re, shutil, socket, subprocess, urllib.parse
from functools import lru_cache

FFMPEG = shutil.which('ffmpeg')
FFPROBE = shutil.which('ffprobe')
SCHEMES = ('rtsp', 'rtsps', 'demo')


class FFError(Exception):
    pass


def available():
    return bool(FFMPEG and FFPROBE)


@lru_cache(maxsize=1)
def version():
    if not FFMPEG:
        return None
    try:
        out = subprocess.run([FFMPEG, '-version'], capture_output=True, timeout=5).stdout.decode(errors='replace')
        return out.split('\n', 1)[0].replace('ffmpeg version', '').strip().split(' ')[0]
    except Exception:
        return None


def is_demo(cam):
    return cam['url'].startswith('demo://')


# XM firmware uses credentials in the RTSP path. Store only an empty template.
_XM = re.compile(r'/user=([^&]*)&password=([^&]*)&channel=([0-9]{1,3})&stream=([01])\.sdp', re.I)


def normalize(url, user='', password=''):
    """-> (clean url without credentials, user, password) or raises ValueError with a human text."""
    url = (url or '').strip()
    if not url:
        raise ValueError('Укажи адрес потока')
    if len(url) > 500 or re.search(r'[\s\x00-\x1f]', url):
        raise ValueError('В адресе лишние пробелы или слишком длинная строка')
    if '://' not in url:
        url = 'rtsp://' + url
    p = urllib.parse.urlsplit(url)
    if p.scheme.lower() not in SCHEMES:
        raise ValueError('Поддерживаются адреса rtsp:// и rtsps://')
    if p.scheme.lower() == 'demo':
        return 'demo://test', '', ''
    if not p.hostname:
        raise ValueError('В адресе нет хоста, пример: rtsp://192.168.1.50:554/stream1')
    try:
        port = p.port
    except ValueError:
        raise ValueError('Порт указан неверно')
    host = p.hostname
    if ':' in host:
        host = f'[{host}]'
    netloc = host + (f':{port}' if port else '')
    if p.username and not user:
        user = urllib.parse.unquote(p.username)
        password = urllib.parse.unquote(p.password or '')
    path = p.path or ''
    xm = _XM.fullmatch(path)
    if xm and p.query.lower() == 'real_stream':
        if not user and xm[1]:
            user = urllib.parse.unquote(xm[1])
            password = urllib.parse.unquote(xm[2])
        path = f'/user=&password=&channel={xm[3]}&stream={xm[4]}.sdp'
    elif re.search(r'(?:^|[/&;])(?:pass(?:word)?|passwd|pwd)=', path, re.I):
        raise ValueError('Укажите пароль отдельно от пути потока')
    clean = urllib.parse.urlunsplit((p.scheme.lower(), netloc, path, p.query, ''))
    return clean, user or '', password or ''


def full_url(cam):
    """The address with credentials, only for passing to ffmpeg."""
    if is_demo(cam) or not cam.get('user'):
        return cam['url']
    p = urllib.parse.urlsplit(cam['url'])
    user, password = urllib.parse.quote(cam['user'], safe=''), urllib.parse.quote(cam.get('password') or '', safe='')
    xm = _XM.fullmatch(p.path)
    if xm and p.query.lower() == 'real_stream':
        path = f'/user={user}&password={password}&channel={xm[3]}&stream={xm[4]}.sdp'
        return urllib.parse.urlunsplit((p.scheme, p.netloc, path, p.query, ''))
    auth = user + ':' + password
    return urllib.parse.urlunsplit((p.scheme, f'{auth}@{p.netloc}', p.path, p.query, ''))


def mask(text, cam):
    text = re.sub(r'(rtsp[s]?://)[^/\s@]+@', r'\1***@', text or '', flags=re.I)
    text = re.sub(r'([/&?](?:user|password|passwd|pwd)=)[^&\s?]+', r'\1***', text, flags=re.I)
    for secret in (cam.get('password'), urllib.parse.quote(cam.get('password') or '', safe='')):
        if secret:
            text = text.replace(secret, '***')
    return text


def friendly(stderr, cam):
    s = mask(stderr, cam)
    low = s.lower()
    if '401' in s or 'unauthorized' in low:
        return 'Камера отклонила логин или пароль'
    if '403' in s or 'forbidden' in low:
        return 'Камера отказала в доступе (403)'
    if '404' in s or 'not found' in low:
        return 'Камера не знает такой путь потока (404): проверь адрес'
    if 'connection refused' in low:
        return 'Порт камеры закрыт: проверь адрес и порт'
    if 'no route to host' in low or 'network is unreachable' in low:
        return 'До камеры нет маршрута: проверь адрес и сеть'
    if 'timed out' in low or 'timeout' in low:
        return 'Камера не ответила вовремя'
    if 'name or service not known' in low or 'could not resolve' in low or 'failed to resolve' in low:
        return 'Имя камеры не найдено'
    if 'invalid data found' in low:
        return 'Камера отдала неподдерживаемые данные'
    lines = [l.strip() for l in s.strip().splitlines() if l.strip()]
    return (lines[-1][:200] if lines else 'ffmpeg завершился с ошибкой')


def input_args(cam):
    if is_demo(cam):
        return ['-re', '-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=15']
    return ['-protocol_whitelist', 'rtsp,rtsps,rtp,srtp,tcp,udp,tls,crypto',
            '-rtsp_transport', 'udp' if cam.get('transport') == 'udp' else 'tcp',
            '-timeout', '10000000', '-use_wallclock_as_timestamps', '1', '-i', full_url(cam)]


def _run(cmd, cam, timeout):
    try:
        return subprocess.run(cmd, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise FFError(f'Камера не ответила за {timeout} с')
    except FileNotFoundError:
        raise FFError('В системе нет ffmpeg')


def probe(cam):
    """-> {codec, width, height, fps, audio}"""
    if is_demo(cam):
        return {'codec': 'h264', 'width': 640, 'height': 360, 'fps': 15, 'audio': None}
    if not available():
        raise FFError('В системе нет ffmpeg')
    ia = input_args(cam)
    # ffprobe has no -re / lavfi need here: the camera input only
    r = _run([FFPROBE, '-v', 'error', '-print_format', 'json', '-show_streams'] + ia, cam, 20)
    if r.returncode != 0:
        raise FFError(friendly(r.stderr.decode(errors='replace'), cam))
    try:
        streams = json.loads(r.stdout.decode()).get('streams', [])
    except ValueError:
        raise FFError('Не удалось разобрать ответ камеры')
    v = next((s for s in streams if s.get('codec_type') == 'video'), None)
    if not v:
        raise FFError('В потоке нет видео')
    a = next((s for s in streams if s.get('codec_type') == 'audio'), None)
    fps = 0
    try:
        n, d = (v.get('avg_frame_rate') or '0/1').split('/')
        fps = round(int(n) / int(d)) if int(d) else 0
    except ValueError:
        pass
    return {'codec': v.get('codec_name'), 'width': v.get('width'), 'height': v.get('height'), 'fps': fps,
            'audio': a.get('codec_name') if a else None}


def snapshot(cam, height=720, timeout=25):
    """One JPEG frame (max `height` px high; height=0 — the camera's own size, best quality)."""
    if not available():
        raise FFError('В системе нет ffmpeg')
    scale = ['-vf', "scale=-2:'min(%d,ih)'" % int(height)] if height else []
    cmd = [FFMPEG, '-hide_banner', '-loglevel', 'error'] + input_args(cam) + \
          ['-frames:v', '1'] + scale + ['-q:v', '2' if not height else '4', '-f', 'image2pipe', '-c:v', 'mjpeg', 'pipe:1']
    r = _run(cmd, cam, timeout)
    if r.returncode != 0 or not r.stdout:
        raise FFError(friendly(r.stderr.decode(errors='replace'), cam))
    return r.stdout


def live_cmd(cam, outdir, codec):
    """ffmpeg -> HLS in outdir. h264 is copied as is (no CPU); anything else (h265...) is transcoded so a browser can play it."""
    import os
    if is_demo(cam):
        v = ['-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'zerolatency', '-g', '30', '-pix_fmt', 'yuv420p']
    elif codec == 'h264':
        v = ['-c:v', 'copy']
    else:
        v = ['-c:v', 'libx264', '-preset', 'veryfast', '-tune', 'zerolatency', '-g', '30', '-pix_fmt', 'yuv420p',
             '-vf', "scale=-2:'min(720,ih)'"]
    return [FFMPEG, '-hide_banner', '-loglevel', 'warning'] + input_args(cam) + \
           ['-map', '0:v:0', '-map', '0:a:0?', '-c:a', 'aac', '-b:a', '64k', '-ar', '16000', '-ac', '1'] + v + \
           ['-f', 'hls', '-hls_time', '2', '-hls_list_size', '6', '-hls_start_number_source', 'epoch',
            '-hls_flags', 'delete_segments+omit_endlist+independent_segments+discont_start',
            '-hls_segment_filename', os.path.join(outdir, 'seg%05d.ts'), os.path.join(outdir, 'index.m3u8')]


def tcp_check(cam, timeout=3):
    """Cheap online check: just a TCP connect to the camera's port (does not take a stream slot)."""
    if is_demo(cam):
        return True, ''
    p = urllib.parse.urlsplit(cam['url'])
    try:
        with socket.create_connection((p.hostname, p.port or (322 if p.scheme == 'rtsps' else 554)), timeout=timeout):
            return True, ''
    except socket.gaierror:
        return False, 'Имя камеры не найдено'
    except socket.timeout:
        return False, 'Нет ответа'
    except OSError as e:
        return False, 'Порт закрыт' if getattr(e, 'errno', 0) in (111, 10061) else 'Нет связи'
