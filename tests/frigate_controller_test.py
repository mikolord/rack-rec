"""Contract of the optional Frigate service. Never start, access or clean a real service."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'frigate'))
import managed

ITEM = dict(id='1234abcd', labels=['person', 'truck'], fps=2, minScore=75,
            zones=[[[0, 0], [1, 0], [0.5, 0.8]]])


class ControllerTest(unittest.TestCase):
    def test_detect_only(self):
        cfg = managed.configuration([dict(ITEM, url='unused://example.invalid', path='ignore', name='not-forwarded')])
        self.assertFalse(cfg['record']['enabled'] or cfg['mqtt']['enabled'] or cfg['telemetry']['version_check'])
        primary = cfg['cameras']['cam_1234abcd']
        source, = primary['ffmpeg']['inputs']
        self.assertEqual(source['roles'], ['detect'])
        self.assertEqual(source['path'], 'unix:/exchange/video-1234abcd.sock')
        self.assertEqual(primary['objects']['filters']['person']['threshold'], .75)
        self.assertEqual(primary['snapshots']['required_zones'], ['area_0'])
        self.assertEqual(primary['detect']['fps'], 2)
        self.assertNotIn('example.invalid', json.dumps(cfg))
        self.assertNotIn('not-forwarded', json.dumps(cfg))

    def test_invalid_configuration(self):
        for items in ([], [ITEM, ITEM], [dict(ITEM, id='../input')], [dict(ITEM, fps=11)],
                      [dict(ITEM, labels=['unknown'])], [dict(ITEM, minScore=True)],
                      [dict(ITEM, zones=[[[0, 0], [float('nan'), 0], [1, 1]]])],
                      [dict(ITEM, id='%08x' % i) for i in range(17)]):
            with self.assertRaises(ValueError):
                managed.configuration(items)

    def test_generation_and_acknowledgment(self):
        ctrl = managed.Controller()
        ctrl.current = ctrl.target = 'isolated'
        ctrl.child = Mock()
        ctrl.ready, ctrl.generation = True, 3
        eid = '1766592300.135-cat'
        with patch.object(managed, 'api') as api:
            for request in [dict(op='events', generation=2), dict(op='ack', generation=3, ids=['wrong']),
                            dict(op='event', id='../../other', generation=3),
                            dict(op='snapshot', id='../bad', generation=3), dict(op='unknown', generation=3)]:
                with self.assertRaises(ValueError):
                    ctrl.command(request)
            api.assert_not_called()
            self.assertTrue(ctrl.command(dict(op='ack', generation=3, ids=[eid])))
            api.assert_called_once_with('events/', {'event_ids': [eid]})
            ctrl.target = 'changed'
            with self.assertRaises(ValueError):
                ctrl.command(dict(op='events', generation=3))

    def test_idle_lease_and_recovery(self):
        ctrl = managed.Controller()
        process = Mock(pid=99999)
        process.poll.return_value = None
        with (patch.object(managed.time, 'monotonic', return_value=1000) as now,
              patch.object(managed.os, 'waitpid', return_value=(0, 0)),
              patch.object(managed.os, 'killpg') as kill,
              patch.object(managed, 'discard') as discard,
              patch.object(managed, 'pressure', return_value=False),
              patch.object(managed.Path, 'write_text') as write,
              patch.object(managed.subprocess, 'Popen', return_value=process) as start,
              patch.object(managed, 'api', return_value={'cameras': {'cam_1234abcd': {'process_fps': 2}}})):
            self.assertEqual(ctrl.command({'op': 'hello'})['protocol'], 1)
            ctrl.command({'op': 'sync', 'cameras': []})
            start.assert_not_called()
            write.assert_not_called()
            self.assertEqual(ctrl.command({'op': 'sync', 'cameras': [ITEM]})['phase'], 'running')
            self.assertEqual(ctrl.command({'op': 'sync', 'cameras': [ITEM]})['generation'], 1)
            start.assert_called_once()
            now.return_value += managed.LEASE + 1
            ctrl.tick()
            process.terminate.assert_called_once()
            self.assertIsNone(ctrl.target)
            process.poll.return_value = 0
            ctrl.tick()
            self.assertIsNone(ctrl.child)
            self.assertFalse(ctrl.ready)
            kill.assert_called_once()
            self.assertEqual(discard.call_count, 2)
            start.assert_called_once()

    def test_discard_requires_isolation(self):
        with patch.object(managed, 'check_sandbox', side_effect=ValueError), patch.object(managed.Path, 'iterdir') as scan:
            with self.assertRaises(ValueError):
                managed.discard()
            scan.assert_not_called()


if __name__ == '__main__':
    unittest.main()
