"""Saved camera logins: typed once, offered for every next camera. Kept in config.json (mode 600) next to the cameras;
the browser only ever sees the id, the login name and a label — never the password."""
import secrets, time

MAX = 20


class Creds:
    def __init__(self, store):
        self.store = store
        store.data.setdefault('creds', [])

    @property
    def items(self):
        return self.store.data['creds']

    def public(self):
        return [{'id': c['id'], 'user': c['user'], 'label': c.get('label', ''), 'used': c.get('used', 0)} for c in self.ordered()]

    def ordered(self):
        """most used first: the password that fits most cameras is tried first"""
        return sorted(self.items, key=lambda c: (-c.get('used', 0), -c.get('t', 0)))

    def get(self, cid):
        return next((c for c in self.items if c['id'] == cid), None)

    def find(self, user, password):
        return next((c for c in self.items if c['user'] == user and c['password'] == password), None)

    def add(self, user, password, label=''):
        user, password, label = str(user or '').strip()[:80], str(password or '')[:120], str(label or '').strip()[:40]
        if not user:
            raise ValueError('Укажи логин')
        with self.store.lock:
            c = self.find(user, password)
            if c:
                if label:
                    c['label'] = label
            else:
                if len(self.items) >= MAX:
                    raise ValueError(f'Сохранено уже {MAX} паролей: удали ненужные в настройках')
                c = {'id': secrets.token_hex(4), 'user': user, 'password': password, 'label': label, 'used': 0, 't': int(time.time())}
                self.items.append(c)
            self.store.save()
        return c

    def used(self, cid):
        with self.store.lock:
            c = self.get(cid)
            if c:
                c['used'] = c.get('used', 0) + 1
                c['t'] = int(time.time())
                self.store.save()

    def remove(self, cid):
        with self.store.lock:
            self.store.data['creds'] = [c for c in self.items if c['id'] != cid]
            self.store.save()
