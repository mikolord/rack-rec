"""Copy finished recording segments to an FTP / FTPS server (a second NAS, a hosting, a router with a USB disk).

Two ways to use it, one switch (`keep_local_hours`):
  * copy:      every finished 5-minute file is also sent to the server; the local archive stays as it is (keep_local_hours = -1)
  * stream:    files are sent right after they are finished and removed locally after `keep_local_hours` (0 = at once), so the disk
               is only a buffer and the FTP server holds the archive. If the server is down, files wait on the disk and catch up later.

ffmpeg cannot write a reliable recording straight into FTP, so Rack Rec records to the local disk first; this is the standard way.
Only standard library (ftplib). The password is never logged and never returned by the API."""
import json, os, re, threading, time
import ftplib, ssl

STATE_FILE = 'uploaded.json'
SCAN_EVERY = 20
IDLE = 15                                 # a file untouched for this long is finished
RETRY_MAX = 300


def clean_conf(d, old=None):
    """validate the settings coming from the browser -> (conf, error)"""
    old = old or {}
    host = str(d.get('host') or '').strip()
    if host and not re.fullmatch(r'[A-Za-z0-9._\-]+|\[[0-9a-fA-F:]+\]', host):
        return None, 'Неверный адрес сервера'
    try:
        port = int(d.get('port') or 21)
    except (TypeError, ValueError):
        return None, 'Неверный порт'
    if not 1 <= port <= 65535:
        return None, 'Неверный порт'
    proto = d.get('proto') if d.get('proto') in ('ftp', 'ftps') else 'ftp'
    folder = '/' + str(d.get('dir') or '/rackrec').strip().strip('/')
    if '..' in folder.split('/') or '\x00' in folder or '\n' in folder:
        return None, 'Неверная папка'
    try:
        keep = float(d.get('keep_local_hours', -1))
    except (TypeError, ValueError):
        return None, 'Неверное число часов'
    keep = -1 if keep < 0 else min(keep, 24 * 365)
    cams = d.get('cams')
    if cams is not None:
        if not isinstance(cams, list) or not all(isinstance(x, str) and re.fullmatch(r'[0-9a-f]{8}', x) for x in cams):
            return None, 'Неверный список камер'
    pw = d.get('password')
    conf = {'enabled': bool(d.get('enabled')), 'proto': proto, 'host': host, 'port': port, 'user': str(d.get('user') or '')[:80],
            'password': old.get('password', '') if pw in (None, '') else str(pw)[:200],
            'dir': folder, 'keep_local_hours': keep, 'cams': cams, 'verify': bool(d.get('verify', False)),
            'since': old.get('since') or time.time()}
    if conf['enabled'] and not old.get('enabled'):
        conf['since'] = time.time()                 # only what is recorded from now on; the old archive is not pushed
    if conf['enabled'] and not host:
        return None, 'Не указан адрес сервера'
    return conf, ''


def public(conf):
    c = dict(conf or {})
    c['hasPassword'] = bool(c.pop('password', ''))
    return c


def connect(conf, timeout=15):
    if conf['proto'] == 'ftps':
        ctx = ssl.create_default_context()
        if not conf.get('verify'):
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        ftp = ftplib.FTP_TLS(context=ctx, timeout=timeout)
    else:
        ftp = ftplib.FTP(timeout=timeout)
    ftp.connect(conf['host'], conf['port'])
    ftp.login(conf.get('user') or 'anonymous', conf.get('password') or '')
    if conf['proto'] == 'ftps':
        ftp.prot_p()
    return ftp


def _mkdirs(ftp, path):
    cur = ''
    for part in [p for p in path.split('/') if p]:
        cur += '/' + part
        try:
            ftp.cwd(cur)
        except ftplib.error_perm:
            ftp.mkd(cur)
            ftp.cwd(cur)
    ftp.cwd('/')


def friendly(e):
    if isinstance(e, ftplib.error_perm):
        t = str(e)
        if t.startswith('530'):
            return 'Сервер не принял логин или пароль'
        if t.startswith('550'):
            return 'Нет прав на папку или она недоступна'
        return 'Сервер отказал: ' + t[:80]
    if isinstance(e, ssl.SSLError):
        return 'Не удалось установить защищённое соединение (FTPS)'
    if isinstance(e, (OSError, EOFError)):
        return 'Сервер не отвечает'
    if isinstance(e, ftplib.Error):
        return 'Ошибка FTP: ' + str(e)[:80]
    return 'Не удалось выгрузить'


def test(conf):
    """connect, make the folder, write and delete a tiny file -> (ok, text)"""
    if not conf.get('host'):
        return False, 'Не указан адрес сервера'
    try:
        ftp = connect(conf)
    except Exception as e:                                           # noqa: BLE001 — every failure becomes a sentence
        return False, friendly(e)
    try:
        _mkdirs(ftp, conf['dir'])
        import io
        name = conf['dir'] + '/.rackrec-test'
        ftp.storbinary('STOR ' + name, io.BytesIO(b'rack rec'))
        ftp.delete(name)
        return True, 'Подключились, папка доступна для записи'
    except Exception as e:                                           # noqa: BLE001
        return False, friendly(e)
    finally:
        try:
            ftp.quit()
        except Exception:                                            # noqa: BLE001
            pass


class Uploader:
    def __init__(self, recorder, data_dir, get_conf, get_cameras, log=print):
        self.rec, self.log, self.get_conf, self.get_cameras = recorder, log, get_conf, get_cameras
        self.file = os.path.join(data_dir, STATE_FILE)
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self._stop = False
        self.done = self._load()                       # rel path -> size uploaded
        self.status = {'state': 'off', 'error': '', 'last_ok': 0, 'pending': 0, 'sent': 0, 'bytes': 0}
        self._fails = 0
        self._thread = None

    def _load(self):
        try:
            d = json.load(open(self.file, encoding='utf-8'))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self):
        tmp = self.file + '.tmp'
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(self.done, f)
            os.replace(tmp, self.file)
        except OSError:
            pass

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop = True
        self.wake.set()

    def poke(self):
        self.wake.set()

    # ----- what is waiting
    def _finished(self, conf):
        """[(rel, abs_path, size, end)] of finished, not yet uploaded segments from `since`"""
        out = []
        now = time.time()
        recording = self.rec.status()
        for cam_id in self._cams(conf):
            days = self.rec.days(cam_id)[-3:]
            newest = None
            segs = []
            for day in days:
                segs += self.rec.segments(cam_id, day)
            if not segs:
                continue
            segs.sort(key=lambda s: s['start'])
            if (recording.get(cam_id) or {}).get('state') == 'recording':
                newest = segs[-1]['file']                # the file ffmpeg is writing right now
            for s in segs:
                if s['file'] == newest or s['end'] > now - IDLE or s['end'] < conf.get('since', 0):
                    continue
                if self.done.get(s['file']) == s['size']:
                    continue
                p = self.rec.path(s['file'])
                if p:
                    out.append((s['file'], str(p), s['size'], s['end']))
        return out

    def _cams(self, conf):
        ids = [c['id'] for c in self.get_cameras()]
        sel = conf.get('cams')
        return [i for i in ids if sel is None or i in sel]

    # ----- the loop
    def _run(self):
        while not self._stop:
            conf = self.get_conf() or {}
            try:
                if conf.get('enabled') and conf.get('host'):
                    self._cycle(conf)
                else:
                    self.status.update(state='off', pending=0, error='')
            except Exception as e:                                   # noqa: BLE001 — the loop must not die
                self.status.update(state='error', error=friendly(e))
                self.log('uploader: ' + friendly(e))
            wait = SCAN_EVERY if self._fails == 0 else min(RETRY_MAX, SCAN_EVERY * 2 ** self._fails)
            self.wake.wait(wait)
            self.wake.clear()

    def _cycle(self, conf):
        todo = self._finished(conf)
        self.status['pending'] = len(todo)
        if todo:
            self.status['state'] = 'uploading'
            try:
                ftp = connect(conf)
            except Exception as e:                                   # noqa: BLE001
                self._fails += 1
                self.status.update(state='error', error=friendly(e))
                return
            try:
                for rel, path, size, end in todo:
                    if self._stop or not (self.get_conf() or {}).get('enabled'):
                        break
                    try:
                        self._send(ftp, conf, rel, path, size)
                    except FileNotFoundError:
                        continue
                    self.done[rel] = size
                    self.status['pending'] = max(0, self.status['pending'] - 1)
                    self.status['sent'] += 1
                    self.status['bytes'] += size
                    self.status['last_ok'] = time.time()
                self._fails = 0
                self.status.update(state='ok', error='')
            except Exception as e:                                   # noqa: BLE001
                self._fails += 1
                self.status.update(state='error', error=friendly(e))
            finally:
                try:
                    ftp.quit()
                except Exception:                                    # noqa: BLE001
                    pass
            self._save()
        else:
            self._fails = 0
            self.status.update(state='ok', error='')
        self._trim(conf)

    def _send(self, ftp, conf, rel, path, size):
        remote = conf['dir'] + '/' + rel
        folder, name = remote.rsplit('/', 1)
        _mkdirs(ftp, folder)
        tmp = folder + '/.' + name + '.part'
        with open(path, 'rb') as f:
            ftp.storbinary('STOR ' + tmp, f, blocksize=262144)
        try:
            ftp.delete(remote)                                       # re-upload of a changed file
        except ftplib.error_perm:
            pass
        ftp.rename(tmp, remote)
        try:
            if ftp.size(remote) not in (None, size):
                raise ftplib.Error('размер на сервере не совпал')
        except ftplib.error_perm:
            pass                                                     # the server does not know SIZE: trust the transfer

    def _trim(self, conf):
        """stream mode: remove local files that are safely on the server and older than keep_local_hours"""
        keep = conf.get('keep_local_hours', -1)
        limit = None if keep is None or keep < 0 else time.time() - keep * 3600
        for rel in list(self.done):
            p = self.rec.path(rel)
            if not p or not os.path.exists(p):
                self.done.pop(rel, None)                              # removed by the retention cleanup or by us
                continue
            if limit is not None:
                try:
                    if os.path.getmtime(p) < limit:
                        os.remove(p)
                except OSError:
                    pass
        self._save()

    def info(self):
        s = dict(self.status)
        return s
