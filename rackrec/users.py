"""Named users and camera-scoped roles stored in the shared config."""
import copy

from . import auth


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
    def _public(user):
        return {key: copy.deepcopy(user.get(key)) for key in ('name', 'role', 'cams')}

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

    def add(self, name, password, role='viewer', cams=None):
        name, record, role, cams = self._name(name), self._password(password), self._role(role), self._cams(cams)

        def update():
            if self._find(name):
                raise ValueError('Такое имя уже есть')
            user = dict(name=name, auth=record, role=role, cams=cams)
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
        if action not in ('view', 'archive', 'manage') or not isinstance(user, dict):
            return False
        with self.lock:
            # Resolve current permissions; a stale login record cannot retain admin rights.
            current = self._find(user.get('name'))
            if current is None:
                return False
            if current['role'] == 'admin':
                return True
            if current['role'] != 'viewer' or action == 'manage':
                return False
            cams = current.get('cams')
            return cams is None or (cam_id is not None and cam_id in cams)
