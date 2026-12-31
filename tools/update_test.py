"""Safe GitHub updates: private access, archive validation, boot and rollback."""
import contextlib
import http.cookiejar
import http.client
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from email.message import Message
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from rackrec import api_update as u, update_boot as boot
from srvtest import TestServer


def check(label, condition):
    print(('ok   ' if condition else 'FAIL ') + label)
    assert condition, label


def make_archive(extra=None, version='9.0.0'):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('repo/rackrec/__init__.py', '')
        z.writestr('repo/rackrec/__main__.py', 'pass\n')
        z.writestr('repo/rackrec/server.py', "VERSION = '" + version + "'\n")
        z.writestr('repo/web/index.html', '<html></html>')
        z.writestr('repo/web/sw.js', '')
        z.writestr('repo/web/app.js', "window.RR_BUILD='" + version + "';\n")
        if extra:
            extra(z)
    return buf.getvalue()


class Response:
    def __init__(self, data):
        self.data = data
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self, size): return self.data[:size]


class RedirectOpener:
    def __init__(self, location):
        self.requests = []
        self.location = location
    def open(self, request, timeout=0):
        self.requests.append(request)
        if len(self.requests) == 1:
            headers = Message()
            headers['Location'] = self.location
            raise urllib.error.HTTPError(request.full_url, 302, 'redirect', headers, None)
        return Response(b'archive')


with tempfile.TemporaryDirectory() as temp:
    updates = os.path.join(temp, 'updates')
    state_path = os.path.join(updates, 'state.json')
    with patch.object(boot, 'UPDATES', updates), patch.object(boot, 'STATE', state_path):
        folder = u._stage(make_archive(), 'v9.0.0', 'a' * 40)
        check('valid archive staged', os.path.isfile(os.path.join(updates, 'versions', folder, 'web', 'index.html')))
        for label, blob in [
            ('path traversal rejected', make_archive(lambda z: z.writestr('repo/web/../../escape', 'x'))),
            ('version mismatch rejected', make_archive(version='8.0.0')),
        ]:
            try:
                u._stage(blob, 'v9.0.0', 'a' * 40)
            except u.UpdateError:
                print('ok   ' + label)
            else:
                raise AssertionError(label)
        check('failed validation leaves only the valid package', os.listdir(os.path.join(updates, 'versions')) == [folder])
        def symlink(z):
            entry = zipfile.ZipInfo('repo/web/link')
            entry.create_system = 3
            entry.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(entry, '/data/config.json')
        try:
            u._stage(make_archive(symlink), 'v9.0.0', 'a' * 40)
        except u.UpdateError:
            print('ok   archive symlinks rejected')
        else:
            raise AssertionError('symlink accepted')
        class Timer:
            def __init__(self, delay, callback): self.callback = callback
            def start(self): pass
        with patch.object(u, 'check', return_value={'newer': True, 'tag': 'v9.0.0', 'sha': 'a' * 40}), \
             patch.object(u, '_get', return_value=make_archive()), patch.object(u, '_token', return_value='secret'), \
             patch.object(u.threading, 'Timer', Timer):
            u._job.clear()
            u._job['running'] = True
            u._run('v9.0.0', 'a' * 40, '0.56.0')
        check('restarts prevent a second simultaneous update', u._job.get('running') and u._job.get('done'))
        staged = boot.read_state()
        check('complete update stages a pending version', u._job.get('done') and staged.get('status') == 'pending' and staged.get('toVersion') == '9.0.0')
        boot.save_state({'active': folder, 'previous': '', 'status': 'pending', 'attempts': 0})
        class ExecCalled(Exception): pass
        with patch.object(boot, '_base_version', return_value=(0, 56, 0)), \
             patch.object(boot.os, 'chdir'), patch.object(boot.os, 'execve', side_effect=ExecCalled):
            for n in (1, 2):
                try:
                    boot.boot()
                except ExecCalled:
                    check('boot attempt ' + str(n), boot.read_state()['attempts'] == n)
            boot.boot()
            check('failed update rolls back after three starts', boot.read_state()['status'] == 'rolled_back' and not boot.read_state()['active'])
        boot.save_state({'active': ['invalid']})
        boot.boot()
        check('invalid active version does not block the base image', boot.read_state()['active'] == ['invalid'])
        boot.save_state({'active': folder, 'status': 'pending', 'attempts': 'invalid'})
        boot.boot()
        check('invalid boot counter rolls back', boot.read_state()['status'] == 'rolled_back')
        boot.save_state({'active': folder, 'status': 'pending', 'attempts': 1})
        with patch.dict(os.environ, {'RR_UPDATE_ACTIVE': folder}):
            boot.mark_healthy()
        check('successful boot marked healthy', boot.read_state()['status'] == 'ok')

# Exercise the actual process replacement, not only the selection logic.
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    base = root / 'base'
    data = root / 'data'
    active = 'v9.0.0-123456abcdef'
    release = data / 'viora-updates' / 'versions' / active
    for folder, version in ((base, '0.56.0'), (release, '9.0.0')):
        package = folder / 'rackrec'
        package.mkdir(parents=True)
        (folder / 'web').mkdir()
        (folder / 'web' / 'index.html').write_text('ok', encoding='utf8')
        (package / '__init__.py').write_text('', encoding='utf8')
        (package / '__main__.py').write_bytes((Path(__file__).resolve().parent.parent / 'rackrec' / '__main__.py').read_bytes())
        (package / 'update_boot.py').write_bytes((Path(__file__).resolve().parent.parent / 'rackrec' / 'update_boot.py').read_bytes())
        (package / 'server.py').write_text("VERSION = '" + version + "'\n" +
            "def main():\n from . import update_boot\n update_boot.mark_healthy()\n print(VERSION)\n", encoding='utf8')
    state = data / 'viora-updates' / 'state.json'
    state.write_text(json.dumps({'active': active, 'previous': '', 'status': 'pending'}), encoding='utf8')
    env = dict(os.environ, RR_DATA=str(data), RR_WEB=str(base / 'web'), PYTHONPATH=str(base))
    env.pop('RR_UPDATE_ACTIVE', None)
    process = subprocess.run([sys.executable, '-m', 'rackrec'], cwd=base, env=env, capture_output=True, text=True, timeout=15)
    check('actual launcher starts staged version', process.returncode == 0 and process.stdout.strip() == '9.0.0')
    check('staged process marks boot healthy', json.loads(state.read_text(encoding='utf8'))['status'] == 'ok')

opener = RedirectOpener('https://codeload.github.com/owner/repo/zip/abc')
with patch.object(u.urllib.request, 'build_opener', return_value=opener):
    check('archive redirect follows safely', u._get(u.API + '/zipball/' + 'a' * 40, 'secret-token', 100, True) == b'archive')
check('token never forwarded to archive host', opener.requests[0].get_header('Authorization') == 'Bearer secret-token' and not opener.requests[1].get_header('Authorization'))
unsafe = RedirectOpener('https://example.com/archive')
with patch.object(u.urllib.request, 'build_opener', return_value=unsafe):
    try:
        u._get(u.API + '/zipball/' + 'a' * 40, 'secret-token', 100, True)
    except u.UpdateError:
        print('ok   untrusted redirect rejected')
    else:
        raise AssertionError('untrusted redirect accepted')

with patch.object(u, '_json', return_value=[{'name': 'v9.0.0', 'commit': {'sha': 'a' * 40}}]) as github:
    with patch.object(u, '_token', side_effect=AssertionError('token must not be read')):
        result = u.check('0.56.2')
    check('public version check needs no token', result['newer'] and github.call_args.args[1] == '')

with TestServer() as s:
    check('anonymous cannot access updates', s.call('GET', '/api/update', anon=True)[0] == 401)
    check('automatic checks opt in', not s.call('GET', '/api/update')[1]['autoCheck'])
    check('invalid preference rejected', s.call('PUT', '/api/update/preferences', {'enabled':'false'})[0] == 400)
    check('preference saved', s.call('PUT','/api/update/preferences',{'enabled':False})[1]['enabled'] is False)
    status = s.call('GET', '/api/update')[1]
    check('administrator sees no token', status.get('configured') is False and 'token' not in status)
    jar = next(handler.cookiejar for handler in s.op.handlers if hasattr(handler, 'cookiejar'))
    cookie = next(iter(jar))
    connection = http.client.HTTPConnection('127.0.0.1', s.port, timeout=10)
    headers = {'Cookie': cookie.name + '=' + cookie.value, 'Content-Type': 'application/json'}
    for endpoint in ('check', 'apply', 'rollback'):
        connection.request('POST', '/api/update/' + endpoint, body='{}', headers=headers)
        first = connection.getresponse()
        first.read()
        connection.request('GET', '/api/update', headers={'Cookie': cookie.name + '=' + cookie.value})
        second = connection.getresponse()
        second.read()
        check('update ' + endpoint + ' keeps connection usable', first.status in (200, 400) and second.status == 200)
    connection.close()
    token = 'github_pat_' + 'x' * 30
    check('administrator can save token', s.call('POST', '/api/update/token', {'token': token})[0] == 200)
    status = s.call('GET', '/api/update')[1]
    check('stored token is not returned', status.get('configured') is True and token not in json.dumps(status))
    s.call('POST', '/api/users', {'name': 'viewer', 'password': 'viewer-password', 'role': 'viewer'})
    browser = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def call_as_viewer(method, path, payload=None):
        request = urllib.request.Request(s.base + path, method=method,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={'Content-Type': 'application/json'} if payload is not None else {})
        try:
            with browser.open(request, timeout=10) as response:
                return response.status
        except urllib.error.HTTPError as error:
            return error.code
    check('viewer login succeeds', call_as_viewer('POST', '/api/login', {'name': 'viewer', 'password': 'viewer-password'}) == 200)
    check('viewer cannot manage updates', call_as_viewer('GET', '/api/update') == 403 and call_as_viewer('POST', '/api/update/token', {'token': token}) == 403)

print('ВСЁ OK')
