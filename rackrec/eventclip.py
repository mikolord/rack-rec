"""Event recording: the archive keeps only the footage around the events, cut exactly.

The recorder writes the day as usual. When the recorder prunes a camera that records «по движению»,
the pieces around every event are cut into a separate file (stream copy, without re-encoding) and the
quiet rest of the day is deleted. So the archive holds the event itself and a little before and after it,
not the whole five-minute piece. If ffmpeg is not available, the old behaviour is kept: the whole
pieces around the event stay, the quiet ones are deleted.

    pre  — seconds before the event that are kept
    post — seconds after the event that are kept
"""
from datetime import datetime
import os
from pathlib import Path
import subprocess
import tempfile
import time

from . import archive, ff, schedule as sched


def intervals(events, cid, pre=10, post=20, now=None, kinds=('motion',)):
    """the ranges to keep: around every event, merged so that close events make one clip"""
    now = time.time() if now is None else float(now)
    try:
        rows = events.query(t_to=now+max(0, pre), cam=cid, kinds=list(kinds), limit=1000000)
    except TypeError:
        rows = []
    out = []
    for e in rows or []:
        try:
            start = float(e['t']) - max(0, pre)
            end = float(e.get('end') or now) + max(0, post)
        except (KeyError, TypeError, ValueError):
            continue
        if end > start:
            out.append((start, end))
    out.sort()
    merged = []
    for a, b in out:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


def _motion_only(cam, start, end):
    """the range lies wholly in a «по движению» part of the schedule"""
    ticks = [start, end-.001]
    ticks.extend(range(int(start//60+1)*60, int(end), 60))
    for t in ticks:
        try:
            if sched.mode_at(cam, datetime.fromtimestamp(t)) != 'motion':
                return False
        except (OSError, OverflowError, ValueError):
            return False
    return True


def _cut(recorder, plan, out_path, with_audio=False, timeout=120):
    """one file from the planned pieces (stream copy)"""
    listing = archive._concat_text(recorder, plan)
    if not ff.FFMPEG:
        raise ValueError('В системе нет ffmpeg')
    output = Path(out_path).resolve()
    temporary = None
    try:
        with tempfile.TemporaryDirectory(prefix='rackrec-event-') as folder:
            concat = Path(folder) / 'input.ffconcat'
            concat.write_text(listing, encoding='utf-8')
            fd, temporary = tempfile.mkstemp(prefix='.clip-', suffix='.mp4', dir=output.parent)
            os.close(fd)
            command = [ff.FFMPEG, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                       '-f', 'concat', '-safe', '0', '-protocol_whitelist', 'file', '-i', str(concat)]
            if with_audio:
                command += ['-map', '0:v:0', '-map', '0:a:0?', '-c', 'copy']
            else:
                command += ['-map', '0:v:0', '-an', '-c', 'copy']
            command += ['-t', str(sum(b-a for _, a, b in plan)), '-movflags', '+faststart', temporary]
            subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE, check=True, timeout=timeout)
        if not Path(temporary).stat().st_size:
            raise ValueError('Отрезок пустой')
        os.replace(temporary, output)
        return output
    except subprocess.TimeoutExpired:
        raise ValueError('Нарезка заняла слишком много времени') from None
    except (OSError, subprocess.CalledProcessError):
        raise ValueError('Не удалось вырезать запись') from None
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def _name(start, taken):
    """the file name of the clip: the time it starts, like the recorder's own pieces"""
    # A name encodes the recording start time. Never move a clip minutes
    # forward, or into the next day, just to resolve a filename collision.
    initial = datetime.fromtimestamp(start)
    for step in range(2):
        stamp = datetime.fromtimestamp(start + step)
        if stamp.date() != initial.date():
            break
        moment = stamp.strftime('%H-%M-%S')
        if moment not in taken:
            return moment
    return None


class _null:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _source_groups(segments, ranges):
    """Two independent events may still share one source file. Plan them
    together so deleting that file can never destroy the other event.
    """
    sources = iter(sorted(segments, key=lambda s: s['start']))
    source = next(sources, None)
    through = float('-inf')
    groups = []
    for a, b in ranges:
        if groups and through >= a:
            groups[-1][1] = max(groups[-1][1], b)
        else:
            groups.append([a, b])
        while source and source['start'] <= b:
            through = max(through, source['end'])
            source = next(sources, None)
    return groups


def prune_events(recorder, cam, events, pre=10, post=20, now=None, kinds=('motion',), locks=None, log=print,
                 on_removed=None, min_age=0):
    """cut the footage around the events and delete the quiet rest.
    -> (the new clips, the deleted files)"""
    now = time.time() if now is None else float(now)
    cid = cam['id']
    ranges = intervals(events, cid, pre, post, now, kinds)
    if not ranges:
        return [], []
    if not ff.FFMPEG:
        if locks is not None:
            # The legacy whole-segment pruner cannot honour pinned ranges.
            return [], []
        # no ffmpeg — keep the old behaviour: the whole pieces around the event stay, the quiet ones go
        return [], sched.prune_motion(recorder, events, cam, pre=pre, post=post, now=now, on_removed=on_removed)
    lock = getattr(recorder, 'lock', None)
    with (lock if lock else _null()):
        segments = [s for d in recorder.days(cid) for s in recorder.segments(cid, d)]
        state = recorder.status().get(cid, {}).get('state')
        current = max(segments, key=lambda s: s['start'], default=None) if state == 'recording' else None
        clips, deleted = [], []
        deleted_ranges = []
        for start, end in _source_groups(segments, ranges):
            if not _motion_only(cam, start, end):
                continue                       # continuous recording: the footage is already there
            try:
                plan = archive.plan_clip(segments, start, end)
            except ValueError:
                continue
            used = {rel for rel, _, _ in plan}
            if not used or (current and current['file'] in used):
                continue                       # the piece is still being written: it will be cut later
            selected = [s for s in segments if s['file'] in used]
            if any(s['end'] > now - min_age for s in selected):
                continue  # wait for delayed recognition and the requested post-roll
            if len(selected) == 1 and selected[0]['start'] >= start - 1 and selected[0]['end'] <= end + 1:
                continue  # already a clip; never repeatedly shift/remux the file
            if not all(_motion_only(cam, s['start'], s['end']) for s in selected):
                continue
            if locks is not None:
                # a pinned piece is not ours to cut or delete
                if any(locks.covers(cid, s['start'], s['end']) for s in segments if s['file'] in used):
                    continue
            day = time.strftime('%Y-%m-%d', time.localtime(start))
            folder = recorder.path(f'{cid}/{day}')
            if folder is None:
                continue
            taken = {s['file'].rsplit('/', 1)[-1][:-4] for s in segments if s['file'].startswith(f'{cid}/{day}/')}
            name = _name(start, taken)
            if name is None or name != datetime.fromtimestamp(start).strftime('%H-%M-%S') and pre < 2:
                continue
            out = Path(folder) / f'{name}.mp4'
            try:
                _cut(recorder, plan, out, with_audio=bool(cam.get('audio_rec') and cam.get('audio')))
            except ValueError:
                continue
            try:
                stamp = min(end, time.time())
                os.utime(out, (stamp, stamp))         # the end of the clip, not the time of the cut
            except OSError:
                pass
            clips.append(f'{cid}/{day}/{name}.mp4')
            owner = getattr(on_removed, '__self__', None)
            prepare = getattr(owner, 'prepare_recordings', None)
            if prepare is not None:
                prepare(cid, [(s['file'], s['start'], s['end']) for s in segments if s['file'] in used])
            for rel in used:
                path = recorder.path(rel)
                if path and Path(path).is_file():
                    try:
                        Path(path).unlink()
                        deleted.append(rel)
                        deleted_ranges.extend((s['start'], s['end']) for s in segments if s['file'] == rel)
                    except OSError:
                        pass
            segments = [s for s in segments if s['file'] not in used]
        if on_removed is not None and deleted_ranges:
            on_removed(cid, deleted_ranges)
    return clips, deleted
