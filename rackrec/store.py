"""Config storage: one JSON file in /data (auth, cameras, settings). Atomic writes, mode 600 (it holds camera passwords)."""
import json, os, secrets, threading


class Store:
    def __init__(self, folder):
        self.folder = folder
        os.makedirs(folder, exist_ok=True)
        self.path = os.path.join(folder, 'config.json')
        self.lock = threading.RLock()
        self.data = {'auth': None, 'secret': secrets.token_hex(32), 'epoch': 1, 'cameras': [], 'settings': {}}
        try:
            with open(self.path, encoding='utf-8') as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                self.data.update(loaded)
        except FileNotFoundError:
            self.save()
        except (ValueError, OSError):
            # a damaged file must not silently turn into an empty setup screen: keep it aside
            try:
                os.replace(self.path, self.path + '.broken')
            except OSError:
                pass
            self.save()

    def save(self):
        with self.lock:
            tmp = self.path + '.tmp'
            with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
                json.dump(self.data, f, ensure_ascii=False, indent=1)
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, self.path)

    @property
    def cameras(self):
        return self.data['cameras']

    def camera(self, cid):
        for c in self.data['cameras']:
            if c['id'] == cid:
                return c
        return None
