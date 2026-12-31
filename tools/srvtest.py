"""Test helper: a real Rack Rec server on temporary data and a free port, already logged in.

    from srvtest import TestServer          # (tools/ is on sys.path when you run python tools/x_test.py)
    with TestServer() as s:
        code, data = s.call('GET', '/api/state')                 # JSON
        code, raw = s.call('GET', '/rec/...', raw=True)          # bytes
        code, data = s.call('GET', '/api/state', anon=True)      # without the login cookie
        s.data_dir, s.rec_dir                                    # the temporary folders
        s.ffmpeg                                                 # True inside the Docker image
"""
import http.cookiejar, json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def wait_until_ready(proc, base, timeout=45):
    """Cold Docker storage may take a while. Require a real state response."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = proc.poll()
        if status is not None:
            raise RuntimeError(f'Test server exited before startup (code {status})')
        try:
            with urllib.request.urlopen(base + '/api/state', timeout=2) as response:
                state = json.load(response)
            if isinstance(state, dict) and state.get('version') and 'setupNeeded' in state:
                return
        except (OSError, ValueError):
            pass
        time.sleep(.2)
    raise TimeoutError(f'Test server failed to become ready within {timeout}s')


class TestServer:
    def __init__(self, password='correct horse', env=None, config=None):
        """config: a dict written as data/config.json before start (then no first-run setup is done)"""
        self.password, self.extra_env, self.config = password, env or {}, config
        self.ffmpeg = bool(shutil.which('ffmpeg'))

    def __enter__(self):
        self.tmp = tempfile.mkdtemp(prefix='rr-test-')
        self.data_dir, self.rec_dir = os.path.join(self.tmp, 'data'), os.path.join(self.tmp, 'rec')
        if self.config is not None:
            os.makedirs(self.data_dir)
            with open(os.path.join(self.data_dir, 'config.json'), 'w', encoding='utf-8') as fh:
                json.dump(self.config, fh)
        s = socket.socket(); s.bind(('127.0.0.1', 0)); self.port = s.getsockname()[1]; s.close()
        env = dict(os.environ, RR_DATA=self.data_dir, RR_REC=self.rec_dir, RR_LIVE=os.path.join(self.tmp, 'live'), RR_PORT=str(self.port),
                   RR_WEB=os.path.join(ROOT, 'web'), RR_AUTOSEARCH='0', RR_BIND='127.0.0.1', PYTHONUNBUFFERED='1', **self.extra_env)
        self.proc = subprocess.Popen([sys.executable, '-m', 'rackrec'], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.base = f'http://127.0.0.1:{self.port}'
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        try:
            wait_until_ready(self.proc, self.base)
            if self.config is None:
                self.call('POST', '/api/setup', {'password': self.password})
        except Exception:
            self.__exit__()
            raise
        return self

    def call(self, method, path, body=None, raw=False, anon=False, headers=None, timeout=60):
        h = dict(headers or {})
        if body is not None:
            h['Content-Type'] = 'application/json'
        req = urllib.request.Request(self.base + path, method=method, data=json.dumps(body).encode() if body is not None else None, headers=h)
        opener = urllib.request.build_opener() if anon else self.op
        try:
            r = opener.open(req, timeout=timeout)
            data = r.read()
            return r.status, (data if raw else json.loads(data.decode() or '{}'))
        except urllib.error.HTTPError as e:
            data = e.read()
            if raw:
                return e.code, data
            try:
                return e.code, json.loads(data.decode() or '{}')
            except ValueError:
                return e.code, {}

    def log(self):
        """server output so far (only after exit) — look for Traceback"""
        return self._out

    def __exit__(self, *a):
        self.proc.terminate()
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self._out = self.proc.stdout.read().decode(errors='replace') if self.proc.stdout else ''
        if self.proc.stdout:
            self.proc.stdout.close()
        shutil.rmtree(self.tmp, ignore_errors=True)
        if 'Traceback' in self._out:
            print(self._out[-2000:])
            raise AssertionError('Traceback в логе сервера')
