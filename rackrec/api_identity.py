"""Login options and per-server provider credentials. Never include these in camera settings."""
import re
import secrets
import shutil

from . import identity as ident
from . import identity_mail as mail
from .identity import PROVIDERS, configured, enabled, ok, private_route, require


def redirect_uri(origin, provider):
    return origin + '/api/identity/callback/' + provider if origin else ''


def _summary(h, cfg):
    saved = cfg.data.get('identity', {})
    origin = saved.get('origin', '')
    items = []
    for provider in PROVIDERS:
        entry = saved.get('providers', {}).get(provider, {})
        items.append(dict(id=provider, enabled=bool(entry.get('enabled')), clientId=entry.get('clientId', ''),
                          hasSecret=bool(entry.get('secret')), callback=redirect_uri(origin, provider)))
    return dict(origin=origin, fixed=bool(ident.pinned_origin()), providers=items, mail=bool(saved.get('mail')),
                smtpReady=bool(mail.transport(cfg)), mailActive=mail.enabled(cfg, h),
                secure=bool(ident.request_origin(h)), currentOrigin=configured(cfg, h),
                openssl=bool(shutil.which('openssl')), revision=saved.get('revision', ''))


@private_route('GET', 'config')
def config(h, app, m):
    with app.cfg.lock:
        result = _summary(h, app.cfg)
    return ok(h, result)


def _provider_config(data, previous, origin):
    require(isinstance(data, list) and len(data) == len(PROVIDERS), 'Проверь список способов входа.')
    result = {}
    for item in data:
        require(isinstance(item, dict), 'Неверные параметры входа.')
        provider = item.get('id')
        require(provider in PROVIDERS and provider not in result, 'Неизвестный или повторный способ входа.')
        existing = previous.get(provider, {})
        client_id = item.get('clientId', '')
        secret = item.get('clientSecret', '')
        active = item.get('enabled')
        require(isinstance(client_id, str) and isinstance(secret, str) and isinstance(active, bool),
                'Проверь параметры входа.')
        client_id, secret = client_id.strip(), secret.strip()
        require(not client_id or re.fullmatch(r'[A-Za-z0-9._-]{1,256}', client_id),
                'Проверь идентификатор приложения.')
        if provider == 'telegram' and client_id:
            require(client_id.isdigit(), 'Введи числовой Client ID из Telegram Login.')
        require(not secret or re.fullmatch(r'[!-~]{1,1024}', secret), 'Проверь секрет приложения.')
        if not secret and client_id == existing.get('clientId'):
            secret = existing.get('secret', '')
        if not client_id:
            require(not secret, 'Для секрета нужен идентификатор приложения.')
        if active:
            require(origin and client_id and secret, 'Для входа нужны HTTPS-адрес, Client ID и Client Secret.')
            require(provider == 'yandex' or shutil.which('openssl'),
                    'Для Google и Telegram обнови Docker-образ Viora с OpenSSL.')
        result[provider] = dict(clientId=client_id, secret=secret, enabled=active)
    return result


@private_route('POST', 'config')
def configure(h, app, m):
    body = h.body()
    with app.auth_lock, app.cfg.lock:
        cfg = app.cfg
        saved = cfg.data.get('identity', {})
        require(body.get('revision', '') == saved.get('revision', ''),
                'Настройки изменились. Открой раздел заново.', 409)
        origin = ident.origin_of(body.get('origin', ''))
        fixed = ident.pinned_origin()
        require(not fixed or origin == fixed, 'Адрес задаётся в настройках запуска сервера.', 409)
        hub = cfg.data.get('hub') or {}
        require(not (hub.get('enabled') or hub.get('sites')) or origin == saved.get('origin'),
                'Сначала отключи объекты и Hub перед сменой адреса.', 409)
        items = _provider_config(body.get('providers'), saved.get('providers', {}), origin)
        use_mail = body.get('mail', False)
        require(isinstance(use_mail, bool), 'Проверь настройку восстановления.')
        require(not use_mail or (origin and mail.transport(cfg)),
                'Для восстановления задай HTTPS-адрес и настрой почту с TLS и адресом отправителя.')
        actor = ident.confirm(h, app, body)
        if not actor:
            return ok(h, ident.FACTOR)
        require(actor['role'] == 'admin', 'Доступно только администратору.', 403)
        update = dict(providers=items, origin=origin, mail=use_mail,
                      mailKey=mail.mail_key(cfg) if use_mail else '', revision=secrets.token_hex(12))
        prior = cfg.data.get('identity')
        cfg.data['identity'] = update
        try:
            cfg.save()
        except Exception:
            if prior is None:
                cfg.data.pop('identity', None)
            else:
                cfg.data['identity'] = prior
            raise
        # A redirect in progress may refer to a removed client, origin or mail transport.
        app.identity.flows = ident.ShortLived()
        app.identity.codes = ident.ShortLived()
        ident.log(app, 'Изменены способы входа на сервер', actor)
        result = _summary(h, cfg)
    return ok(h, result)


@private_route('GET', 'options', public=True)
def options(h, app, m):
    with app.cfg.lock:
        cfg = app.cfg
        providers = [p for p in PROVIDERS if enabled(cfg, h, p)] if cfg.data['users'] else []
        delivery = mail.enabled(cfg, h)
        server = cfg.data.get('identity', {}).get('origin', '') if configured(cfg, h) else ''
        email_login = delivery or any(u.get('verifiedEmail') for u in cfg.data['users'])
    return ok(h, dict(providers=providers, mail=delivery, emailLogin=email_login, server=server))


@private_route('GET', 'me', role='viewer')
def account(h, app, m):
    with app.cfg.lock:
        rec = ident.current(h, app)
        items = []
        for provider in PROVIDERS:
            linked = rec.get('identities', {}).get(provider)
            app_id = app.cfg.data.get('identity', {}).get('providers', {}).get(provider, {}).get('clientId')
            items.append(dict(id=provider, enabled=enabled(app.cfg, h, provider), linked=bool(linked),
                              label=linked.get('label', '') if linked else '',
                              changed=bool(linked and linked.get('clientId') != app_id)))
        result = dict(providers=items, email=rec.get('verifiedEmail', ''), mail=mail.enabled(app.cfg, h),
                      secure=bool(ident.request_origin(h)))
    return ok(h, result)


@private_route('POST', 'unlink', role='viewer')
def unlink(h, app, m):
    with app.auth_lock, app.cfg.lock:
        body = h.body()
        rec = ident.confirm(h, app, body)
        if not rec:
            return ok(h, ident.FACTOR)
        provider = body.get('provider')
        require(provider in PROVIDERS and provider in rec.get('identities', {}), 'Этот способ не привязан.')
        with ident.change(app.cfg, rec):
            rec['identities'].pop(provider)
            ident.bump(rec)
        ident.log(app, 'Отключён вход через ' + provider, rec)
        mail.notify(app, h, rec, 'Отключён вход через ' + provider + '. Прежние сеансы завершены.')
        headers = h.session_headers(rec)
    return ok(h, headers=headers)


@private_route('POST', 'end-sessions', role='viewer')
def end_sessions(h, app, m):
    with app.auth_lock, app.cfg.lock:
        rec = ident.confirm(h, app, h.body())
        if not rec:
            return ok(h, ident.FACTOR)
        with ident.change(app.cfg, rec):
            ident.bump(rec)
        ident.log(app, 'Завершены сеансы на других устройствах', rec)
        mail.notify(app, h, rec, 'Завершены сеансы на других устройствах.')
        headers = ident.clear_flow(h, app, h.session_headers(rec))
    return ok(h, headers=headers)
