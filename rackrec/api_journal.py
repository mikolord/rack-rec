"""Журнал действий: что происходило в регистраторе — движение, тревоги, срабатывания правил, доставка
уведомлений, ошибки записи, входы пользователей (Surveillance Station: Log).

GET    /api/journal             -> the entries with the filters
GET    /api/journal/export.csv  -> the same, as a CSV file
POST   /api/journal/clear       -> empty the journal
"""
import os
import time
import urllib.parse

from . import ext, journal as journal_mod

HOOK_CAT = {'motion': ('motion', 'info'), 'alarm': ('alarm', 'warn'), 'object': ('object', 'info'),
            'offline': ('camera', 'warn'), 'online': ('camera', 'info'), 'system': ('system', 'warn')}
SPAM = {'motion': 60, 'object': 60}          # a busy scene must not fill the journal


def _num(value, default=None):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _list(value):
    """a filter may come as 'motion,record' or as a list"""
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        out = [str(v).strip() for v in value if str(v).strip()]
    else:
        out = [part.strip() for part in str(value).split(',') if part.strip()]
    return out or None


def _q(h):
    """the query as a plain dict"""
    raw = urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query)
    return {k: v[0] for k, v in raw.items() if v}


def _filters(h):
    """the query as the journal wants it"""
    q = _q(h)
    cats = _list(q.get('cat'))
    levels = _list(q.get('level'))
    return {
        't_from': _num(q.get('from')),
        't_to': _num(q.get('to')),
        'cats': [c for c in cats if c in journal_mod.CATEGORIES] if cats else None,
        'levels': [l for l in levels if l in journal_mod.LEVELS] if levels else None,
        'cam': (str(q.get('cam'))[:64] if q.get('cam') else None),
        'q': (str(q.get('q'))[:100] if q.get('q') else None),
    }


@ext.route('GET', r'journal')
def journal_get(h, app, m):
    j = getattr(app, 'journal', None)
    if j is None:
        return h.send(200, {'rows': [], 'total': 0, 'limit': 100, 'offset': 0, 'counts': {},
                            'categories': [{'id': c, 'text': journal_mod.CAT_TEXT.get(c, c)}
                                           for c in journal_mod.CATEGORIES],
                            'levels': [{'id': l, 'text': journal_mod.LEVEL_TEXT.get(l, l)} for l in journal_mod.LEVELS],
                            'cameras': []}, headers={'Cache-Control': 'no-store'})
    f = _filters(h)
    limit = max(1, min(500, int(_num(_q(h).get('limit'), 100) or 100)))
    offset = max(0, int(_num(_q(h).get('offset'), 0) or 0))
    rows, total = app.journal.query(limit=limit, offset=offset, **f)
    cams = {}
    for c in app.cfg.cameras:
        cams[str(c.get('id') or '')] = str(c.get('name') or '')
    for row in rows:
        row['camName'] = cams.get(row.get('cam') or '', '')
    counts = app.journal.counts(f['t_from'], f['t_to'])
    return h.send(200, {'rows': rows, 'total': total, 'limit': limit, 'offset': offset,
                        'counts': counts, 'categories': [{'id': c, 'text': journal_mod.CAT_TEXT.get(c, c)}
                                                         for c in journal_mod.CATEGORIES],
                        'levels': [{'id': l, 'text': journal_mod.LEVEL_TEXT.get(l, l)} for l in journal_mod.LEVELS],
                        'cameras': [{'id': k, 'name': v} for k, v in cams.items()]},
                  headers={'Cache-Control': 'no-store'})


@ext.route('GET', r'journal/export\.csv')
def journal_csv(h, app, m):
    f = _filters(h)
    body = app.journal.export_csv(**f).encode('utf-8')
    name = 'journal-' + time.strftime('%Y-%m-%d') + '.csv'
    return h.send(200, body, ctype='text/csv; charset=utf-8',
                  headers={'Content-Disposition': 'attachment; filename="' + name + '"',
                           'Cache-Control': 'no-store'})


@ext.route('POST', r'journal/clear')
def journal_clear(h, app, m):
    removed = app.journal.clear()
    return h.send(200, {'ok': True, 'removed': removed})


class JournalListener:
    """the sources of the journal: the events of the cameras, the rules of action, the notifications"""

    def __init__(self, app):
        self.app = app
        self.journal = app.journal
        app.alarms.hooks.append(self.on_event)
        notifier = getattr(app.alarms, 'notifier', None)
        if notifier is not None:
            notifier.on_delivery = self.on_delivery

    def on_event(self, kind, cid='', text='', data=None):
        cat, level = HOOK_CAT.get(kind, ('system', 'info'))
        self.journal.add(cat, text or kind, cid, level, data, spam=SPAM.get(kind, 0))

    def on_delivery(self, entry):
        ok = entry.get('ok')
        self.journal.add('notify', entry.get('text') or '', entry.get('cam') or '',
                         'info' if ok else 'error',
                         {'channel': entry.get('channel'), 'error': entry.get('error')})


@ext.on_start
def start(app):
    settings = app.cfg.data.get('settings') or {}
    folder = os.path.join(os.path.dirname(app.cfg.path), 'journal')
    app.journal = journal_mod.Journal(folder, keep_days=int(settings.get('journalDays', 30)),
                                      max_mb=int(settings.get('journalMaxMb', 64)),
                                      log=lambda s: print(s, flush=True))
    app.journal_listener = JournalListener(app)
    app.journal.add('system', 'Регистратор запущен', level='info')
