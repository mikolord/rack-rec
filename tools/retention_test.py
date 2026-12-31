"""Retention regressions on temporary archive and journal data only."""
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec.events import Events
from rackrec.recorder import Recorder
from rackrec.retention import Retention
from rackrec import quota


class RetentionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.rec = Recorder(base / 'rec', lambda: [])
        self.events = Events(base / 'events', keep_days=2)
        self.retention = Retention(self.rec, self.events)
        self.now = int(time.time()) - 86400 * 10
        (self.rec.root / 'a').mkdir()
        (self.rec.root / 'b').mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def event(self, cam, start, end=None, **kw):
        ev = self.events.add('motion', cam, snapshot=b'jpeg', started=start, **kw)
        if end is not None:
            self.events.end(ev['id'], end)
        return ev['id']

    def segment(self, cam, start, end):
        stamp = datetime.fromtimestamp(start)
        day = self.rec.root / cam / stamp.strftime('%Y-%m-%d')
        day.mkdir(exist_ok=True)
        path = day / (stamp.strftime('%H-%M-%S') + '.mp4')
        path.write_bytes(b'video')
        os.utime(path, (end, end))
        return path

    def test_confirmed_deletion_preserves_other_and_overlap(self):
        t = self.now
        gone = self.event('a', t + 5, t + 10)
        overlap = self.event('a', t + 11, t + 20)
        other = self.event('b', t + 5, t + 10)
        opened = self.event('a', t + 5)
        system = self.events.add('system', 'a', started=t + 5)['id']
        segment = self.segment('a', t, t + 30)
        remain = self.segment('a', t + 15, t + 40)
        segment.unlink()
        self.assertEqual(self.retention.recordings_removed('a', [(t, t + 30)]), [gone])
        self.assertIsNone(self.events.snapshot_path(gone))
        reload = Events(self.events.folder)
        for eid in (overlap, other, opened, system):
            self.assertIsNotNone(reload.get(eid))
        self.assertIsNone(reload.get(gone))
        self.assertTrue(remain.exists())

    def test_missing_disk_and_scan_failure_leave_everything(self):
        t = self.now
        eid = self.event('a', t + 1, t + 2)
        with patch.object(self.retention, '_remaining', side_effect=OSError('unavailable')):
            with self.assertRaises(OSError):
                self.retention.recordings_removed('a', [(t, t + 10)])
        self.assertIsNotNone(Events(self.events.folder).get(eid))
        self.assertIsNotNone(self.events.snapshot_path(eid))

    def test_rewrite_failure_and_camera_removal_restart(self):
        t = self.now
        a = self.event('a', t, t + 2)
        b = self.event('b', t, t + 2)
        with patch('rackrec.events.os.replace', side_effect=OSError('disk error')):
            with self.assertRaises(OSError):
                self.retention.camera_removed('a')
        self.assertIsNotNone(Events(self.events.folder).get(a))
        self.retention.camera_removed('a')
        self.assertIsNone(Events(self.events.folder).get(a))
        self.assertIsNotNone(Events(self.events.folder).get(b))

    def test_migration_and_bounded_independent(self):
        t = self.now
        legacy = self.event('a', t, t + 1)
        archived = self.event('a', t, t + 1, retention='archive')
        independent = self.event('a', t, retention='independent')
        active = self.event('a', t, retention='independent')
        self.events.cleanup(active_ids={active})
        restored = Events(self.events.folder)
        self.assertIsNone(restored.get(independent))
        for eid in (legacy, archived, active):
            self.assertIsNotNone(restored.get(eid))

    def test_scheduled_recording_failed_without_creating_footage(self):
        t = self.now
        lost = self.event('a', t + 21, t + 24, retention='archive')
        recorded = self.event('a', t + 4, t + 8, retention='archive')
        late = self.event('a', t + 30, t + 33, retention='archive')
        open_id = self.event('a', t + 70, retention='archive')
        active = self.event('a', t + 55, t + 60, retention='archive')
        legacy = self.event('a', t + 21, t + 24)
        recent = self.event('a', time.time() - 70, time.time() - 60, retention='archive')
        other = self.event('b', t + 21, t + 24, retention='archive')
        self.segment('a', t, t + 6)
        self.segment('a', t + 33, t + 45)
        self.retention.active_ids = lambda: {active}
        (self.rec.root / 'b').rename(self.rec.root / 'offline')
        with patch.object(self.retention, '_remaining', side_effect=OSError('offline')):
            self.retention.expire_unrecorded()
        self.assertIsNotNone(self.events.get(lost))
        self.retention.expire_unrecorded()
        restored = Events(self.events.folder)
        self.assertIsNone(restored.get(lost))
        self.assertFalse((restored.snaps / (lost + '.jpg')).exists())
        for eid in (recorded, late, active, open_id, legacy, other, recent):
            self.assertIsNotNone(restored.get(eid))

    def test_quota_and_global_cleanup_callbacks(self):
        t = self.now
        a = self.event('a', t + 2, t + 4)
        self.segment('a', t, t + 10)
        quota.enforce(self.rec, [{'id': 'a', 'quota_gb': 0}], on_removed=self.retention.recordings_removed)
        self.assertIsNone(self.events.get(a))
        b = self.event('b', t + 2, t + 4)
        self.segment('b', t, t + 10)
        self.rec.cleanup(keep_days=2, min_free_pct=0, protected=lambda *args: False,
                         on_removed=self.retention.recordings_removed)
        self.assertIsNone(self.events.get(b))

    def test_sequential_segments_preserve_then_remove_spanning_event(self):
        t = self.now
        eid = self.event('a', t + 5, t + 15)
        one = self.segment('a', t, t + 10)
        two = self.segment('a', t + 10, t + 20)
        one.unlink()
        self.retention.recordings_removed('a', [(t, t + 10)])
        self.assertIsNotNone(self.events.get(eid))
        two.unlink()
        self.retention.recordings_removed('a', [(t + 10, t + 20)])
        self.assertIsNone(self.events.get(eid))

    def test_confirmed_io_failure_retries_after_restart(self):
        t = self.now
        eid = self.event('a', t + 1, t + 2)
        path = self.segment('a', t, t + 10)
        rel = str(path.relative_to(self.rec.root))
        self.retention.prepare_recordings('a', [(rel, t, t + 10)])
        path.unlink()
        with patch.object(self.events, 'remove_matching', side_effect=OSError('journal offline')):
            with self.assertRaises(OSError):
                self.retention.recordings_removed('a', [(t, t + 10)])
        restored = Events(self.events.folder)
        Retention(self.rec, restored)
        self.assertIsNone(restored.get(eid))

    def test_crash_after_unlink_before_confirmation(self):
        t = self.now
        eid = self.event('a', t + 1, t + 2)
        path = self.segment('a', t, t + 10)
        self.retention.prepare_recordings('a', [(str(path.relative_to(self.rec.root)), t, t + 10)])
        path.unlink()
        restored = Events(self.events.folder)
        Retention(self.rec, restored)
        self.assertIsNone(restored.get(eid))

    def test_open_event_active_and_stale(self):
        t = self.now
        eid = self.event('a', t + 1)
        self.retention.active_ids = lambda: {eid}
        self.retention.recordings_removed('a', [(t, t + 10)])
        self.assertIsNotNone(self.events.get(eid))
        self.retention.active_ids = lambda: set()
        self.retention.recordings_removed('a', [(t, t + 10)])
        self.assertIsNone(self.events.get(eid))

    def test_default_thirty_days_preserves_recorded_motion(self):
        t = time.time() - 40 * 86400
        journal = Events(self.events.folder, keep_days=30)
        eid = journal.add('motion', 'a', snapshot=b'jpeg', started=t, retention='archive')['id']
        journal.end(eid, t + 1)
        self.segment('a', t - 10, t + 10)
        journal.cleanup()
        self.assertIsNotNone(Events(self.events.folder).get(eid))

    def test_snapshot_unlink_failure_retried_after_restart(self):
        t = self.now
        eid = self.event('a', t, t + 2)
        snapshot = self.events.snaps / (eid + '.jpg')
        original_unlink = Path.unlink
        def fail_snapshot(path, *args, **kwargs):
            if path == snapshot:
                raise OSError('snapshot disk failure')
            return original_unlink(path, *args, **kwargs)
        with patch.object(Path, 'unlink', fail_snapshot):
            self.retention.camera_removed('a')
        self.assertTrue(snapshot.exists())
        self.assertIsNone(self.events.snapshot_path(eid))
        Events(self.events.folder)
        self.assertFalse(snapshot.exists())

    def test_quota_batches_archive_scan_for_many_segments(self):
        t = self.now
        for i in range(20):
            self.segment('a', t + i * 20, t + i * 20 + 10)
        with patch.object(self.retention, '_remaining', wraps=self.retention._remaining) as scan:
            quota.enforce(self.rec, [{'id': 'a', 'quota_gb': 0}], on_removed=self.retention.recordings_removed)
        self.assertEqual(scan.call_count, 1)

    def test_root_identity_change_fails_closed(self):
        t = self.now
        eid = self.event('a', t + 1, t + 2)
        path = self.segment('a', t, t + 10)
        self.retention.prepare_recordings('a', [(str(path.relative_to(self.rec.root)), t, t + 10)])
        path.unlink()
        self.retention._root_identity = (-1, -1)
        with self.assertRaises(OSError):
            self.retention.recordings_removed('a', [(t, t + 10)])
        self.assertIsNotNone(self.events.get(eid))

    def test_recorder_camera_list_includes_disabled(self):
        from types import SimpleNamespace
        from rackrec.alarms import Alarms
        cfg = SimpleNamespace(cameras=[{'id': 'a', 'enabled': False, 'record': 'off'},
                                       {'id': 'b', 'enabled': True, 'record': 'off'}])
        alarms = object.__new__(Alarms)
        alarms.app = SimpleNamespace(cfg=cfg)
        self.assertEqual({c['id'] for c in alarms.recorder_cams()}, {'a', 'b'})

    def test_interrupted_camera_removal_recovers_on_restart(self):
        t = self.now
        eid = self.event('a', t, t + 2)
        self.retention.prepare_camera_removal('a')
        restored = Events(self.events.folder)
        Retention(self.rec, restored)
        self.assertIsNone(Events(self.events.folder).get(eid))
        eid = self.event('b', t, t + 2)
        self.retention.prepare_camera_removal('b')
        self.rec.get_cameras = lambda: [{'id': 'b'}]
        Retention(self.rec, Events(self.events.folder))
        self.assertIsNotNone(Events(self.events.folder).get(eid))
        self.assertFalse((self.events.folder / '.retention-deleted-b').exists())

    def test_union_and_partial_event(self):
        t = self.now
        complete = self.event('a', t + 5, t + 15)
        partial = self.event('a', t - 1, t + 5)
        self.retention.recordings_removed('a', [(t, t + 10), (t + 10, t + 20)])
        self.assertIsNone(self.events.get(complete))
        self.assertIsNotNone(self.events.get(partial))


if __name__ == '__main__':
    unittest.main()
