"""Administrator-controlled updates from tagged GitHub commits; no recordings are touched."""
import io
import json
import os
import re
import secrets
import signal
import shutil
import stat
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from . import ext, update_boot

REPO = 'mikolord/rack-rec'
API = 'https://api.github.com/repos/' + REPO
TAG = re.compile(r'^v(\d+)\.(\d+)\.(\d+)$')
SHA = re.compile(r'^[0-9a-f]{40}$')
MAX_DOWNLOAD = 30 * 1024 * 1024
MAX_UNPACKED = 120 * 1024 * 1024
MAX_FILES = 5000
TOKEN_FILE = os.path.join(update_boot.UPDATES, 'github-token')
_lock = threading.Lock()
_job = {'running': False}
_latest = {}
_checked_at = 0
_check_error = ''
_done = threading.Event()
_wake = threading.Event()


class UpdateError(Exception):
    pass


def _token():
    try:
        with open(TOKEN_FILE, encoding='ascii') as f:
            return f.read(300).strip()
    except OSError:
        return ''


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _get(url, token='', limit=2_000_000, allow_redirect=False):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != 'https' or parsed.hostname != 'api.github.com':
        raise UpdateError('Недопустимый адрес обновления')
    headers = {'User-Agent': 'Viora-updater', 'Accept': 'application/vnd.github+json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    request = urllib.request.Request(url, headers=headers)
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        try:
            response = opener.open(request, timeout=30)
        except urllib.error.HTTPError as e:
            if allow_redirect and e.code in (301, 302, 303, 307, 308):
                location = e.headers.get('Location', '')
                target = urllib.parse.urlsplit(location)
                if target.scheme != 'https' or target.hostname != 'codeload.github.com':
                    raise UpdateError('GitHub вернул недопустимый адрес архива')
                # The credential is deliberately never forwarded to the archive host.
                response = opener.open(urllib.request.Request(location, headers={'User-Agent': 'Viora-updater'}), timeout=60)
            elif e.code in (401, 403, 404):
                raise UpdateError('GitHub не разрешил доступ к обновлению. Попробуй позже')
            else:
                raise UpdateError('GitHub не вернул обновление')
        with response:
            data = response.read(limit + 1)
        if len(data) > limit:
            raise UpdateError('Ответ GitHub слишком большой')
        return data
    except UpdateError:
        raise
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise UpdateError('Не удалось связаться с GitHub') from e


def _json(url, token):
    try:
        value = json.loads(_get(url, token))
    except (ValueError, UnicodeError) as e:
        raise UpdateError('GitHub вернул некорректный ответ') from e
    if not isinstance(value, (list, dict)):
        raise UpdateError('GitHub вернул некорректный ответ')
    return value


def _version(tag):
    m = TAG.fullmatch(tag or '')
    return tuple(map(int, m.groups())) if m else (0, 0, 0)


def check(current):
    tags = _json(API + '/tags?per_page=100', '')
    if not isinstance(tags, list):
        raise UpdateError('Не удалось получить список версий')
    choices = [x for x in tags if isinstance(x, dict) and TAG.fullmatch(str(x.get('name') or ''))
               and isinstance(x.get('commit'), dict) and SHA.fullmatch(str(x['commit'].get('sha') or ''))]
    if not choices:
        raise UpdateError('В репозитории нет версий')
    best = max(choices, key=lambda x: _version(x['name']))
    return {'tag': best['name'], 'version': best['name'][1:], 'sha': best['commit']['sha'],
            'newer': _version(best['name']) > _version('v' + current)}


def _stage(blob, tag, sha):
    if not TAG.fullmatch(tag) or not SHA.fullmatch(sha):
        raise UpdateError('Неверная версия')
    try:
        archive = zipfile.ZipFile(io.BytesIO(blob))
    except (ValueError, zipfile.BadZipFile) as e:
        raise UpdateError('Архив обновления повреждён') from e
    chosen = []
    total = 0
    with archive:
        for item in archive.infolist():
            name = item.filename
            parts = name.split('/')
            if len(parts) < 3 or parts[1] not in ('rackrec', 'web') or item.is_dir():
                continue
            if any(p in ('', '.', '..') for p in parts) or '\\' in name or ':' in name:
                raise UpdateError('Небезопасный путь в архиве')
            if stat.S_ISLNK(item.external_attr >> 16):
                raise UpdateError('В архиве обнаружена ссылка')
            total += item.file_size
            if total > MAX_UNPACKED or len(chosen) >= MAX_FILES:
                raise UpdateError('Обновление слишком большое')
            chosen.append((item, parts[1:]))
        if not chosen:
            raise UpdateError('В архиве нет программы')
        folder = tag + '-' + secrets.token_hex(6)
        root = os.path.join(update_boot.UPDATES, 'versions', folder)
        os.makedirs(root, exist_ok=False)
        validated = False
        try:
            for item, parts in chosen:
                destination = os.path.join(root, *parts)
                os.makedirs(os.path.dirname(destination), exist_ok=True)
                with archive.open(item) as source, open(destination, 'xb') as output:
                    remaining = item.file_size
                    while remaining:
                        block = source.read(min(65536, remaining))
                        if not block:
                            raise UpdateError('Архив обновления повреждён')
                        output.write(block)
                        remaining -= len(block)
            with open(os.path.join(root, 'rackrec', 'server.py'), encoding='utf-8') as f:
                match = re.search(r"^VERSION = '([0-9]+\.[0-9]+\.[0-9]+)'", f.read(4096), re.M)
            if not match or match.group(1) != tag[1:]:
                raise UpdateError('Версия в архиве не совпадает с меткой')
            for required in ('web/index.html', 'web/app.js', 'web/sw.js', 'rackrec/__main__.py'):
                if not os.path.isfile(os.path.join(root, *required.split('/'))):
                    raise UpdateError('В архиве отсутствуют файлы программы')
            with open(os.path.join(root, 'web', 'app.js'), encoding='utf-8') as f:
                if f.readline().strip() != "window.RR_BUILD='" + tag[1:] + "';":
                    raise UpdateError('Веб-интерфейс не собран для этой версии')
            for directory, _, names in os.walk(os.path.join(root, 'rackrec')):
                for name in names:
                    if name.endswith('.py'):
                        path = os.path.join(directory, name)
                        with open(path, encoding='utf-8') as f:
                            compile(f.read(), path, 'exec')
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=root,
                       RR_WEB=os.path.join(root, 'web'), RR_DATA=os.path.join(root, 'validation-data'))
            result = subprocess.run([sys.executable, '-B', '-c', 'import rackrec.server'], cwd=root, env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
            if result.returncode:
                raise UpdateError('Новая версия не прошла проверку запуска')
            validated = True
        except (OSError, ValueError, SyntaxError, UnicodeError, zipfile.BadZipFile, subprocess.TimeoutExpired) as e:
            raise UpdateError('Не удалось проверить обновление') from e
        finally:
            if not validated:
                # Only this newly created staging folder, never an installed version.
                shutil.rmtree(root, ignore_errors=True)
    return folder


def _can_apply():
    return os.name == 'posix' and os.path.exists('/.dockerenv')


def _restart():
    os.kill(os.getpid(), signal.SIGTERM)


def _run(tag, sha, current):
    global _latest
    try:
        fresh = check(current)
        if not fresh['newer'] or fresh['tag'] != tag or fresh['sha'] != sha:
            raise UpdateError('Версия изменилась; проверь обновления ещё раз')
        _job['stage'] = 'Скачиваем и проверяем версию'
        blob = _get(API + '/zipball/' + sha, '', MAX_DOWNLOAD, allow_redirect=True)
        folder = _stage(blob, tag, sha)
        state = update_boot.read_state()
        state.update(previous=state.get('active') or '', active=folder, status='pending', attempts=0,
                     fromVersion=current, toVersion=tag[1:], error='', time=int(time.time()))
        update_boot.save_state(state)
        _job.update(running=True, done=True, stage='Перезапуск')
        _latest = {}
        threading.Timer(2, _restart).start()
    except UpdateError as e:
        _job.update(running=False, error=str(e), stage='Обновление не установлено')
    except Exception:
        _job.update(running=False, error='Не удалось подготовить обновление', stage='Обновление не установлено')


def _automatic_check(app):
    global _latest, _checked_at, _check_error
    from .server import VERSION
    while not _done.is_set():
        _wake.wait(900)
        _wake.clear()
        if _done.is_set():
            break
        if not app.cfg.data['settings'].get('checkUpdates') or time.time() - _checked_at < 86400:
            continue
        with _lock:
            if _job.get('running'):
                continue
        try:
            result = check(VERSION)
            error = ''
        except UpdateError as e:
            result, error = {}, str(e)
        with _lock:
            if not _job.get('running') and app.cfg.data['settings'].get('checkUpdates'):
                _latest, _checked_at, _check_error = result, int(time.time()), error


@ext.on_start
def periodic(app):
    _done.clear()
    if app.cfg.data['settings'].get('checkUpdates'):
        _wake.set()
    threading.Thread(target=_automatic_check, args=(app,), name='release-check', daemon=True).start()


@ext.on_stop
def end_periodic():
    _done.set()
    _wake.set()


@ext.route('PUT', r'update/preferences')
def preferences(h, app, m):
    enabled = h.body().get('enabled')
    if type(enabled) is not bool:
        return h.err(400, 'Укажите режим проверки')
    with app.cfg.lock:
        app.cfg.data['settings']['checkUpdates'] = enabled
        app.cfg.save()
    _wake.set()
    return h.send(200, {'ok': True, 'enabled': enabled})


@ext.route('GET', r'update')
def status(h, app, match):
    from .server import VERSION
    state = update_boot.read_state()
    return h.send(200, {'current': VERSION, 'autoCheck': bool(app.cfg.data['settings'].get('checkUpdates')),
                        'checkedAt': _checked_at, 'checkError': _check_error, 'configured': bool(_token()), 'latest': _latest,
                        'job': dict(_job), 'state': state, 'canApply': _can_apply()}, headers={'Cache-Control': 'no-store'})


@ext.route('POST', r'update/token')
def token_set(h, app, match):
    global _latest
    token = h.body().get('token')
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_]{20,255}', token):
        return h.err(400, 'Неверный токен GitHub')
    os.makedirs(update_boot.UPDATES, exist_ok=True)
    fd = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)
    except OSError:
        pass
    with os.fdopen(fd, 'w', encoding='ascii') as f:
        f.write(token)
    _latest = {}
    return h.send(200, {'ok': True})


@ext.route('POST', r'update/check')
def check_route(h, app, match):
    h.body()
    global _latest, _checked_at, _check_error
    from .server import VERSION
    with _lock:
        if _job.get('running'):
            return h.err(409, 'Обновление уже выполняется')
        _latest = {}
        _job.clear()
        _job['running'] = False
    try:
        latest = check(VERSION)
    except UpdateError as e:
        return h.err(400, str(e))
    with _lock:
        if not _job.get('running'):
            _latest, _checked_at, _check_error = latest, int(time.time()), ''
    return h.send(200, {'ok': True, 'latest': latest})


@ext.route('POST', r'update/apply')
def apply(h, app, match):
    data = h.body()
    if h.confirm(data, what='обновление программы'):
        return
    from .server import VERSION
    if not _can_apply():
        return h.err(400, 'Обновление доступно только в Docker')
    with _lock:
        if _job.get('running'):
            return h.err(409, 'Обновление уже выполняется')
        if not _latest.get('newer') or not TAG.fullmatch(_latest.get('tag') or '') or not SHA.fullmatch(_latest.get('sha') or ''):
            return h.err(400, 'Сначала проверь доступные версии')
        _job.clear()
        _job.update(running=True, stage='Подготовка')
        thread = threading.Thread(target=_run, args=(_latest['tag'], _latest['sha'], VERSION), daemon=True)
        thread.start()
    return h.send(200, {'ok': True})


@ext.route('POST', r'update/rollback')
def rollback(h, app, match):
    data = h.body()
    if h.confirm(data, what='откат программы'):
        return
    if not _can_apply():
        return h.err(400, 'Откат доступен только в Docker')
    with _lock:
        if _job.get('running'):
            return h.err(409, 'Обновление уже выполняется')
        state = update_boot.read_state()
        if not state.get('active'):
            return h.err(400, 'Нет предыдущей версии')
        state.update(active=state.get('previous') or '', previous='', status='rolled_back', attempts=0, error='')
        update_boot.save_state(state)
        _job.clear()
        _job.update(running=True, done=True, stage='Перезапуск')
        threading.Timer(2, _restart).start()
    return h.send(200, {'ok': True})
