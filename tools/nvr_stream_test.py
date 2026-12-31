"""Receive a real, synthetic H.264 RTSP archive over loopback and validate the MP4.

The fixture implements only an unauthenticated, single-track RTSP/TCP replay
of a test pattern. No discovery, network recorder or credentials are required.
"""
import base64
import json
from pathlib import Path
import re
import socketserver
import struct
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import ff
from srvtest import TestServer
from hub_fixture import check, installation, join


def pattern():
    video = subprocess.check_output(
        [ff.FFMPEG, '-v', 'error', '-nostdin', '-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=10',
         '-frames:v', '50', '-an', '-c:v', 'libx264', '-threads', '1', '-pix_fmt', 'yuv420p',
         '-preset', 'ultrafast', '-tune', 'zerolatency', '-x264-params', 'aud=1:keyint=10:repeat-headers=1',
         '-f', 'h264', 'pipe:1'], timeout=15)
    return [nal for nal in re.split(b'\0\0\0?\1', video) if nal]


class Playback(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(8)
        try:
            self.dialog()
        except (ConnectionError, TimeoutError):
            return

    def dialog(self):
        while True:
            first = self.rfile.readline(2048).decode('ascii')
            if not first or not first.endswith(' RTSP/1.0\r\n'):
                break
            method, target, _ = first.strip().split(' ')
            headers = {}
            while True:
                line = self.rfile.readline(2048).decode('ascii').strip()
                if not line:
                    break
                key, value = line.split(':', 1)
                headers[key.lower()] = value.strip()
            body = b''
            out = {'CSeq': headers['cseq']}
            if method == 'OPTIONS':
                out['Public'] = 'OPTIONS, DESCRIBE, SETUP, PLAY, TEARDOWN'
            elif method == 'DESCRIBE':
                uri = urlsplit(target)
                if not any(uri.path + '?' + uri.query == expected for expected in self.server.expected):
                    self.wfile.write(b'RTSP/1.0 404 Not Found\r\nCSeq: 2\r\n\r\n')
                    return
                self.server.seen.add(uri.path)
                config = ','.join(base64.b64encode(next(n for n in self.server.nals if n[0] & 31 == k)).decode()
                                  for k in (7, 8))
                out['Content-Type'] = 'application/sdp'
                out['Content-Base'] = target + '/'
                body = ('v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\ns=Viora test\r\nt=0 0\r\na=control:*\r\n'
                        'm=video 0 RTP/AVP 96\r\nc=IN IP4 127.0.0.1\r\na=rtpmap:96 H264/90000\r\n'
                        'a=fmtp:96 packetization-mode=1;sprop-parameter-sets=' + config +
                        '\r\na=control:trackID=0\r\n').encode()
                out['Content-Length'] = str(len(body))
            elif method == 'SETUP':
                out.update(Session='42', Transport='RTP/AVP/TCP;unicast;interleaved=0-1')
            else:
                out.update(Session='42')
            response = 'RTSP/1.0 200 OK\r\n' + ''.join(k + ': ' + v + '\r\n' for k, v in out.items()) + '\r\n'
            self.wfile.write(response.encode() + body)
            if method != 'PLAY':
                continue
            frame = -1
            for seq, nal in enumerate(self.server.nals):
                kind = nal[0] & 31
                if kind == 9:
                    frame += 1
                packet = struct.pack('!BBHII', 0x80, (0xe0 if kind in (1, 5) else 0x60),
                                     seq, 90000 + max(frame, 0) * 9000, 7) + nal
                self.wfile.write(struct.pack('!ccH', b'$', b'\0', len(packet)) + packet)
            return


def test(family, port, hub=None):
    with TestServer(env={'SSL_CERT_FILE': hub.gateway.ca} if hub else None) as server:
        opts = {'host':'127.0.0.1', 'rtspPort':port, 'mode':family, 'count':2}
        status, preview = server.call('POST','/api/nvr/channels/preview',opts)
        assert status == 200
        assert server.call('POST','/api/nvr/channels/import',{'preview':preview['preview'],'channels':[2]})[0] == 200
        camera = server.call('GET','/api/state')[1]['cameras'][0]
        assert camera['record']=='off'
        original = server
        if hub:
            site_id = join(hub, server, family, cameras=[camera['id']])
            base = '/api/hub/sites/' + site_id + '/archive/' + camera['id'] + '/nvr'
            server = hub
            assert check(server, base)['family'] == family
        else:
            base = '/api/archive/' + camera['id'] + '/nvr'
        body = {'from':'2026-01-02T03:04:05+03:00','to':'2026-01-02T03:04:07+03:00'}
        code, result = server.call('POST',base,body)
        assert code==200
        job = base + '/' + result['job']
        for _ in range(120):
            state = server.call('GET',job)[1]['state']
            if state != 'working':
                break
            time.sleep(.1)
        assert state=='ready', (family, state)
        code, data = server.call('GET',job+'/video',raw=True)
        assert code==200 and data[4:8]==b'ftyp' and data.index(b'moov') < data.index(b'mdat')
        probe = subprocess.run([ff.FFPROBE, '-v', 'error', '-show_streams', '-of', 'json', 'pipe:0'],
                               input=data, capture_output=True, check=True, timeout=10)
        stream = json.loads(probe.stdout)['streams'][0]
        assert stream['codec_name']=='h264' and 1.8 <= float(stream['duration']) <= 2.2
        assert server.call('GET',job+'/video',raw=True,headers={'Range':'bytes=12-75'})==(206, data[12:76])
        assert server.call('DELETE',job)[0]==200
        assert server.call('GET',job+'/video',raw=True)[0]==404
        assert not list(Path(server.rec_dir).rglob('*.mp4'))
        assert not list(Path(original.rec_dir).rglob('*.mp4'))
        print('ok', 'Hub' if hub else 'local', family, 'RTSP playback, seekable H.264 MP4, range, disposal and no local recording')


if __name__ == '__main__':
    if not ff.available():
        print('SKIP no FFmpeg for recorder playback')
    else:
        with socketserver.ThreadingTCPServer(('127.0.0.1', 0), Playback) as mock:
            mock.nals, mock.seen = pattern(), set()
            mock.expected = ['/cam/playback?channel=2&subtype=0&starttime=2026_01_02_03_04_05&endtime=2026_01_02_03_04_07',
                             '/ISAPI/Streaming/tracks/201?starttime=20260102T000405Z&endtime=20260102T000407Z']
            threading.Thread(target=mock.serve_forever, daemon=True).start()
            try:
                for family in ('dahua', 'hikvision'):
                    test(family, mock.server_address[1])
                assert len(mock.seen)==2
                mock.seen.clear()
                with installation() as hub:
                    for family in ('dahua', 'hikvision'):
                        test(family, mock.server_address[1], hub)
                assert len(mock.seen)==2
            finally:
                mock.shutdown()
