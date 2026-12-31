"""Local-time weekly schedules and conservative motion archive pruning."""
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
import time

MODES = ('continuous', 'motion', 'off')


def _minute(value):
    hour, minute = map(int, value.split(':'))
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ValueError('Неверное время')
    return hour*60+minute


def mode_at(cam, dt):
    schedule = cam.get('schedule')
    if not isinstance(schedule, dict):
        mode = cam.get('record', 'off')
        return mode if mode in MODES else 'off'
    mode = schedule.get('default', 'off')
    mode = mode if mode in MODES else 'off'
    minute, weekday = dt.hour*60+dt.minute, dt.weekday()
    for rule in schedule.get('rules', []):
        try:
            start, end = _minute(rule['from']), _minute(rule['to'])
            days, candidate = rule['days'], rule['mode']
            if candidate not in MODES:
                continue
            if start < end:
                match = weekday in days and start <= minute < end
            elif start > end:
                match = (weekday in days and minute >= start) or ((weekday-1)%7 in days and minute < end)
            else:
                match = weekday in days
            if match:
                mode = candidate
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
    return mode


def needs_recording(cam, dt):
    return bool(cam.get('enabled', True) and mode_at(cam, dt) in ('continuous', 'motion'))


def prune_motion(recorder, events, cam, pre=10, post=20, min_age=300, now=None, on_removed=None):
    now = time.time() if now is None else float(now)
    cid, removed = cam['id'], []
    # Open/long events must be included even if their start precedes the archive day.
    rows = events.query(t_to=now+max(0, pre), cam=cid, kinds=['motion'], limit=1000000)
    intervals = [(e['t']-max(0, pre), e.get('end', now)+max(0, post)) for e in rows]
    with getattr(recorder, 'lock', nullcontext()):
        segments = [s for d in recorder.days(cid) for s in recorder.segments(cid, d)]
        state = recorder.status().get(cid, {}).get('state')
        current = max(segments, key=lambda s: s['start'], default=None) if state == 'recording' else None
        candidates = []
        for s in segments:
            if s is current or s['end'] > now-max(0, min_age) or s['end'] <= s['start']:
                continue
            # Keep segments spanning a continuous/off boundary; never discard their continuous part.
            ticks = [s['start'], s['end']-.001]
            ticks.extend(range(int(s['start']//60+1)*60, int(s['end']), 60))
            if any(mode_at(cam, datetime.fromtimestamp(t)) != 'motion' for t in ticks):
                continue
            if any(a <= s['end'] and b >= s['start'] for a, b in intervals):
                continue
            path = recorder.path(s['file'])
            if path and Path(path).is_file():
                candidates.append((s, Path(path)))
        prepare = getattr(getattr(on_removed, '__self__', None), 'prepare_recordings', None)
        if prepare and candidates:
            prepare(cid, [(s['file'], s['start'], s['end']) for s, _ in candidates])
        deleted = []
        for s, path in candidates:
            try:
                path.unlink()
            except FileNotFoundError:
                continue
            removed.append(s['file'])
            deleted.append((s['start'], s['end']))
        if deleted and on_removed:
            on_removed(cid, deleted)
    return removed


def describe(schedule):
    names = {'continuous': 'постоянно', 'motion': 'по движению', 'off': 'выключено'}
    if not isinstance(schedule, dict):
        return 'Расписание не задано'
    parts = []
    weekdays = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']
    for rule in schedule.get('rules', []):
        try:
            _minute(rule['from']); _minute(rule['to'])
            days = sorted(set(rule['days']))
            label = ('Будни' if days == list(range(5)) else 'Выходные' if days == [5, 6]
                     else 'Ежедневно' if days == list(range(7)) else ','.join(weekdays[d] for d in days if 0 <= d < 7))
            parts.append(f"{label} {rule['from']}–{rule['to']} {names[rule['mode']]}")
        except (KeyError, TypeError, ValueError):
            continue
    parts.append('остальное ' + names.get(schedule.get('default'), 'выключено'))
    return '; '.join(parts)
