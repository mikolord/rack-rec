"""Archive size and retention forecast, without probing video."""
import shutil
import time
from pathlib import Path


def usage(recorder):
    now = time.time()
    cams = {}
    for folder in Path(recorder.root).iterdir():
        if folder.is_symlink() or not folder.is_dir() or recorder.path(folder.name) is None:
            continue
        days = recorder.days(folder.name)
        segments = [s for day in days for s in recorder.segments(folder.name, day)]
        size = sum(s['size'] for s in segments)
        recent_bytes, duration = 0, 0
        for s in segments:
            start, end = s['start'], s['end']
            overlap = max(0, min(now, end) - max(now-7200, start))
            if end > start and overlap:
                recent_bytes += s['size'] * overlap / (end-start)
                duration += overlap
        cams[folder.name] = dict(bytes=size, days=len(days),
                                 first=min((s['start'] for s in segments), default=None),
                                 last=max((s['end'] for s in segments), default=None),
                                 bitrate=recent_bytes*8/duration if duration else 0)
    return dict(total=sum(c['bytes'] for c in cams.values()), cams=cams)


def forecast(recorder, keep_days=14, min_free_pct=10):
    used = usage(recorder)
    disk = shutil.disk_usage(recorder.root)
    daily = sum(c['bitrate'] for c in used['cams'].values()) / 8 * 86400
    reserve = disk.total * max(0, min(100, min_free_pct)) / 100
    capacity = max(0, disk.free + used['total'] - reserve)
    days_fit = capacity / daily if daily else None
    limited = 'disk' if days_fit is not None and days_fit < keep_days else 'days'
    if days_fit is None:
        text = 'Недостаточно записей для прогноза'
    elif limited == 'disk':
        text = f'Хватит примерно на {days_fit:.1f} суток: раньше срока хранения ({keep_days}) кончится место'
    else:
        text = f'Места хватит на срок хранения: {keep_days} суток'
    return dict(free=disk.free, disk=disk.total, daily=daily, days_fit=days_fit, limited_by=limited, text=text)
