"""Seekable archive snapshots preserve access rules, byte ranges and media streams."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import fastarchive, ff
from srvtest import TestServer


def check(name, condition):
    print(('ok   ' if condition else 'FAIL ') + name)
    if not condition:
        raise AssertionError(name)


with TestServer() as server:
    _, data = server.call('POST', '/api/cameras', {'name': 'demo', 'url': 'demo://test'})
    cid = data['camera']['id']
    stamp = time.localtime(time.time() - 180)
    day = time.strftime('%Y-%m-%d', stamp)
    filename = time.strftime('%H-%M-%S', stamp) + '.mp4'
    folder = Path(server.rec_dir) / cid / day
    folder.mkdir(parents=True)
    source = folder / filename
    rel = '/rec/' + cid + '/' + day + '/' + filename
    if server.ffmpeg and shutil.which('ffprobe'):
        subprocess.run([ff.FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=size=160x90:rate=10',
                        '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=16000', '-t', '3',
                        '-c:v', 'libx264', '-g', '10', '-c:a', 'aac',
                        '-movflags', '+frag_keyframe+empty_moov+default_base_moof', str(source)],
                       check=True, capture_output=True, timeout=30)
    else:
        source.write_bytes(b'x' * 4096)
    original = source.read_bytes()
    check('anonymous fast archive is denied', server.call('GET', rel + '?fast=1', raw=True, anon=True)[0] == 401)
    status, full = server.call('GET', rel + '?fast=1', raw=True)
    check('archive response exists', status == 200 and len(full) > 1024)
    status, first = server.call('GET', rel + '?fast=1', raw=True, headers={'Range': 'bytes=0-63'})
    status2, second = server.call('GET', rel + '?fast=1', raw=True, headers={'Range': 'bytes=64-127'})
    check('separate ranges match the same snapshot', status == 206 and status2 == 206 and first + second == full[:128])
    check('source recording unchanged', source.read_bytes() == original)
    if server.ffmpeg and hasattr(os, 'memfd_create'):
        check('index is at the beginning and fragments are removed', full.find(b'moov') < full.find(b'mdat') and b'moof' not in full)
        out = folder / 'verified.mp4'
        out.write_bytes(full)
        probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_name,codec_type',
                                '-of', 'csv=p=0', str(out)], capture_output=True, text=True, timeout=15, check=True)
        check('video and audio survive remux', 'h264,video' in probe.stdout and 'aac,audio' in probe.stdout)
        out.unlink()
    else:
        print('SKIP ffmpeg/memfd: conversion checked inside Docker')

archive = fastarchive.FastArchive(max_file=1)
try:
    check('unsupported or oversized file falls back safely', archive.open(__file__) is None)
finally:
    archive.close()
print('ВСЁ OK')
