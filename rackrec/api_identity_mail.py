"""Verify a mailbox before enabling it as a username or sending password resets."""
import secrets

from . import users
from . import identity as ident
from . import identity_mail as mail
from .identity import require, ok, private_route

INVALID = 'Код неверный или устарел. Запроси новое письмо, если код не подходит.'
TTL = 600


def _mailbox(h, app, body):
    require(mail.enabled(app.cfg, h), 'Восстановление по почте на этом сервере недоступно.', 403)
    address = mail.address(body.get('email'))
    require(address, 'Укажи адрес электронной почты.')
    return address


def _issue(h, app, key, rec, addr, *, reset):
    code = f'{secrets.randbelow(100_000_000):08d}'
    purpose = 'Восстановление доступа' if reset else 'Подтверждение почты'
    service = app.cfg.data['identity']
    msg = (f"{purpose}\nСервер: {service['origin']}\n" +
           (f"Логин Viora: {rec['name']}\n" if reset else '') +
           f"Код: {code}\n\nКод действует 10 минут. Никому его не сообщайте. "
           "Если вы не запрашивали это письмо, проигнорируйте его.")
    item = dict(digest=ident.fingerprint(app.cfg, key, code), email=addr,
                user=rec['name'], epoch=rec.get('epoch', 1), tries=5, revision=service['revision'])
    app.identity.codes.put(key, item, TTL)
    if not mail.queue(app, addr, purpose, msg):
        app.identity.codes.discard(key)
        return False
    return True


def _consume(app, key, rec, code):
    item = app.identity.codes.get(key)
    require(item and rec and rec.get('auth') and rec['name'] == item['user']
            and item['epoch'] == rec.get('epoch', 1)
            and item['revision'] == app.cfg.data['identity']['revision'], INVALID)
    item['tries'] -= 1
    digest = ident.fingerprint(app.cfg, key, str(code or '').strip())
    correct = secrets.compare_digest(item['digest'], digest)
    if correct or not item['tries']:
        app.identity.codes.discard(key)
    require(correct, INVALID)
    return item['email']


@private_route('POST', 'email/start', role='viewer')
def start(h, app, m):
    data = h.body()
    with app.auth_lock, app.cfg.lock:
        addr = _mailbox(h, app, data)
        rec = ident.confirm(h, app, data)
        if not rec:
            return ok(h, ident.FACTOR)
        require(not app.user_rec(addr) and not ident.verified_user(app, addr), 'Эта почта уже привязана. Выбери другой адрес.', 409)
        key = ident.fingerprint(app.cfg, 'verify', h.cookie())
        require(app.identity.allow(('verify', rec['name']), 4, TTL)
                and app.identity.allow(('verify-addr', addr), 4, TTL), ident.RETRY, 429)
        require(_issue(h, app, key, rec, addr, reset=False), 'Почта временно недоступна.', 503)
    return ok(h)


@private_route('POST', 'email/confirm', role='viewer')
def confirm(h, app, m):
    with app.auth_lock, app.cfg.lock:
        require(mail.enabled(app.cfg, h), ident.STALE)
        rec = ident.current(h, app)
        key = ident.fingerprint(app.cfg, 'verify', h.cookie())
        addr = _consume(app, key, rec, h.body().get('code'))
        require(not app.user_rec(addr) and not ident.verified_user(app, addr), 'Адрес уже привязан к аккаунту.', 409)
        old = rec.get('verifiedEmail')
        with ident.change(app.cfg, rec):
            rec['verifiedEmail'] = addr
            ident.bump(rec)
        ident.log(app, 'Подтверждена почта для входа', rec)
        mail.notify(app, h, rec, 'Изменена почта для входа в Viora.', old)
        headers = h.session_headers(rec)
    return ok(h, headers=headers)


@private_route('POST', 'email/remove', role='viewer')
def remove(h, app, m):
    with app.auth_lock, app.cfg.lock:
        rec = ident.confirm(h, app, h.body())
        if not rec:
            return ok(h, ident.FACTOR)
        require(rec.get('verifiedEmail'), 'У аккаунта нет привязанной почты.')
        with ident.change(app.cfg, rec):
            old = rec.pop('verifiedEmail')
            ident.bump(rec)
        ident.log(app, 'Почта для входа отвязана', rec)
        mail.notify(app, h, rec, 'Почта для входа в Viora отвязана.', old)
        headers = h.session_headers(rec)
    return ok(h, headers=headers)


@private_route('POST', 'recover', public=True)
def recover(h, app, m):
    # Same response and independent rate limits even for unknown addresses. SMTP runs off-request.
    with app.auth_lock, app.cfg.lock:
        addr = _mailbox(h, app, h.body())
        permitted = (app.identity.allow(('mail-ip', h.ip()), 30, TTL)
                     and app.identity.allow(('mail-address', addr), 3, TTL)
                     and app.identity.allow(('mail-cooldown', addr), 1, 45))
        rec = ident.verified_user(app, addr)
        if permitted and rec:
            _issue(h, app, ident.fingerprint(app.cfg, 'reset', addr), rec, addr, reset=True)
    return ok(h)


@private_route('POST', 'reset', public=True)
def reset(h, app, m):
    data = h.body()
    pw = data.get('password')
    require(isinstance(pw, str) and 8 <= len(pw) <= 256, 'Пароль должен содержать от 8 до 256 символов.')
    with app.auth_lock, app.cfg.lock:
        addr = _mailbox(h, app, data)
        require(app.identity.allow(('reset-ip', h.ip()), 50), ident.RETRY, 429)
        rec = ident.verified_user(app, addr)
        _consume(app, ident.fingerprint(app.cfg, 'reset', addr), rec, data.get('code'))
        with ident.change(app.cfg, rec):
            rec['auth'] = users.Users._password(pw)
            ident.bump(rec)  # invalidate sessions, without changing TOTP or provider links
        ident.log(app, 'Восстановлен пароль Viora', rec)
        mail.notify(app, h, rec, 'Пароль Viora восстановлен. Все прежние сеансы этого аккаунта завершены.')
    return ok(h)
