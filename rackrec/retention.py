"""Conservative event retention, driven only by confirmed archive deletions."""
from bisect import bisect_right
from datetime import datetime
import math
import json
import tempfile
import time
import os
from pathlib import Path
import re


class Retention:
    def __init__(self, recorder, events, active_ids=None):
        self.recorder = recorder
        self.events = events
        self.active_ids = active_ids or (lambda: set())
        stat = recorder.root.stat()
        self._root_identity = (stat.st_dev, stat.st_ino)
        self._removing = set()
        # Complete interrupted camera removals before any API can serve events.
        self._retry_removals(startup=True)
        self.retry_pending(startup=True)

    def _retry_removals(self, startup=False):
        for marker in self.events.folder.glob('.retention-deleted-*'):
            cid = marker.name[len('.retention-deleted-'):]
            if self.recorder._valid_id(cid) and not marker.is_symlink() and cid not in self._removing:
                configured = {c['id'] for c in self.recorder.get_cameras()}
                try:
                    if cid in configured:
                        if startup:
                            marker.unlink(missing_ok=True)
                    else:
                        self._finish_camera_removed(cid, marker)
                except (OSError, ValueError):
                    continue

    def _remaining(self, cid):
        """Strictly enumerate one camera. A missing/unmounted disk fails closed."""
        root = self.recorder.root
        stat = root.stat()
        if (stat.st_dev, stat.st_ino) != self._root_identity or not self.recorder._valid_id(cid):
            raise OSError('Archive root changed or camera id invalid')
        camera = root / cid
        if camera.is_symlink() or not camera.is_dir():
            raise OSError('Camera archive unavailable')
        intervals = []
        with os.scandir(camera) as days:
            for day in days:
                if day.is_symlink():
                    raise OSError('Unexpected archive symlink')
                if not day.is_dir(follow_symlinks=False) or not self.recorder._valid_day(day.name):
                    continue
                with os.scandir(day.path) as files:
                    for entry in files:
                        if not entry.name.endswith('.mp4'):
                            continue
                        if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                            raise OSError('Unexpected archive file')
                        try:
                            start = datetime.strptime(day.name + ' ' + entry.name, '%Y-%m-%d %H-%M-%S.mp4').timestamp()
                            end = max(start, entry.stat(follow_symlinks=False).st_mtime)
                        except (ValueError, OSError) as exc:
                            raise OSError('Cannot determine archive interval') from exc
                        intervals.append((start, end))
        return intervals

    def _state_path(self, cid):
        if not self.recorder._valid_id(cid):
            raise ValueError('Invalid camera id')
        return self.events.folder / ('.retention-ranges-' + cid + '.json')

    def _load(self, cid):
        path = self._state_path(cid)
        if path.is_symlink():
            raise OSError('Invalid retention state')
        try:
            with path.open(encoding='utf-8') as stream:
                state = json.load(stream)
        except FileNotFoundError:
            return {'ranges': [], 'pending': [], 'dirty': False, 'root': list(self._root_identity)}
        if not isinstance(state, dict) or not isinstance(state.get('ranges'), list) or not isinstance(state.get('pending'), list):
            raise ValueError('Invalid retention state')
        if state.get('root') != list(self._root_identity):
            raise OSError('Archive identity changed')
        return state

    def _save(self, cid, state):
        path = self._state_path(cid)
        fd, tmp = tempfile.mkstemp(prefix='.retention-tmp-', dir=self.events.folder)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                json.dump(state, stream, allow_nan=False, separators=(',', ':'))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    @staticmethod
    def _merge(spans):
        result = []
        for start, end in sorted((float(a), float(b)) for a, b in spans):
            if not math.isfinite(start) or not math.isfinite(end) or end < start:
                raise ValueError('Invalid deleted archive interval')
            # File timestamps have one-second precision; tolerate their rounding.
            if result and start <= result[-1][1] + 1:
                result[-1][1] = max(result[-1][1], end)
            else:
                result.append([start, end])
        return result

    def prepare_recordings(self, cid, records):
        """Durably record a batch of (relative path, start, end) before unlink."""
        with self.recorder.lock:
            stat = self.recorder.root.stat()
            if (stat.st_dev, stat.st_ino) != self._root_identity:
                raise OSError('Archive root changed')
            state = self._load(cid)
            known = {item[0] for item in state['pending']}
            for rel, start, end in records:
                parts = Path(rel).parts
                if (len(parts) != 3 or parts[0] != cid or self.recorder.path(rel) != str(self.recorder.root / rel)
                        or not self.recorder._valid_day(parts[1])
                        or not re.fullmatch(r'\d{2}-\d{2}-\d{2}\.mp4', parts[2])):
                    raise ValueError('Invalid archive path')
                span = self._merge([(start, end)])[0]
                item = [rel, *span]
                if rel not in known:
                    known.add(rel)
                    state['pending'].append(item)
            state['dirty'] = True
            self._save(cid, state)

    def recordings_removed(self, cid, ranges):
        """Persist confirmed removals before attempting any journal cleanup."""
        with self.recorder.lock:
            state = self._load(cid)
            state['ranges'] = self._merge(state['ranges'] + list(ranges))
            state['dirty'] = True
            self._save(cid, state)
            return self._process(cid, state)

    def _process(self, cid, state):
        # Prove disk and camera are readable before interpreting a missing path.
        remaining = self._remaining(cid)
        pending = []
        confirmed = []
        for rel, start, end in state['pending']:
            path = self.recorder.path(rel)
            if path is None or not rel.startswith(cid + '/'):
                raise ValueError('Invalid pending archive path')
            try:
                os.lstat(path)
            except FileNotFoundError:
                confirmed.append((start, end))
            else:
                # The file still exists. Do not retain an unconfirmed deletion
                # or attribute a later external removal to this attempt.
                continue
        state['pending'] = pending
        state['ranges'] = self._merge(state['ranges'] + confirmed)
        # Commit confirmation before touching the journal. Failed writes leave
        # the previous pending items intact for the next retry.
        self._save(cid, state)
        spans = state['ranges']
        now = time.time()
        active = self.active_ids()
        kept = self._merge(remaining)
        deleted_start = [a for a, _ in spans]
        kept_start = [a for a, _ in kept]
        # Only unfinished matches need to survive across passes. In particular,
        # do not accumulate a permanent catalogue of every historical segment.
        needed = {i for i, (_, b) in enumerate(spans) if b >= now - 330}
        deferred = bool(needed)

        def at(t):
            ix = bisect_right(deleted_start, t) - 1
            return ix if ix >= 0 and t <= spans[ix][1] else None

        def selected(ev):
            nonlocal deferred
            if ev.get('kind') != 'motion' or ev.get('retention') == 'independent':
                return False
            start = ev['t']
            end = ev.get('end')
            i = at(start)
            if ev['id'] in active or (end is None and start > now - 3600):
                if i is not None:
                    needed.add(i)
                    deferred = True
                return False
            if end is None:
                # A stale open event might have continued into a later clip.
                if kept and kept[-1][1] >= start:
                    if i is not None:
                        needed.add(i)
                    return False
                end = start
            if not isinstance(end, (int, float)) or not math.isfinite(end) or end < start:
                return False
            j = at(end)
            pos = bisect_right(kept_start, end) - 1
            overlaps = pos >= 0 and kept[pos][1] >= start
            if i is not None and j is not None and not overlaps:
                return True
            for index in (i, j):
                if index is not None:
                    needed.add(index)
            return False

        removed = self.events.remove_matching(selected, camera=cid)
        state['ranges'] = [spans[i] for i in sorted(needed)]
        state['dirty'] = bool(state['pending']) or deferred
        if state['dirty'] or state['ranges']:
            self._save(cid, state)
        else:
            self._state_path(cid).unlink(missing_ok=True)
        return removed

    def expire_unrecorded(self):
        """A schedule can request recording while the main stream is down.

        Once per day, give finished events with *no* footage the independent
        lifetime. Require a fully readable archive on the same filesystem.
        Never infer that a missing camera directory is an empty recording.
        """
        removed = []
        active = self.active_ids()
        for cid, candidates in self.events.expired_recording_candidates().items():
            try:
                with self.recorder.lock:
                    kept = self._merge(self._remaining(cid))
                    starts = [a for a, _ in kept]
                    orphan_ids = set()
                    for eid, (start, end) in candidates.items():
                        pos = bisect_right(starts, end) - 1
                        if eid not in active and (pos < 0 or kept[pos][1] < start):
                            orphan_ids.add(eid)
                    if not orphan_ids:
                        continue
                    # Re-check both timestamps if a delayed update raced the scan.
                    def orphan(ev):
                        return (ev['id'] in orphan_ids and ev.get('retention') == 'archive'
                                and candidates[ev['id']] == (ev['t'], ev.get('end')))

                    removed.extend(self.events.remove_matching(orphan, camera=cid))
            except (OSError, ValueError, OverflowError):
                continue
        return removed

    def retry_pending(self, startup=False):
        """Retry at startup and periodically, one scan per affected camera."""
        if not startup:
            self._retry_removals()
        for path in self.events.folder.glob('.retention-ranges-*.json'):
            cid = path.name[len('.retention-ranges-'):-len('.json')]
            if not self.recorder._valid_id(cid) or path.is_symlink():
                continue
            try:
                with self.recorder.lock:
                    state = self._load(cid)
                    if state.get('dirty') or state['pending']:
                        self._process(cid, state)
            except (OSError, ValueError):
                continue

    def camera_removed(self, cid):
        """Remove this camera's analytics even when its archive is unavailable."""
        if not self.recorder._valid_id(cid):
            raise ValueError('Invalid camera id')
        marker = self.prepare_camera_removal(cid)
        try:
            return self._finish_camera_removed(cid, marker)
        finally:
            self._removing.discard(cid)

    def prepare_camera_removal(self, cid):
        """Persist intent before the camera config is saved."""
        if not self.recorder._valid_id(cid):
            raise ValueError('Invalid camera id')
        marker = self.events.folder / ('.retention-deleted-' + cid)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        try:
            fd = os.open(marker, flags, 0o600)
        except FileExistsError:
            if marker.is_symlink() or not marker.is_file():
                raise OSError('Invalid camera removal marker')
        else:
            with os.fdopen(fd, 'wb') as stream:
                stream.flush()
                os.fsync(stream.fileno())
        self._removing.add(cid)
        return marker

    def cancel_camera_removal(self, cid):
        if not self.recorder._valid_id(cid):
            raise ValueError('Invalid camera id')
        self._removing.discard(cid)
        (self.events.folder / ('.retention-deleted-' + cid)).unlink(missing_ok=True)

    def _finish_camera_removed(self, cid, marker):
        removed = self.events.remove_matching(lambda ev: ev.get('kind') == 'motion' and ev.get('cam') == cid)
        self._state_path(cid).unlink(missing_ok=True)
        marker.unlink()
        return removed
