"""Extension points: a copy of the package gets a working, a public and a broken rackrec/api_*.py; the server must serve
the first two, report the third and keep running.    python tools/ext_test.py"""
import http.cookiejar, json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = []


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


tmp = tempfile.mkdtemp(prefix='rr-ext-')
shutil.copytree(os.path.join(ROOT, 'rackrec'), os.path.join(tmp, 'rackrec'), ignore=shutil.ignore_patterns('__pycache__'))
open(os.path.join(tmp, 'rackrec', 'api_zz_good.py'), 'w', encoding='utf-8').write('''
from . import ext
STARTED = []

@ext.on_start
def start(app):
    STARTED.append(len(app.cfg.cameras))

@ext.route('GET', r'zz/hello/(\\w+)')
def hello(h, app, m):
    return h.send(200, {'hi': m.group(1), 'started': STARTED})

@ext.route('POST', r'zz/echo')
def echo(h, app, m):
    return h.send(200, {'got': h.body()})

@ext.route('GET', r'zz/public', public=True)
def pub(h, app, m):
    return h.send(200, {'public': True})
''')
open(os.path.join(tmp, 'rackrec', 'api_zz_broken.py'), 'w', encoding='utf-8').write('import nonexistent_module_xyz\n')
s = socket.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()
env = dict(os.environ, RR_DATA=os.path.join(tmp, 'data'), RR_REC=os.path.join(tmp, 'rec'), RR_LIVE=os.path.join(tmp, 'live'),
           RR_PORT=str(port), RR_WEB=os.path.join(ROOT, 'web'), RR_AUTOSEARCH='0', PYTHONUNBUFFERED='1')
proc = subprocess.Popen([sys.executable, '-m', 'rackrec'], cwd=tmp, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
BASE = f'http://127.0.0.1:{port}'
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def call(method, path, body=None, opener=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Content-Type': 'application/json'} if body is not None else {})
    try:
        r = (opener or op).open(req, timeout=20)
        return r.status, json.loads(r.read().decode() or '{}')
    except urllib.error.HTTPError as e:
        return e.code, {}


try:
    for _ in range(60):
        try:
            urllib.request.urlopen(BASE + '/api/state', timeout=1); break
        except Exception:
            time.sleep(0.2)
    anon = urllib.request.build_opener()
    check('публичный маршрут расширения без входа', call('GET', '/api/zz/public', opener=anon) == (200, {'public': True}))
    check('закрытый маршрут без входа — 401', call('GET', '/api/zz/hello/x', opener=anon)[0] == 401)
    call('POST', '/api/setup', {'password': 'correct horse'})
    c, r = call('GET', '/api/zz/hello/world')
    check('маршрут расширения после входа', c == 200 and r['hi'] == 'world' and r['started'] == [0], str(r))
    check('POST с телом', call('POST', '/api/zz/echo', {'a': 1}) == (200, {'got': {'a': 1}}))
    c, r = call('GET', '/api/ext')
    check('список расширений: рабочее загружено, сломанное — с причиной', 'api_zz_good' in r.get('loaded', []) and 'api_zz_broken' in r.get('failed', {})
          and 'nonexistent_module_xyz' in r['failed']['api_zz_broken'], str(r))
    check('сломанное расширение не уронило сервер', call('GET', '/api/state')[0] == 200)
    check('встроенные маршруты главнее', call('GET', '/api/state')[1].get('version'))
finally:
    proc.terminate()
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()
    shutil.rmtree(tmp, ignore_errors=True)

print('\nВСЁ OK' if not fails else f'\nПРОВАЛЕНО: {len(fails)}: ' + '; '.join(fails))
sys.exit(1 if fails else 0)
