"""Delete individual synthetic clips with the same API as the archive player."""
from datetime import datetime
import os
from pathlib import Path
import secrets
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import api_archive_remove, eventclip, events, locks, recorder, retention
from srvtest import TestServer


def video_file(root, cid, start, end):
    stamp = datetime.fromtimestamp(start)
    rel = cid + '/' + stamp.strftime('%Y-%m-%d/%H-%M-%S.mp4')
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b'v' * 2048)
    os.utime(p, (end, end))
    return dict(file=rel, size=p.stat().st_size, end=p.stat().st_mtime, confirm=True)


class Removal(unittest.TestCase):
    def test_clip_name_cannot_jump_or_cross_midnight(self):
        t = datetime(2026, 12, 31, 23, 59, 58).timestamp()
        self.assertEqual(eventclip._name(t, {'23-59-58'}), '23-59-59')
        self.assertIsNone(eventclip._name(t, {'23-59-58', '23-59-59'}))
        self.assertIsNone(eventclip._name(t + 1, {'23-59-59'}))

    def test_api(self):
        with TestServer() as server:
            def call(method, route, body=None, code=200, **kw):
                status, data = server.call(method, '/api/' + route, body, **kw)
                self.assertEqual(status, code, route)
                return data
            cid = call('POST', 'cameras', {'name': 'Gate', 'url': 'demo://test'})['camera']['id']
            t = int(time.time()) - 1500
            doc = video_file(server.rec_dir, cid, t, t + 300)
            path = Path(server.rec_dir) / doc['file']
            pinned = call('POST', 'locks', {'cam': cid, 'from': t+101, 'to': t+109})['lock']['id']
            route = 'archive/' + cid + '/segment'
            call('DELETE', route, doc, 401, anon=True)
            call('DELETE', route, doc, 409)
            call('DELETE', 'locks/' + pinned, {})
            for body, code in [(dict(doc, confirm=False), 400), (dict(doc, size=8192), 409),
                               (dict(doc, end=doc['end']+1), 409), (dict(doc, file='../bad.mp4'), 400),
                               (dict(doc, file='ffffffff'+doc['file'][8:]), 400)]:
                call('DELETE', route, body, code)
            fresh = video_file(server.rec_dir, cid, int(time.time()) - 10, time.time())
            call('DELETE', route, fresh, 409)
            self.assertTrue(path.is_file())
            call('PUT', 'settings', {'dualAuth': True})
            self.assertTrue(call('DELETE', route, doc, 403)['needPassword'])
            self.assertTrue(call('DELETE', route, doc, headers={'X-RR-Confirm':server.password})['ok'])
            self.assertFalse(path.exists())
            self.assertTrue((Path(server.rec_dir) / fresh['file']).exists())
            call('DELETE', route, doc, 404, headers={'X-RR-Confirm': server.password})
            pw = secrets.token_urlsafe(16)
            call('POST', 'users', dict(name='viewer', password=pw, role='viewer', perms={'*':['view','archive']}))
            call('POST', 'logout', {})
            call('POST', 'login', dict(name='viewer', password=pw))
            call('DELETE', route, fresh, 403)
            self.assertTrue((Path(server.rec_dir) / fresh['file']).is_file())

    def test_certified_delete_cleans_only_matching_camera_and_jpeg(self):
        with tempfile.TemporaryDirectory() as tmp:
            cid, other = 'abcdef12', '12345678'
            log = events.Events(Path(tmp) / 'events')
            rec = recorder.Recorder(Path(tmp) / 'rec', lambda: [])
            life = retention.Retention(rec, log)
            app = SimpleNamespace(alarms=SimpleNamespace(events=log), recorder=rec, retention=life,
                                  locks=locks.Locks(Path(tmp)/'locks.json'), cfg=Mock())
            t = int(time.time()) - 7200
            def entry(camera):
                ev = log.add('motion', camera, data=dict(frigateId='1.1-a'), started=t+1,
                             snapshot=b'example', retention='archive')
                log.end(ev['id'], t+30)
                return ev['id']
            deleted, saved = entry(cid), entry(other)
            doc = video_file(rec.root, cid, t, t+40)
            h = Mock()
            h.confirm.return_value = False
            h.body.return_value = doc
            match = Mock()
            match.group.return_value = cid
            with patch.object(rec, 'status', return_value={cid:{'state':'recording'}}):
                api_archive_remove.remove_segment(h, app, match)
            h.err.assert_called_once()
            self.assertTrue(log.get(deleted))
            api_archive_remove.remove_segment(h, app, match)
            self.assertTrue(h.send.called)
            self.assertIsNone(log.get(deleted))
            self.assertIsNone(log.external(cid, '1.1-a'))
            self.assertFalse((log.snaps / (deleted+'.jpg')).exists())
            self.assertEqual(log.external(other, '1.1-a')['id'], saved)
            self.assertTrue(Path(log.snapshot_path(saved)).exists())
            self.assertFalse(list(log.folder.glob('.retention-ranges-*')))

    def test_motion_cut_does_not_discard_a_second_event_in_the_same_source(self):
        t = 1715000000
        segments = [dict(start=t, end=t+60), dict(start=t+60, end=t+120)]
        rows = [[t+4, t+10], [t+32, t+46], [t+64, t+80]]
        self.assertEqual(eventclip._source_groups(segments, rows), [[t+4, t+46], [t+64, t+80]])
        self.assertEqual(eventclip._source_groups(segments, [[t+4,t+64], [t+80,t+90]]), [[t+4,t+90]])


if __name__ == '__main__':
    unittest.main()
