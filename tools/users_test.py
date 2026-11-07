"""Named-user validation, persistence and role/camera authorization."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec.store import Store
from rackrec.users import Users

fails = []


def check(name, ok):
    print(('ok   ' if ok else 'FAIL ') + name)
    if not ok:
        fails.append(name)


def raises(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


def main(root):
    store = Store(root)
    users = Users(store)
    password = uuid.uuid4().hex
    admin = users.add('Admin', password, 'admin')
    viewer = users.add('Наблюдатель', password, cams=['cam1'])
    check('list: без хэшей и пароля', len(users.list()) == 2 and 'auth' not in json.dumps(users.list())
          and password not in json.dumps(users.list()))
    check('check: верный/неверный пароль и имя', users.check('admin', password) == admin
          and users.check('Admin', 'wrong') is None and users.check('missing', password) is None)
    check('add: дубли без учёта регистра', raises(lambda: users.add('ADMIN', password)))
    check('add: неверные имена', all(raises(lambda n=n: users.add(n, password))
          for n in ('a', 'x'*33, 'bad name', '../path', 'x@y')))
    check('add: короткий пароль и роль', raises(lambda: users.add('short', '123'))
          and raises(lambda: users.add('wrong-role', password, 'owner')))
    check('admin: все камеры и управление', all(users.can(admin, action, 'any')
          for action in ('view', 'archive', 'manage')))
    check('viewer: только свои камеры', users.can(viewer, 'view', 'cam1')
          and users.can(viewer, 'archive', 'cam1') and not users.can(viewer, 'view', 'cam2')
          and not users.can(viewer, 'manage', 'cam1') and not users.can(viewer, 'view'))
    check('неизвестное действие и пользователь запрещены', not users.can(admin, 'delete')
          and not users.can(None, 'view') and not users.can({'name': 'missing', 'role': 'admin'}, 'manage'))
    users.set_cams(viewer['name'], None)
    check('cams None: все камеры', users.can(viewer, 'view', 'cam2'))
    users.set_cams(viewer['name'], [])
    check('cams []: ни одной камеры', not users.can(viewer, 'archive', 'cam1'))
    check('cams: неверный тип', raises(lambda: users.set_cams(viewer['name'], 'cam1')))
    users.set_cams(viewer['name'], ['cam1', 'cam1'])
    exposed = users.list()[1]
    exposed['cams'].append('injected')
    check('списки независимы и без дублей', users.list()[1]['cams'] == ['cam1'])
    check('последний admin: удаление и понижение запрещены', raises(lambda: users.remove('Admin'))
          and raises(lambda: users.set_role('Admin', 'viewer')))
    users.set_role('Admin', 'admin')
    new_password = uuid.uuid4().hex
    users.set_password(viewer['name'], new_password)
    check('set_password: новый хэш', users.check(viewer['name'], password) is None
          and users.check(viewer['name'], new_password) is not None)
    users.add('Second', password, 'admin')
    users.set_role('Admin', 'viewer')
    check('смена роли отзывает старые права', not users.can(admin, 'manage'))
    users.remove('Admin')
    check('удаление отзывает доступ', not users.can(admin, 'view', 'cam1'))
    check('изменения сохранены', Users(Store(root)).list() == users.list())
    check('несуществующий пользователь: ошибка', raises(lambda: users.remove('missing'))
          and raises(lambda: users.set_password('missing', password)))
    before = users.list()
    with patch.object(store, 'save', side_effect=OSError('test')):
        try:
            users.set_cams('Second', [])
        except OSError:
            pass
    check('сбой save: память восстановлена', before == users.list())
    users.add('Third', password, 'admin')

    def lower(name):
        try:
            users.set_role(name, 'viewer')
            return True
        except ValueError:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lower, ('Second', 'Third')))
    check('гонка понижения: один admin остаётся', sum(results) == 1
          and sum(u['role'] == 'admin' for u in users.list()) == 1)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='users-test-') as root:
        main(root)
    print('\nВСЁ OK' if not fails else '\nПРОВАЛЕНО: ' + '; '.join(fails))
    sys.exit(bool(fails))
