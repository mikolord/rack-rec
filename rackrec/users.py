"""Named users and camera-scoped rights stored in the shared config.

A user has a role (admin | viewer) and rights per camera:
    view    — live picture and events
    archive — the recordings of that camera
    manage  — turn, light, snapshot, bookmarks

Rights are nested: «управлять» includes «архив», «архив» includes «смотреть».
They are stored per camera: {camera id: ['view', 'archive', 'manage']}; the key '*'
means the default for every camera (including the ones connected later).
Older accounts (a list of camera ids without rights) keep the old behaviour:
they see the cameras given to them and their archive, but never manage them.
"""
import copy
import secrets

from . import auth

RIGHTS = ('view', 'archive', 'manage')
RIGHT_TEXT = {'view': 'Смотреть', 'archive': 'Архив', 'manage': 'Управлять'}
ALL_CAMS = '*'
# what each right includes
IMPLIES = {'view': (), 'archive': ('view',), 'manage': ('view', 'archive')}


def new_epoch():
    # A new account can reuse a deleted name, but never its outstanding login cookies.
    return secrets.randbits(96) + 1


class Users:
    def __init__(self, store):
        self.store = store
        # Share Store's lock with other configuration writers.
        self.lock = store.lock
        with self.lock:
            if 'users' not in store.data:
                store.data['users'] = []
                store.save()

    @staticmethod
    def _name(name):
        if (not isinstance(name, str) or not 2 <= len(name) <= 32
                or not all(c.isalnum() or c in '._-' for c in name)):
            raise ValueError('Имя: от 2 до 32 букв, цифр или символов ._-')
        return name

    @staticmethod
    def _password(password):
        if not isinstance(password, str) or len(password) < 8:
            raise ValueError('Пароль должен содержать хотя бы 8 символов')
        return auth.hash_password(password)

    @staticmethod
    def _role(role):
        if role not in ('admin', 'viewer'):
            raise ValueError('Неизвестная роль пользователя')
        return role

    @staticmethod
    def _cams(cams):
        if cams is None:
            return None
        if not isinstance(cams, list) or any(not isinstance(c, str) or not c for c in cams):
            raise ValueError('Камеры нужно передать списком их номеров')
        return list(dict.fromkeys(cams))

    @staticmethod
    def _perms(perms):
        """{camera id (or '*'): ['view', 'archive', 'manage']}"""
        if perms is None:
            return None
        if not isinstance(perms, dict) or len(perms) > 200:
            raise ValueError('Права по камерам — список')
        out = {}
        for cid, rights in perms.items():
            cid = str(cid)[:64]
            if not isinstance(rights, (list, tuple)):
                raise ValueError('Права по камерам — списком')
            picked = [str(r) for r in rights if str(r) in RIGHTS]
            # An empty list explicitly overrides a grant inherited from '*'.
            out[cid] = list(dict.fromkeys(picked))
        return out

    @staticmethod
    def _public(user):
        out = {key: copy.deepcopy(user.get(key)) for key in ('name', 'role', 'cams')}
        out['perms'] = copy.deepcopy(user.get('perms')) if isinstance(user.get('perms'), dict) else None
        return out

    @staticmethod
    def _expand(rights):
        """«управлять» brings «архив» and «смотреть» with it"""
        out = set()
        for r in rights or ():
            r = str(r)
            if r in IMPLIES:
                out.add(r)
                out.update(IMPLIES[r])
        return out

    def rights_of(self, user, cam_id=None):
        """-> set of rights this user has for the camera.
        The rights of the camera itself win over the default for all cameras ('*')."""
        if not isinstance(user, dict):
            return set()
        with self.lock:
            current = self._find(user.get('name'))
            if current is None:
                return set()
            if current['role'] == 'admin':
                return set(RIGHTS)
            if current['role'] != 'viewer':
                return set()
            perms = current.get('perms')
            if isinstance(perms, dict):
                if cam_id is not None and cam_id in perms:
                    return self._expand(perms[cam_id])
                if cam_id is None:
                    out = set()
                    for rights in perms.values():
                        out |= self._expand(rights)
                    return out
                return self._expand(perms.get(ALL_CAMS) or [])
            # an old account: a list of camera ids without rights — it sees them and their archive
            cams = current.get('cams')
            if cams is None:
                return {'view', 'archive'}
            return {'view', 'archive'} if cam_id in cams else set()

    def cameras_of(self, user):
        """-> the camera ids this user may see at all (None = all cameras)"""
        if not isinstance(user, dict):
            return []
        with self.lock:
            current = self._find(user.get('name'))
            if current is None:
                return []
            if current['role'] == 'admin':
                return None                      # all cameras
            perms = current.get('perms')
            if isinstance(perms, dict):
                star = self._expand(perms.get(ALL_CAMS) or [])
                if star & {'view', 'archive'}:
                    if all(self._expand(rights) for rights in perms.values()):
                        return None
                    return [c['id'] for c in self.store.data.get('cameras', [])
                            if 'view' in self._expand(perms.get(c['id'], star))]
                out = set()
                for cid, rights in perms.items():
                    if cid != ALL_CAMS and self._expand(rights) & {'view', 'archive'}:
                        out.add(cid)
                return sorted(out)
            cams = current.get('cams')
            return None if cams is None else list(cams)

    def _find(self, name):
        if not isinstance(name, str):
            return None
        return next((u for u in self.store.data['users'] if u['name'].casefold() == name.casefold()), None)

    def _required(self, name):
        user = self._find(name)
        if user is None:
            raise ValueError('Пользователь не найден')
        return user

    def _protect(self, user):
        if user['role'] == 'admin' and sum(u['role'] == 'admin' for u in self.store.data['users']) <= 1:
            raise ValueError('Нельзя удалить или понизить последнего администратора')

    def _change(self, update):
        with self.lock:
            before = copy.deepcopy(self.store.data['users'])
            try:
                result = update()
                self.store.save()
                return result
            except Exception:
                self.store.data['users'] = before
                raise

    def list(self):
        with self.lock:
            return [self._public(u) for u in self.store.data['users']]

    def add(self, name, password, role='viewer', cams=None, perms=None):
        name, record, role, cams = self._name(name), self._password(password), self._role(role), self._cams(cams)
        perms = self._perms(perms)

        def update():
            if self._find(name):
                raise ValueError('Такое имя уже есть')
            user = dict(name=name, auth=record, role=role, cams=cams, epoch=new_epoch())
            if perms is not None:
                user['perms'] = perms
            self.store.data['users'].append(user)
            return self._public(user)
        return self._change(update)

    def set_password(self, name, password):
        record = self._password(password)
        return self._change(lambda: self._required(name).__setitem__('auth', record))

    def set_role(self, name, role):
        role = self._role(role)

        def update():
            user = self._required(name)
            if role != 'admin':
                self._protect(user)
            user['role'] = role
        return self._change(update)

    def set_cams(self, name, cams):
        cams = self._cams(cams)
        return self._change(lambda: self._required(name).__setitem__('cams', cams))

    def set_perms(self, name, perms):
        return self.edit(name, {'perms': perms})

    def edit(self, name, changes):
        """Apply one form submission atomically, including session invalidation."""
        record = self._password(changes['password']) if changes.get('password') else None

        def update():
            user = self._required(name)
            if 'role' in changes:
                role = self._role(changes['role'])
                if role != 'admin':
                    self._protect(user)
                user['role'] = role
            if 'perms' in changes:
                user['perms'] = self._perms(changes['perms']) or {}
                user.pop('cams', None)
            elif 'cams' in changes:
                user['cams'] = self._cams(changes['cams'])
                user.pop('perms', None)
            if record:
                user['auth'] = record
                user['epoch'] = int(user.get('epoch', 1)) + 1
        return self._change(update)

    def remove(self, name):
        def update():
            user = self._required(name)
            self._protect(user)
            self.store.data['users'].remove(user)
        return self._change(update)

    def check(self, name, password):
        if not isinstance(password, str):
            return None
        with self.lock:
            user = self._find(name)
            if user and auth.check_password(password, user.get('auth')):
                return self._public(user)
        return None

    def can(self, user, action, cam_id=None):
        """may this user do `action` with the camera? admin: everything; viewer: by the rights"""
        if action not in RIGHTS or not isinstance(user, dict):
            return False
        return action in self.rights_of(user, cam_id)
