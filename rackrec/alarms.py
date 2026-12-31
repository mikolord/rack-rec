"""Glue between cameras and what happens to them: motion detectors (ours on video, or the camera's own ONVIF events),
the event journal, «record on motion» (the recorder writes, prune_motion later removes the quiet pieces), online/offline
and Telegram. The modules themselves (events, motion, onvif_events, schedule, notify) are Codex's; this file only wires them."""
import os, threading, time
from datetime import datetime

from . import events, eventclip, motion, notify, onvif_events, schedule

DEFAULT_NOTIFY = {'motion': True, 'offline': True, 'system': True, 'object': True, 'quiet': []}
OFFLINE_AFTER = 2            # failed checks in a row (45 s apart) before «camera is offline»: one lost knock is not news


class Alarms:
    def __init__(self, app, folder, log=print):
        self.app, self.log = app, log
        s = app.cfg.data['settings']
        self.events = events.Events(folder, keep_days=int(s.get('eventDays', 30)))
        self.notifier = notify.Notifier(self.notify_settings, log=log)
        self.lock = threading.Lock()
        self.open = {}               # camera id -> pending timestamps or active event id
        self.fails = {}              # camera id -> failed checks in a row
        self.offline = set()
        self.listeners = []          # fn(camera id, 'start'|'end'|'object') — extensions that react to motion
        self.hooks = []              # fn(kind, camera id, text, data) — rules of action
        self.motion =motion.MotionWatch(self.video_cams, self.on_motion, log=log)
        self.cam_events = onvif_events.CameraEvents(self.camera_cams, self.on_motion, log=log)
        self.motion.start()
        self.cam_events.start()
        self._stop = threading.Event()
        threading.Thread(target=self._loop, daemon=True).start()

    # ---- what each part should look at
    def motion_cfg(self, cam, now=None):
        """the detector this camera needs: its own setting, or — when it records on motion or guards — ours with default sensitivity;
        its guard zones (if any) limit where motion counts"""
        m = cam.get('motion')
        if not (isinstance(m, dict) and m.get('source') in ('video', 'camera')):
            m = None
            ai = self.app.cfg.data.get('frigate') or {}
            local = (ai.get('enabled') and ai.get('source') == 'local' and cam.get('id') in ai.get('localCameras', ()))
            if schedule.mode_at(cam, now or datetime.now()) == 'motion' or self.guarded(cam):
                m = {'source': 'video', 'sens': 5}
            elif local:
                # The AI fallback must never change existing camera, guard or recording settings.
                m = {'source': 'video', 'sens': ai.get('sensitivity', 8)}
        if m and m['source'] == 'video':
            zones = [z.get('pts') for z in cam.get('zones') or [] if isinstance(z, dict) and z.get('on', True) and len(z.get('pts') or []) >= 3]
            if zones:
                m = dict(m, zones=zones)
        return m

    # ---- guard: «Снято» (off) / «Дома» (home: only perimeter cameras) / «Ушёл» (away: perimeter and inside cameras)
    def arm_mode(self):
        try:
            a = self.app.cfg.data['settings'].get('arm')
        except (AttributeError, KeyError, TypeError):
            return 'off'
        return a if a in ('home', 'away') else 'off'

    def guarded(self, cam):
        g, a = cam.get('guard'), self.arm_mode()
        return (a == 'away' and g in ('perimeter', 'inside')) or (a == 'home' and g == 'perimeter')

    def _cams(self, source):
        out = []
        for c in list(self.app.cfg.cameras):
            m = self.motion_cfg(c) if c.get('enabled', True) else None
            if m and m['source'] == source:
                out.append(dict(c, motion=m))
        return out

    def video_cams(self):
        return self._cams('video')

    def camera_cams(self):
        return self._cams('camera')

    def recorder_cams(self):
        """the recorder writes while the schedule says continuous OR motion (quiet motion-mode pieces are pruned later);
        a camera that records «по движению» writes shorter pieces, so the cut around the event appears sooner"""
        now = datetime.now()
        out = []
        for c in list(self.app.cfg.cameras):
            mode = schedule.mode_at(c, now)
            out.append(dict(c, record='continuous' if mode in ('continuous', 'motion') else 'off',
                            segment_time=60 if mode == 'motion' else None))
        return out

    def notify_settings(self):
        s = self.app.cfg.data['settings']
        return {'telegram': s.get('telegram', {}), 'notify': dict(DEFAULT_NOTIFY, **(s.get('notify') or {})),
                'email': s.get('email', {}), 'webhook': s.get('webhook', {})}

    # ---- motion
    def on_motion(self, cid, phase, info):
        """called from a detector thread: never block it (the snapshot may take seconds)"""
        for fn in list(getattr(self, 'listeners', ())):            # e.g. «light on motion» (api_light): each in its own thread
            threading.Thread(target=self._listen, args=(fn, cid, phase), daemon=True).start()
        if phase == 'object':
            threading.Thread(target=self._object, args=(cid, info.get('kind')), daemon=True).start()
            return
        # Snapshot decoding can take longer than the motion itself. Keep each
        # start/end pair independent, even when two snapshots finish out of order.
        with self.lock:
            if phase == 'start':
                if cid in self.open:
                    return
                pending = {'start': time.time()}
                self.open[cid] = pending
            else:
                eid = self.open.pop(cid, None)
                if eid is None:
                    return
                if isinstance(eid, dict):
                    eid['end'] = time.time()
                    return
        if phase == 'start':
            threading.Thread(target=self._start, args=(cid, info, pending), daemon=True).start()
        else:
            self._end(eid)

    def _listen(self, fn, cid, phase):
        try:
            fn(cid, phase)
        except Exception:
            self.log('Движение: не сработало дополнительное действие')

    def hook(self, kind, cid='', text='', data=None):
        """tell the extensions what happened (the rules of action listen here)"""
        for fn in list(getattr(self, 'hooks', ())):
            try:
                threading.Thread(target=fn, args=(kind, str(cid), str(text), dict(data or {})), daemon=True).start()
            except Exception:
                pass

    def _start(self, cid, info, pending):
        cam = self.app.cfg.camera(cid)
        if not cam:
            with self.lock:
                if self.open.get(cid) is pending:
                    self.open.pop(cid, None)
            return
        jpeg = None
        try:
            jpeg = self.app.snapshot(cam)
        except Exception:
            pass
        src = info.get('source') or 'video'
        alarm = self.guarded(cam)
        data = {'score': round(float(info.get('score') or 0), 3), 'source': src}
        if alarm:
            data['alarm'] = self.arm_mode()
        try:
            # Serialize creation with camera removal, including a delayed snapshot.
            with self.lock:
                if not self.app.cfg.camera(cid):
                    if self.open.get(cid) is pending:
                        self.open.pop(cid, None)
                    return
                mode = 'archive' if schedule.needs_recording(cam, datetime.fromtimestamp(pending['start'])) else 'independent'
                ev = self.events.add('motion', cid, ('Тревога: движение в охраняемой зоне' if alarm else 'Движение') + (' (детектор камеры)' if src == 'camera' else ''),
                                     data, jpeg, started=pending['start'], retention=mode)
                if self.open.get(cid) is pending:
                    self.open[cid] = ev['id']
        except Exception:
            with self.lock:
                if self.open.get(cid) is pending:
                    self.open.pop(cid, None)
            return
        if 'end' in pending:
            self._end(ev['id'], pending['end'])
        self.hook('alarm' if alarm else 'motion', cid, ev.get('text') or 'Движение', data)
        bridge = getattr(self.app, 'analytics', None)
        if bridge is not None:
            bridge.submit(cid, ev['id'], jpeg)
        if alarm:
            self.notifier.event(dict(ev, kind='alarm'), cam.get('name', ''), jpeg)
        else:
            self.notifier.event(ev, cam.get('name', ''), jpeg)

    OBJECT_TEXT = {'human': 'Человек', 'vehicle': 'Машина', 'animal': 'Животное'}

    def _object(self, cid, kind):
        """the camera itself recognised a person / vehicle / animal: mark the running motion event (waiting a moment for it
        to appear: the camera sends «human» a fraction before «motion») and tell the owner once per minute per camera and kind"""
        cam = self.app.cfg.camera(cid)
        if not cam or kind not in self.OBJECT_TEXT:
            return
        eid = ''
        for _ in range(20):
            with self.lock:
                eid = self.open.get(cid)
            if isinstance(eid, str):
                break
            time.sleep(.25)
        if isinstance(eid, str):
            try:
                self.events.tag(eid, kind)
            except Exception:
                pass
        jpeg = None
        try:
            jpeg = self.app.snapshot(cam)
        except Exception:
            pass
        self.notifier.event({'kind': 'object', 'cam': cid, 'text': self.OBJECT_TEXT[kind]}, cam.get('name', ''), jpeg)
        self.hook('object', cid, self.OBJECT_TEXT[kind], {'kind': kind})

    def _end(self, eid, ended=None):
        try:
            self.events.end(eid, ended)
        except Exception:
            pass

    # ---- online / offline (from the server's 45-second knock)
    def camera_state(self, cam, ok, err=''):
        cid = cam['id']
        if ok:
            self.fails[cid] = 0
            if cid in self.offline:
                self.offline.discard(cid)
                self._add('online', cam, 'Камера снова на связи')
                self.hook('online', cid, 'Камера снова на связи')
            return
        self.fails[cid] = self.fails.get(cid, 0) + 1
        if self.fails[cid] == OFFLINE_AFTER and cid not in self.offline:
            self.offline.add(cid)
            ev = self._add('offline', cam, 'Камера не на связи' + (': ' + err if err else ''))
            if ev:
                self.notifier.event(ev, cam.get('name', ''))
            self.hook('offline', cid, 'Камера не на связи' + (': ' + err if err else ''))

    def _add(self, kind, cam, text):
        try:
            return self.events.add(kind, cam['id'], text)
        except Exception:
            return None

    # ---- background: record-on-motion pruning, journal cleanup
    def _loop(self):
        last_clean = 0
        last_archive_check = None
        while not self._stop.wait(60):
            for cam in list(self.app.cfg.cameras):
                try:
                    if cam.get('record') == 'motion' or isinstance(cam.get('schedule'), dict):
                        # keep only the footage around the events, cut exactly (pre/post seconds per camera)
                        eventclip.prune_events(self.app.recorder, cam, self.events,
                                               int(cam.get('pre_rec') or 10), int(cam.get('post_rec') or 20),
                                               locks=getattr(self.app, 'locks', None), log=self.log, min_age=330,
                                               on_removed=getattr(getattr(self.app, 'retention', None), 'recordings_removed', None))
                except Exception:
                    self.log('Запись по движению: не удалось убрать лишние куски')
            retention = getattr(self.app, 'retention', None)
            if retention is not None:
                retention.retry_pending()
            if time.time() - last_clean > 3600:
                last_clean = time.time()
                try:
                    self.events.keep_days = int(self.app.cfg.data['settings'].get('eventDays', 30))
                    active = getattr(self.app, '_active_events', self.active_event_ids)
                    self.events.cleanup(active_ids=active())
                    today = datetime.now().date()
                    if retention is not None and last_archive_check != today:
                        retention.expire_unrecorded()
                        last_archive_check = today
                except Exception:
                    pass

    def active_event_ids(self):
        with self.lock:
            return {eid for eid in self.open.values() if isinstance(eid, str)}

    def camera_removed(self, cid, retention):
        """After config removal, block delayed motion creation and purge analytics."""
        with self.lock:
            self.open.pop(cid, None)
            return retention.camera_removed(cid)

    def status(self):
        st = dict(self.motion.status())
        for cid, v in self.cam_events.status().items():
            if v.get('state') != 'off':
                st[cid] = dict(v, source='camera')
        with self.lock:
            moving = set(self.open)
        for cid in st:
            st[cid] = dict(st[cid], moving=cid in moving)
        return st

    def stop_all(self):
        self._stop.set()
        self.motion.stop_all()
        self.cam_events.stop_all()
        self.notifier.close(5)
