"""FTP upload of finished segments (rackrec/uploader.py) against a fake FTP server in memory.    python tools/upload_test.py"""
import ftplib, os, sys, tempfile, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rackrec import uploader  # noqa: E402

fails = []


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f'  [{extra}]' if extra and not ok else ''))
    if not ok:
        fails.append(name)


# --- settings validation
c, e = uploader.clean_conf({'enabled': True, 'host': 'nas.local', 'port': 21, 'user': 'u', 'password': 'pw', 'dir': 'a/b'})
check('valid settings', c and not e and c['dir'] == '/a/b' and c['keep_local_hours'] == -1, (c, e))
check('bad host', uploader.clean_conf({'host': 'a b;rm'})[1] != '')
check('bad port', uploader.clean_conf({'host': 'x', 'port': 99999})[1] != '')
check('.. in folder', uploader.clean_conf({'host': 'x', 'dir': '/a/../b'})[1] != '')
check('enabled without host', uploader.clean_conf({'enabled': True})[1] != '')
c2, _ = uploader.clean_conf({'host': 'nas.local', 'password': ''}, c)
check('empty password keeps the saved one', c2['password'] == 'pw')
check('public() hides the password', 'password' not in uploader.public(c) and uploader.public(c)['hasPassword'] is True)
check('bad camera list', uploader.clean_conf({'host': 'x', 'cams': ['../x']})[1] != '')


# --- a fake FTP server and a fake recorder
class FakeFTP:
    store, dirs, fail_login, fail_store = {}, {'/'}, False, False

    def connect(self, h, p): pass
    def login(self, u, p):
        if FakeFTP.fail_login:
            raise ftplib.error_perm('530 Login incorrect')
    def prot_p(self): pass
    def cwd(self, d):
        if d not in FakeFTP.dirs:
            raise ftplib.error_perm('550 no such dir')
    def mkd(self, d): FakeFTP.dirs.add(d)
    def storbinary(self, cmd, f, blocksize=0):
        if FakeFTP.fail_store:
            raise OSError('connection lost')
        FakeFTP.store[cmd[5:]] = f.read()
    def delete(self, n):
        if n not in FakeFTP.store:
            raise ftplib.error_perm('550 nope')
        del FakeFTP.store[n]
    def rename(self, a, b): FakeFTP.store[b] = FakeFTP.store.pop(a)
    def size(self, n): return len(FakeFTP.store[n])
    def quit(self): pass


uploader.connect = lambda conf, timeout=15: FakeFTP()
tmp = tempfile.mkdtemp()
now = time.time()


class Rec:
    def __init__(self): self.state = 'recording'
    def status(self): return {'aaaaaaaa': {'state': self.state}}
    def days(self, cam): return ['2026-11-09']
    def path(self, rel):
        p = os.path.join(tmp, rel)
        return p if os.path.abspath(p).startswith(tmp) else None
    def segments(self, cam, day):
        out = []
        for n in sorted(os.listdir(os.path.join(tmp, cam, day))) if os.path.isdir(os.path.join(tmp, cam, day)) else []:
            p = os.path.join(tmp, cam, day, n)
            out.append({'start': os.path.getmtime(p) - 300, 'end': os.path.getmtime(p), 'file': f'{cam}/{day}/{n}', 'size': os.path.getsize(p)})
        return out


def mk(name, age, data=b'x' * 2048):
    d = os.path.join(tmp, 'aaaaaaaa', '2026-11-09')
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, name)
    open(p, 'wb').write(data)
    os.utime(p, (now - age, now - age))
    return p


rec = Rec()
conf = {'enabled': True, 'proto': 'ftp', 'host': 'h', 'port': 21, 'user': 'u', 'password': 'pw', 'dir': '/rackrec', 'keep_local_hours': -1, 'cams': None, 'since': now - 7200}
up = uploader.Uploader(rec, tmp, lambda: conf, lambda: [{'id': 'aaaaaaaa'}, {'id': 'bbbbbbbb'}])
old_file = mk('10-00-00.mp4', 5000)
mk('10-05-00.mp4', 4000)
too_old = mk('08-00-00.mp4', 9000)                  # before «since»: the old archive is not pushed
cur = mk('10-10-00.mp4', 3)                         # still being written
up._cycle(conf)
keys = sorted(FakeFTP.store)
check('two finished files uploaded to cam/day paths', keys == ['/rackrec/aaaaaaaa/2026-11-09/10-00-00.mp4', '/rackrec/aaaaaaaa/2026-11-09/10-05-00.mp4'], keys)
check('the file being written is not touched', all('10-10-00' not in k for k in keys))
check('the pre-enable archive is not pushed', all('08-00-00' not in k for k in keys))
check('no .part left', not any('.part' in k for k in FakeFTP.store))
check('status ok', up.status['state'] == 'ok' and up.status['sent'] == 2, up.status)
check('data survived intact', FakeFTP.store[keys[0]] == b'x' * 2048)
up._cycle(conf)
check('nothing is sent twice', up.status['sent'] == 2)

# the recorder stopped: the newest file is finished too
rec.state = 'off'
os.utime(cur, (now - 60, now - 60))
up._cycle(conf)
check('after the recording stops the last file goes too', any('10-10-00' in k for k in FakeFTP.store), sorted(FakeFTP.store))

# server down: files wait, then catch up
mk('10-15-00.mp4', 100)
FakeFTP.fail_store = True
up._cycle(conf)
check('failed upload is reported, file is waiting', up.status['state'] == 'error' and up.status['pending'] >= 1, up.status)
check('error text is a sentence without the password', 'pw' not in up.status['error'] and up.status['error'] != '', up.status['error'])
FakeFTP.fail_store = False
up._fails = 0
up._cycle(conf)
check('catches up when the server is back', any('10-15-00' in k for k in FakeFTP.store) and up.status['state'] == 'ok')

# wrong login
FakeFTP.fail_login = True
uploader.connect = lambda conf, timeout=15: (_ for _ in ()).throw(ftplib.error_perm('530 Login incorrect'))
mk('10-20-00.mp4', 100)
up._cycle(conf)
check('wrong password -> clear text', 'логин' in up.status['error'], up.status['error'])
uploader.connect = lambda conf, timeout=15: FakeFTP()
FakeFTP.fail_login = False

# buffer mode: uploaded files are removed locally after the hours
conf2 = dict(conf, keep_local_hours=0)
up._cycle(conf2)
check('buffer mode removes uploaded files from the local disk', not os.path.exists(old_file) and os.path.exists(too_old), os.listdir(os.path.dirname(old_file)))
check('a file that was never uploaded is never removed', os.path.exists(too_old))
check('state is saved', os.path.exists(os.path.join(tmp, uploader.STATE_FILE)))

# test(): the connection check
ok, text = uploader.test(dict(conf, dir='/t'))
check('connection test passes and cleans up', ok and '/t/.rackrec-test' not in FakeFTP.store, text)

print('\nВСЁ OK' if not fails else '\nЕСТЬ ОШИБКИ: ' + ', '.join(fails))
sys.exit(1 if fails else 0)
