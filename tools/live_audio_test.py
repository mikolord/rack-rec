"""Live HLS audio: optional mapping, PCM/AAC conversion and video-only streams."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import ff


def check(label, ok):
    print(('ok ' if ok else 'FAIL ') + label)
    if not ok:
        raise AssertionError(label)


cam = {'url': 'rtsp://192.0.2.10/live', 'codec': 'h264'}
cmd = ff.live_cmd(cam, '.', 'h264')
check('optional audio; H.264 stays copied', '-an' not in cmd and '0:a:0?' in cmd and cmd[cmd.index('-c:v') + 1] == 'copy')
check('browser audio is AAC', cmd[cmd.index('-c:a') + 1] == 'aac')
check('demo without audio stays supported', '0:a:0?' in ff.live_cmd({'url': 'demo://test'}, '.', 'h264'))

if not ff.available():
    print('SKIP ffmpeg/ffprobe: PCM, AAC and silent HLS')
else:
    with tempfile.TemporaryDirectory() as tmp:
        for audio in ('pcm_alaw', 'aac', None):
            folder = Path(tmp) / (audio or 'silent')
            folder.mkdir()
            source = folder / 'source.mkv'
            make = [ff.FFMPEG, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=160x90:rate=15']
            if audio:
                make += ['-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=16000', '-c:a', audio]
            make += ['-t', '6', '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '30', str(source)]
            subprocess.run(make, check=True, capture_output=True, timeout=30)
            with patch.object(ff, 'input_args', return_value=['-i', str(source)]):
                live = ff.live_cmd(cam, str(folder), 'h264')
            subprocess.run(live, check=True, capture_output=True, timeout=30)
            playlist = (folder / 'index.m3u8').read_text()
            segments = list(folder.glob('*.ts'))
            check((audio or 'silent') + ' HLS segments', bool(segments) and '.ts' in playlist)
            probe = subprocess.run([ff.FFPROBE, '-v', 'error', '-show_streams', '-of', 'json', str(segments[0])], check=True, capture_output=True, timeout=15)
            streams = json.loads(probe.stdout)['streams']
            check((audio or 'silent') + ' video', any(s['codec_type'] == 'video' for s in streams))
            tracks = [s for s in streams if s['codec_type'] == 'audio']
            check((audio or 'silent') + ' audio', bool(tracks) == bool(audio) and all(s['codec_name'] == 'aac' for s in tracks))
            # Decode both tracks: the test checks playable media, not only metadata.
            subprocess.run([ff.FFMPEG, '-v', 'error', '-i', str(segments[0]), '-f', 'null', '-'], check=True, capture_output=True, timeout=15)
print('ВСЁ OK')
