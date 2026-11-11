"""rackrec/api_tools.py through a real server: bookmarks, backup round trip, archive check, report, demo clock, job errors.    python tools/tools_api_test.py"""
import json, os, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from srvtest import TestServer  # noqa: E402

fails = []


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


with TestServer() as s:
    code, d = s.call('GET', '/api/ext')
    check('api_tools loaded', code == 200 and 'api_tools' not in json.dumps(d.get('failed', [])), d)
    code, r = s.call('POST', '/api/cameras', {'name': 'Demo', 'url': 'demo://test'})
    cid = (r.get('camera') or {}).get('id') or next((c['id'] for c in s.call('GET', '/api/state')[1]['cameras']), None)
    check('demo camera', bool(cid), r)
    code, r = s.call('POST', '/api/bookmarks', {'cam': cid, 't': 1800000000, 'text': 'Калитка'})
    check('bookmark added', r.get('ok'), r)
    code, r = s.call('GET', '/api/bookmarks?cam=' + cid)
    check('bookmark listed', len(r['bookmarks']) == 1 and r['bookmarks'][0]['text'] == 'Калитка', r)
    code, r = s.call('POST', '/api/bookmarks', {'cam': cid, 't': 'x'})
    check('bad time refused', code == 400)
    code, r = s.call('GET', '/api/bookmarks', anon=True)
    check('bookmarks need login', code == 401, code)
    code, raw = s.call('GET', '/api/backup', raw=True)
    b = json.loads(raw)
    check('backup file', code == 200 and b.get('format') == 'rack-rec-backup' and len(b['cameras']) == 1, raw[:200])
    req = urllib.request.Request(s.base + '/api/backup/preview', data=raw, method='POST', headers={'Content-Type': 'application/json'})
    pr = json.loads(s.op.open(req).read())
    check('backup preview', pr.get('ok') and pr['cameras'] == 1, pr)
    req = urllib.request.Request(s.base + '/api/backup/restore', data=b'{"nope":1}', method='POST', headers={'Content-Type': 'application/json'})
    rr = json.loads(s.op.open(req).read())
    check('junk backup refused', rr.get('ok') is False, rr)
    req = urllib.request.Request(s.base + '/api/backup/restore', data=raw, method='POST', headers={'Content-Type': 'application/json'})
    rr = json.loads(s.op.open(req).read())
    check('restore same file adds nothing', rr.get('ok') and rr['added'] == 0, rr)
    code, r = s.call('POST', '/api/archive/check', {})
    check('archive check', r.get('ok') and 'checked' in r, r)
    code, r = s.call('GET', '/api/report?day=2026-11-01')
    check('daily report', r.get('ok') and isinstance(r.get('text'), str), r)
    code, r = s.call('GET', '/api/report?day=bad')
    check('bad report day', code == 400)
    code, r = s.call('GET', f'/api/cameras/{cid}/time')
    check('demo clock', r.get('ok') and r.get('demo'), r)
    code, r = s.call('POST', f'/api/cameras/{cid}/timelapse', {'day': '2001-01-01'})
    check('timelapse without recording', r.get('ok') is False and r.get('error'), r)
    code, r = s.call('POST', f'/api/cameras/{cid}/search', {'from': 1, 'to': 2, 'sens': 5})
    check('search without recording', r.get('ok') is False and r.get('error'), r)
    code, r = s.call('GET', '/api/timelapse/000000000000')
    check('unknown job 404', code == 404)

print('ВСЁ OK' if not fails else 'ОШИБКИ: ' + ', '.join(fails))
sys.exit(1 if fails else 0)
