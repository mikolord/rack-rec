"""Запись: квота архива на камеру и звук в записи (Surveillance Station: recording_capacity + enable_audio).

    python tools/recopts_test.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from srvtest import TestServer  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rackrec.recorder import Recorder  # noqa: E402

fails = []


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


with TestServer() as s:
    code, r = s.call('POST', '/api/cameras', {'name': 'Demo', 'url': 'demo://test'})
    cid = (r.get('camera') or {}).get('id')
    check('демо-камера создана', code == 200 and bool(cid), r)

    code, state = s.call('GET', '/api/state')
    cam = next((c for c in state['cameras'] if c['id'] == cid), {})
    check('новые поля видны сразу', cam.get('quotaGb') is None and cam.get('audioRec') is False, cam)

    code, r = s.call('PUT', '/api/cameras/' + cid, {'quota_gb': 5.5, 'audio_rec': True})
    check('квота и звук сохранены', code == 200 and r.get('ok'), r)
    code, state = s.call('GET', '/api/state')
    cam = next((c for c in state['cameras'] if c['id'] == cid), {})
    check('квота видна в состоянии', cam.get('quotaGb') == 5.5, cam)
    check('звук виден в состоянии', cam.get('audioRec') is True, cam)

    code, r = s.call('PUT', '/api/cameras/' + cid, {'quota_gb': 'много'})
    check('неверная квота отклонена', code == 400, (code, r))
    code, r = s.call('PUT', '/api/cameras/' + cid, {'quota_gb': -3})
    check('отрицательная квота отклонена', code == 400, (code, r))
    code, r = s.call('PUT', '/api/cameras/' + cid, {'quota_gb': ''})
    check('пустая квота снимает лимит', code == 200 and r.get('ok'), (code, r))
    code, state = s.call('GET', '/api/state')
    cam = next((c for c in state['cameras'] if c['id'] == cid), {})
    check('лимит снят', cam.get('quotaGb') is None, cam)

    code, raw = s.call('GET', '/api/backup', raw=True)
    check('резервная копия делается', code == 200, code)

    # запись по событию: сколько секунд до и после
    code, r = s.call('PUT', '/api/cameras/' + cid, {'pre_rec': 15, 'post_rec': 45})
    check('запас до и после события сохранён', code == 200 and r.get('ok'), (code, r))
    code, state = s.call('GET', '/api/state')
    cam = next((c for c in state['cameras'] if c['id'] == cid), {})
    check('запас виден в состоянии', cam.get('preRec') == 15 and cam.get('postRec') == 45, cam)
    code, r = s.call('PUT', '/api/cameras/' + cid, {'pre_rec': 9999})
    check('слишком большой запас отклонён', code == 400, (code, r))
    code, r = s.call('PUT', '/api/cameras/' + cid, {'post_rec': -5})
    check('отрицательный запас отклонён', code == 400, (code, r))
    code, r = s.call('PUT', '/api/cameras/' + cid, {'pre_rec': 'много'})
    check('неверный запас отклонён', code == 400, (code, r))
    code, r = s.call('PUT', '/api/cameras/' + cid, {'pre_rec': 0, 'post_rec': 0})
    check('нулевой запас допустим', code == 200 and r.get('ok'), (code, r))

# ffmpeg-команда: звук пишется только когда включён и камера его отдаёт
with tempfile.TemporaryDirectory() as root:
    rec = Recorder(root, lambda: [])
    cam = {'id': 'a', 'url': 'demo://test'}
    check('без звука — без аудио дорожки', '-an' in rec._command(cam))
    cam = {'id': 'a', 'url': 'rtsp://1.2.3.4/s', 'audio': 'aac', 'audio_rec': True}
    cmd = rec._command(cam)
    check('AAC копируется без перекодирования', '0:a:0?' in cmd and 'copy' in cmd, cmd)
    cam = {'id': 'a', 'url': 'rtsp://1.2.3.4/s', 'audio': 'pcm_alaw', 'audio_rec': True}
    cmd = rec._command(cam)
    check('другие кодеки перекодируются в AAC', 'aac' in cmd, cmd)
    cam = {'id': 'a', 'url': 'rtsp://1.2.3.4/s', 'audio': 'aac', 'audio_rec': False}
    check('выключенный звук не пишется', '-an' in rec._command(cam))
    cam = {'id': 'a', 'url': 'rtsp://1.2.3.4/s', 'audio_rec': True}
    check('камера без звука — нечего писать', '-an' in rec._command(cam))

print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: ' + str(fails))
sys.exit(bool(fails))
