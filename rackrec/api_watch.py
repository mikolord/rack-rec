"""The recorder watches itself and tells the owner in Telegram (switch «Проблемы регистратора» in Settings → Notifications):
  * it started after an unclean stop (power loss, crash, `docker kill`) — a marker file is removed only on a clean shutdown;
  * a serious problem appeared (no space on the disk, a recording stopped, a camera has been offline for over 5 minutes) — once per 6 hours per problem.
Quiet hours and the anti-spam rules are the Notifier's own."""
import os, threading, time
from . import ext

REPEAT = 6 * 3600
_sent = {}


def _marker(app):
    return os.path.join(os.path.dirname(app.snapdir), 'running')


def _say(app, text):
    try:
        app.alarms.notifier.event({'kind': 'system', 'text': text})
    except Exception:
        pass
    try:
        app.alarms.hook('system', '', str(text)[:200])       # the journal of actions
    except Exception:
        pass


@ext.on_start
def start(app):
    m = _marker(app)
    _marker_path[:] = [m]
    crashed = os.path.exists(m)
    try:
        open(m, 'w').write(str(int(time.time())))
    except OSError:
        pass

    def loop():
        time.sleep(25)                                    # let the network and the cameras come up first
        if crashed:
            _say(app, 'Регистратор запущен после неожиданной остановки (пропадало питание или была ошибка). Записи за время простоя нет.')
        while True:
            try:
                now = time.time()
                for p in app.problems():
                    if p['level'] != 'bad':
                        continue
                    cam = app.cfg.camera(p['cam']) if p['cam'] else None
                    text = (cam['name'] + ': ' if cam else '') + p['text'] + '. ' + p['fix']
                    key = (p['cam'], p['text'])
                    if now - _sent.get(key, 0) > REPEAT:
                        _sent[key] = now
                        _say(app, text)
                for k in [k for k, t in _sent.items() if now - t > REPEAT * 2]:
                    del _sent[k]
            except Exception as exc:
                # the recorder may be stopping right now: no traceback, just a line in the log
                print('Проблемы регистратора: ' + type(exc).__name__, flush=True)
            time.sleep(60)
    threading.Thread(target=loop, daemon=True).start()


@ext.on_stop
def stop():
    try:
        os.remove(_marker_path[0])
    except (OSError, KeyError, IndexError):
        pass


_marker_path = []
