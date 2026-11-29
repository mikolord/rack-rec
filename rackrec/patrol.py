"""Обход пресетов (патруль), авто-поворот и пресеты по расписанию.

Маршрут — это камера, список её пресетов и правило обхода:
    mode 'cycle' — по кругу (1 → 2 → 3 → 1 …)
    mode 'back'  — туда-обратно (1 → 2 → 3 → 2 → 1 …)
    mode 'auto'  — медленное непрерывное вращение (ContinuousMove)

Маршруты живут в settings.ptzPatrol, расписание пресетов — в settings.ptzPresetPlan.
"""
import threading
import time

from . import ptz

MODES = ('cycle', 'back', 'auto')
MODE_TEXT = {'cycle': 'По кругу', 'back': 'Туда-обратно', 'auto': 'Авто-поворот'}
MIN_DWELL, MAX_DWELL = 5, 3600
AUTO_SPEED = 0.05          # slow enough not to shake the picture
AUTO_SECONDS = 8


def route_fields(d, cam_ids=None):
    """-> (route, error). Unknown cameras and empty preset lists are rejected."""
    if not isinstance(d, dict):
        return None, 'Неверный маршрут'
    cid = str(d.get('cam') or '')
    if not cid:
        return None, 'Не выбрана камера'
    if cam_ids is not None and cid not in {str(c) for c in cam_ids}:
        return None, 'Камера не найдена'
    presets = []
    for p in (d.get('presets') or [])[:32]:
        p = str(p)
        if p and p not in presets:
            presets.append(p)
    if not presets:
        return None, 'Выберите хотя бы одну позицию'
    mode = str(d.get('mode') or 'cycle')
    if mode not in MODES:
        return None, 'Режим: ' + ' | '.join(MODES)
    try:
        dwell = int(d.get('dwell') or 30)
    except (TypeError, ValueError):
        dwell = 30
    result = {'cam': cid, 'presets': presets, 'mode': mode,
              'dwell': max(MIN_DWELL, min(MAX_DWELL, dwell)),
              'enabled': bool(d.get('enabled', True))}
    name = str(d.get('name') or '').strip()[:80]
    if name:
        result['name'] = name
    holds = d.get('holds')
    if holds is not None:
        if not isinstance(holds, list) or len(holds) != len(presets):
            return None, 'Укажите время для каждой позиции'
        try:
            result['holds'] = [max(MIN_DWELL, min(MAX_DWELL, int(x))) for x in holds]
        except (TypeError, ValueError, OverflowError):
            return None, 'Неверное время позиции'
    schedule = d.get('schedule')
    if schedule:
        if not isinstance(schedule, dict):
            return None, 'Неверное расписание маршрута'
        try:
            start, end = int(schedule['from']), int(schedule['to'])
            days = schedule.get('days', list(range(7)))
            if not isinstance(days, list) or not days or any(type(day) is not int or not 0 <= day <= 6 for day in days):
                raise ValueError()
            if not 0 <= start < 1440 or not 0 <= end < 1440 or start == end:
                raise ValueError()
        except (TypeError, KeyError, ValueError, OverflowError):
            return None, 'Укажите дни и разное время начала и окончания'
        result['schedule'] = {'from': start, 'to': end, 'days': sorted(set(days))}
    return result, None


def plan_fields(d, cam_ids=None):
    """-> (plan, error): one preset of a camera for a time window"""
    if not isinstance(d, dict):
        return None, 'Неверное расписание'
    cid = str(d.get('cam') or '')
    if not cid:
        return None, 'Не выбрана камера'
    if cam_ids is not None and cid not in {str(c) for c in cam_ids}:
        return None, 'Камера не найдена'
    preset = str(d.get('preset') or '')[:512]
    if not preset:
        return None, 'Не выбрана позиция'
    try:
        start = float(d.get('from'))
        end = float(d.get('to'))
    except (TypeError, ValueError):
        return None, 'Неверное время'
    if not (0 <= start <= 24 and 0 <= end <= 24) or start == end:
        return None, 'Время: от 0 до 24, начало и конец не должны совпадать'
    return {'cam': cid, 'preset': preset, 'from': start, 'to': end}, None


def route_due(route, timestamp=None):
    """Daily or weekday window; overnight belongs to the day it started."""
    import datetime
    schedule = route.get('schedule')
    if not schedule:
        return True
    now = datetime.datetime.fromtimestamp(time.time() if timestamp is None else timestamp)
    minute = now.hour * 60 + now.minute
    try:
        start, end = int(schedule['from']), int(schedule['to'])
        days = schedule['days']
        if start < end:
            return now.weekday() in days and start <= minute < end
        return (now.weekday() in days and minute >= start) or ((now.weekday() - 1) % 7 in days and minute < end)
    except (KeyError, TypeError, ValueError):
        return False


class Patrol:
    """the patrol of the cameras: a background thread that walks the presets"""

    def __init__(self, app, log=print):
        self.app, self.log = app, log
        self.lock = threading.RLock()
        self.state = {}              # route id -> {'next': int, 'at': float, 'fail': float}
        self._applied = {}           # camera id -> the preset the schedule has set
        self._plan_at = 0.0
        self._stop = threading.Event()
        threading.Thread(target=self._loop, daemon=True).start()

    # ---- the routes
    def routes(self):
        rows = self.app.cfg.data['settings'].get('ptzPatrol')
        return list(rows) if isinstance(rows, list) else []

    def route(self, rid):
        return next((r for r in self.routes() if r.get('id') == rid), None)

    def running(self):
        with self.lock:
            return sorted(self.state)

    def start(self, rid):
        """the route starts walking the presets"""
        route = self.route(rid)
        if not route:
            return False
        if not route.get('presets'):
            return False
        with self.lock:
            self.state[rid] = {'next': 0, 'at': 0.0, 'fail': 0.0}
        return True

    def stop(self, rid):
        with self.lock:
            self.state.pop(rid, None)
        return True

    def stop_all(self):
        with self.lock:
            self.state.clear()

    # ---- the background work
    def _loop(self):
        while not self._stop.wait(1):
            try:
                self._tick()
            except Exception:
                pass
            try:
                self._plan_tick()
            except Exception:
                pass

    def _plan_tick(self):
        """the schedule of the presets: check it once a minute"""
        now = time.time()
        if now - self._plan_at < 30:
            return
        self._plan_at = now
        want = self.plan_at(now)
        if not want:
            return
        for cid, preset in want.items():
            with self.lock:
                if self._applied.get(cid) == preset:
                    continue
            cam = self.app.cfg.camera(cid)
            if not cam:
                continue
            info = self._info(cid, cam)
            token = info.get('token')
            if not token:
                continue
            try:
                ptz.goto_preset(self.app.host(cam), cam.get('user') or '', cam.get('password') or '',
                                token, preset)
                with self.lock:
                    self._applied[cid] = preset
            except Exception:
                pass

    def _tick(self):
        now = time.time()
        used = set()
        for route in self.routes():
            rid = route.get('id')
            with self.lock:
                st = self.state.get(rid)
            if st is None:
                continue
            if not route.get('enabled', True):
                self.stop(rid)
                continue
            if not route_due(route, now):
                continue
            cid = route.get('cam')
            if cid in used:
                continue
            used.add(cid)
            if now - st['at'] < float(st.get('wait') or route.get('dwell') or 30):
                continue
            if now - st['fail'] < 60:            # a camera that does not answer: wait a minute
                continue
            try:
                self._step(route, st)
            except Exception:
                st['fail'] = now
                self._say('Поворот: не удалось перейти на позицию (' + str(route.get('cam') or '') + ')')
            finally:
                st['at'] = time.time()

    def _info(self, cid, cam):
        """the PTZ data of the camera: the cache first, then the camera itself"""
        cached = self.app.ptz_cache.get(cid)
        if cached and time.time() - float(cached[0] or 0) < 600:
            return cached[1] or {}
        try:
            info = ptz.ptz_info(self.app.host(cam), cam.get('user') or '', cam.get('password') or '')
        except Exception:
            return {}
        self.app.ptz_cache[cid] = (time.time(), info)
        return info

    def _step(self, route, st):
        cid = str(route.get('cam') or '')
        cam = self.app.cfg.camera(cid)
        if not cam:
            raise RuntimeError('нет камеры')
        info = self._info(cid, cam)
        token = info.get('token')
        if not token:
            raise RuntimeError('камера не поворотная')
        mode = route.get('mode') or 'cycle'
        presets = list(route.get('presets') or [])
        if mode == 'auto':
            ptz.move(self.app.host(cam), cam.get('user') or '', cam.get('password') or '',
                     token, AUTO_SPEED, 0, 0, AUTO_SECONDS)
            return
        index = int(st.get('next') or 0) % len(presets)
        ptz.goto_preset(self.app.host(cam), cam.get('user') or '', cam.get('password') or '',
                        token, presets[index])
        holds = route.get('holds') or []
        st['wait'] = holds[index] if index < len(holds) else route.get('dwell', 30)
        if mode == 'back' and len(presets) > 1:
            direction = st.get('direction', 1)
            if index == len(presets) - 1:
                direction = -1
            elif index == 0:
                direction = 1
            st['direction'] = direction
            st['next'] = index + direction
        else:
            st['next'] = (index + 1) % len(presets)

    def _say(self, text):
        try:
            self.log(text)
        except Exception:
            pass

    # ---- the schedule of the presets
    def plan(self):
        rows = self.app.cfg.data['settings'].get('ptzPresetPlan')
        return list(rows) if isinstance(rows, list) else []

    def plan_at(self, when=None):
        """the presets that must be set at this moment: {camera id: preset token}"""
        now = when or time.time()
        import datetime
        hour = datetime.datetime.fromtimestamp(now).hour + datetime.datetime.fromtimestamp(now).minute / 60
        out = {}
        for row in self.plan():
            try:
                start, end = float(row.get('from')), float(row.get('to'))
            except (TypeError, ValueError):
                continue
            if not (0 <= start <= 24 and 0 <= end <= 24) or start == end:
                continue
            inside = start <= hour < end if start < end else hour >= start or hour < end
            if inside:
                out[str(row.get('cam') or '')] = str(row.get('preset') or '')
        return out

    def stop_all_threads(self):
        self._stop.set()
