"""Rules of action: a trigger (movement / object / alarm / camera offline / a problem of the recorder)
+ conditions (cameras, kind of object) + actions (light, snapshot, bookmark, notification, PTZ preset).

    settings.actionRules = [{id, name, enabled, trigger, cams, objects, actions, cooldown}]

The rules live in the settings, the history of the last runs — in memory (the last 100).
"""
import collections
import secrets
import threading
import time

from . import api_light, ptz

TRIGGERS = ('motion', 'object', 'alarm', 'offline', 'system', 'online')
OBJECTS = ('human', 'vehicle', 'animal')
ACTIONS = ('light', 'snapshot', 'bookmark', 'notify', 'ptz')
CHANNELS = ('telegram', 'email', 'webhook')
TRIGGER_TEXT = {'motion': 'Движение', 'object': 'Объект (человек, машина, животное)', 'alarm': 'Тревога (охрана)',
                'offline': 'Камера пропала со связи', 'online': 'Камера снова на связи', 'system': 'Проблема регистратора'}
ACTION_TEXT = {'light': 'Свет', 'snapshot': 'Снимок', 'bookmark': 'Закладка', 'notify': 'Уведомление', 'ptz': 'Поворот камеры'}
OBJECT_TEXT = {'human': 'Человек', 'vehicle': 'Машина', 'animal': 'Животное'}


def rule_fields(d, cams=()):
    """-> (rule, error). Unknown cameras, objects and actions are dropped."""
    if not isinstance(d, dict):
        return None, 'Неверное правило'
    name = str(d.get('name') or '').strip()[:60]
    if not name:
        return None, 'Правилу нужно имя'
    trigger = str(d.get('trigger') or 'motion')
    if trigger not in TRIGGERS:
        return None, 'Триггер: ' + ' | '.join(TRIGGERS)
    known = {str(c) for c in cams}
    picked = [str(c) for c in (d.get('cams') or []) if str(c) in known][:64]
    objects = [str(o) for o in (d.get('objects') or []) if str(o) in OBJECTS][:3]
    acts = []
    for a in (d.get('actions') or [])[:10]:
        if not isinstance(a, dict):
            continue
        kind = str(a.get('type') or '')
        if kind not in ACTIONS:
            continue
        act = {'type': kind}
        if kind == 'light':
            act['on'] = bool(a.get('on', True))
        elif kind == 'notify':
            act['channels'] = [str(c) for c in (a.get('channels') or []) if str(c) in CHANNELS][:3] or ['telegram']
            act['text'] = str(a.get('text') or '').strip()[:200]
        elif kind == 'bookmark':
            act['text'] = str(a.get('text') or '').strip()[:120]
        elif kind == 'ptz':
            act['preset'] = str(a.get('preset') or '').strip()[:64]
        acts.append(act)
    if not acts:
        return None, 'У правила нет действий'
    try:
        cooldown = int(d.get('cooldown') or 0)
    except (TypeError, ValueError):
        cooldown = 0
    return {'name': name, 'enabled': bool(d.get('enabled', True)), 'trigger': trigger, 'cams': picked,
            'objects': objects, 'actions': acts, 'cooldown': max(0, min(3600, cooldown))}, None


class Actions:
    def __init__(self, app, log=print):
        self.app, self.log = app, log
        self.lock = threading.Lock()
        self.history = collections.deque(maxlen=100)
        self._last = {}
        app.alarms.hooks.append(self.on_event)

    # ---- the rules
    def rules(self):
        rows = self.app.cfg.data['settings'].get('actionRules')
        return list(rows) if isinstance(rows, list) else []

    def rule(self, rid):
        return next((r for r in self.rules() if r.get('id') == rid), None)

    # ---- the trigger
    def on_event(self, kind, cid='', text='', data=None):
        data = data or {}
        try:
            for rule in self.rules():
                if not rule.get('enabled', True):
                    continue
                if str(rule.get('trigger') or 'motion') != kind:
                    continue
                cams = [str(c) for c in (rule.get('cams') or [])]
                if cams and str(cid) not in cams:
                    continue
                objects = [str(o) for o in (rule.get('objects') or [])]
                if kind == 'object' and objects and str(data.get('kind') or '') not in objects:
                    continue
                if not self._allow(rule, kind, cid):
                    continue
                threading.Thread(target=self.run, args=(rule, kind, cid, text), daemon=True).start()
        except Exception:
            self.log('Правило: не удалось проверить условия')

    def _allow(self, rule, kind, cid):
        """the rule's own cooldown: the same rule does not fire twice in a row"""
        try:
            cooldown = int(rule.get('cooldown') or 0)
        except (TypeError, ValueError):
            cooldown = 0
        if not cooldown:
            return True
        key = (rule.get('id'), kind, str(cid))
        now = time.monotonic()
        with self.lock:
            if now - self._last.get(key, -1e9) < cooldown:
                return False
            self._last[key] = now
        return True

    # ---- the actions
    def run(self, rule, kind, cid, text):
        cam = self.app.cfg.camera(cid) if cid else None
        results = []
        for act in rule.get('actions') or []:
            try:
                results.append({'type': act.get('type'), 'text': self.do_action(act, kind, cid, text, cam)})
            except Exception as exc:
                results.append({'type': act.get('type'), 'text': 'ошибка: ' + str(exc)[:100]})
        entry = {'t': int(time.time()), 'rule': str(rule.get('name') or '')[:60], 'kind': kind, 'cam': str(cid),
                 'camName': str((cam or {}).get('name') or ''), 'text': str(text)[:140], 'actions': results}
        with self.lock:
            self.history.appendleft(entry)
        journal = getattr(self.app, 'journal', None)
        if journal is not None:
            done = '; '.join(str(r.get('text') or '') for r in results)
            journal.add('action', 'Правило «' + entry['rule'] + '»: ' + (done or 'сработало'), cid, 'info',
                        {'trigger': kind, 'actions': results})

    def do_action(self, act, kind, cid, text, cam):
        what = act.get('type')
        if what == 'light':
            if not cam:
                return 'свет: нет камеры'
            on = bool(act.get('on', True))
            api_light.switch(self.app, cam, on)
            return 'свет включён' if on else 'свет выключен'
        if what == 'snapshot':
            if not cam:
                return 'снимок: нет камеры'
            return 'снимок сделан' if self.app.snapshot(cam) else 'снимок не удался'
        if what == 'bookmark':
            if not cid:
                return 'закладка: нет камеры'
            self._bookmark(cid, act.get('text') or text or 'Правило')
            return 'закладка сделана'
        if what == 'notify':
            return self._notify(act, kind, cid, cam)
        if what == 'ptz':
            return self._ptz(act, cid, cam)
        return 'неизвестное действие'

    def _notify(self, act, kind, cid, cam):
        channels = act.get('channels') or ['telegram']
        cam_name = str((cam or {}).get('name') or '')
        message = str(act.get('text') or text or TRIGGER_TEXT.get(kind, kind))
        full = ('[' + cam_name + '] ' if cam_name else '') + message
        photo = None
        if cam:
            try:
                photo = self.app.snapshot(cam)
            except Exception:
                photo = None
        ok = self.app.alarms.notifier.send(channels, full, photo,
                                            {'kind': kind, 'camera': cam_name, 'cam': str(cid)})
        return 'сообщение отправлено' if ok else 'сообщение не отправлено'

    def _ptz(self, act, cid, cam):
        if not cam:
            return 'поворот: нет камеры'
        preset = str(act.get('preset') or '')
        if not preset:
            return 'не выбран пресет'
        info = (self.app.ptz_cache.get(cid) or (0, {}))[1]
        if not info.get('ptz'):
            return 'камера не поворотная'
        host = self.app.host(cam)
        ptz.goto_preset(host, cam.get('user') or '', cam.get('password') or '', info['token'], preset)
        return 'поворот на пресет ' + preset

    def _bookmark(self, cid, text):
        if not cid:
            return
        with self.app.cfg.lock:
            rows = self.app.cfg.data.setdefault('bookmarks', [])
            if len(rows) >= 2000:
                return
            now = int(time.time())
            rows.append({'id': secrets.token_hex(6), 'cam': str(cid), 't': now,
                         'text': str(text)[:120] or 'Правило', 'by': 'правило', 'made': now})
            self.app.cfg.save()

    # ---- the history
    def log_rows(self, limit=50):
        with self.lock:
            return list(self.history)[:max(1, min(100, int(limit or 50)))]
