"""Boot a staged update from the data volume, with a bounded automatic rollback."""
import json
import os
import re
import sys
import time

TAG = re.compile(r'^v(\d+)\.(\d+)\.(\d+)-([0-9a-f]{12})$')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get('RR_DATA', '/data')
UPDATES = os.path.join(DATA, 'viora-updates')
STATE = os.path.join(UPDATES, 'state.json')


def read_state():
    try:
        with open(STATE, encoding='utf-8') as f:
            state = json.load(f)
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(state):
    os.makedirs(UPDATES, exist_ok=True)
    path = STATE + '.tmp'
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    os.replace(path, STATE)


def _version(value):
    m = re.fullmatch(r'(\d+)\.(\d+)\.(\d+)', str(value))
    return tuple(map(int, m.groups())) if m else (0, 0, 0)


def _base_version():
    try:
        with open(os.path.join(ROOT, 'rackrec', 'server.py'), encoding='utf-8') as f:
            m = re.search(r"^VERSION = '([0-9]+\.[0-9]+\.[0-9]+)'", f.read(4096), re.M)
        return _version(m.group(1)) if m else (0, 0, 0)
    except OSError:
        return (0, 0, 0)


def boot():
    if os.environ.get('RR_UPDATE_ACTIVE'):
        return
    state = read_state()
    active = state.get('active') or ''
    m = TAG.fullmatch(active) if isinstance(active, str) else None
    if not m:
        return
    path = os.path.join(UPDATES, 'versions', active)
    if not os.path.isfile(os.path.join(path, 'rackrec', 'server.py')) or not os.path.isfile(os.path.join(path, 'web', 'index.html')):
        state.update(active=state.get('previous') or '', previous='', status='rolled_back', attempts=0,
                     error='Файлы обновления недоступны; возвращена предыдущая версия')
        save_state(state)
        return boot()
    if tuple(map(int, m.groups()[:3])) <= _base_version():
        state.update(active='', previous='', status='ok', attempts=0, error='')
        save_state(state)
        return
    if state.get('status') == 'pending':
        previous_attempts = state.get('attempts', 0)
        attempts = previous_attempts + 1 if type(previous_attempts) is int and previous_attempts >= 0 else 3
        if attempts >= 3:
            state.update(active=state.get('previous') or '', previous='', status='rolled_back', attempts=0,
                         error='Новая версия не запустилась; возвращена предыдущая')
            save_state(state)
            return boot()
        state['attempts'] = attempts
        save_state(state)
    env = dict(os.environ, RR_UPDATE_ACTIVE=active, RR_WEB=os.path.join(path, 'web'))
    os.chdir(path)
    os.execve(sys.executable, [sys.executable, '-m', 'rackrec'], env)


def mark_healthy():
    active = os.environ.get('RR_UPDATE_ACTIVE')
    state = read_state()
    if active and state.get('active') == active and state.get('status') == 'pending':
        state.update(status='ok', attempts=0, error='', checked=int(time.time()))
        save_state(state)
