"""One-time, browser-bound sign-in, explicit linking and administrator-approved invitations."""
import hashlib
import re
import secrets
import urllib.parse

from . import api_invites, sso_providers as providers
from . import identity as ident
from . import identity_mail as mail
from .api_identity import redirect_uri
from .identity import PROVIDERS, STALE, enabled, ok, private_route, require


def _ticket(app, data):
    token = secrets.token_urlsafe(32)
    app.identity.flows.put(token, data, ident.FLOW_TTL)
    return ident.flow_cookie(token)


def _record(record, provider):
    return record.get('identities', {}).get(provider, {})


def _owner(records, provider, key):
    return next((r for r in records if _record(r, provider).get('key') == key), None)


def _binding(app, provider, client_id, identity):
    # A provider's stable, client-specific subject is authoritative. Labels are display only.
    label = ''.join(c for c in identity['label'] if c.isprintable())[:80].strip()
    return dict(clientId=client_id, key=ident.fingerprint(app.cfg, provider, client_id, identity['sub']),
                label=label)


def _active(h, app, flow):
    return (flow and enabled(app.cfg, h, flow['provider'])
            and flow['revision'] == app.cfg.data['identity']['revision'])


def _redirect(h, status, *, cookie=None, session=None):
    headers = dict(ident.NO_STORE, Location='/#identity=' + status)
    if cookie or session:
        headers['Set-Cookie'] = [cookie or ident.flow_cookie()]
        if session:
            headers['Set-Cookie'].append(session['Set-Cookie'])
    return h.send(303, b'', headers=headers)


def _finish(h, rec, app, provider):
    ident.log(app, 'Вход через ' + provider, rec)
    return h.session_headers(rec)


@private_route('POST', 'start', public=True)
def start(h, app, m):
    data = h.body()
    provider, intent = data.get('provider'), data.get('intent')
    require(provider in PROVIDERS and intent in ('login', 'link', 'invite'), 'Выбери способ входа.')
    with app.auth_lock, app.cfg.lock:
        cfg = app.cfg
        require(cfg.data['users'] and enabled(cfg, h, provider), 'Этот способ входа сейчас недоступен.', 403)
        require(app.identity.allow(('sso', h.ip()), 60), ident.RETRY, 429)
        service = cfg.data['identity']
        client = service['providers'][provider]
        flow = dict(stage='callback', provider=provider, intent=intent, revision=service['revision'],
                    state=secrets.token_urlsafe(32), verifier=secrets.token_urlsafe(48),
                    nonce=secrets.token_urlsafe(32))
        if intent == 'link':
            rec = ident.confirm(h, app, data)
            if not rec:
                return ok(h, ident.FACTOR)
            require(not _record(rec, provider), 'Сначала отключи прежнюю привязку.', 409)
            flow.update(user=rec['name'], session=ident.fingerprint(cfg, h.cookie()))
        else:
            require(not h.authed(), 'Сначала выйди из текущего аккаунта Viora.', 409)
            if intent == 'invite':
                token = data.get('invite')
                require(isinstance(token, str) and re.fullmatch(r'[A-Za-z0-9_-]{32,80}', token),
                        'Приглашение недействительно.')
                digest = hashlib.sha256(token.encode()).hexdigest()
                require(api_invites.find_link(app, digest), 'Приглашение использовано или истекло.')
                flow['invite'] = digest
        url = providers.authorization_url(provider, client['clientId'], redirect_uri(service['origin'], provider),
                                          flow['state'], flow['verifier'], flow['nonce'], identify=intent != 'login')
        app.identity.flows.discard(ident.flow_token(h))
        cookie = _ticket(app, flow)
    return ok(h, {'url': url}, {'Set-Cookie': cookie})


@private_route('GET', r'callback/(google|yandex|telegram)', public=True)
def callback(h, app, m):
    if h.command != 'GET':
        return h.err(405, 'Нужен запрос GET.')
    provider = m.group(1)
    token = ident.flow_token(h)
    try:
        args = urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query,
                                     keep_blank_values=True, max_num_fields=24)
    except ValueError:
        return _redirect(h, 'failed')
    with app.auth_lock, app.cfg.lock:
        flow = app.identity.flows.get(token)
        if (not _active(h, app, flow) or flow['stage'] != 'callback' or flow['provider'] != provider
                or len(args.get('state', [])) != 1
                or not secrets.compare_digest(args['state'][0].encode(), flow['state'].encode())):
            return _redirect(h, 'expired')
        flow['stage'] = 'exchange'  # keep it revocable during the network call
        if 'error' in args:
            app.identity.flows.discard(token)
            return _redirect(h, 'cancelled' if args['error'] == ['access_denied'] else 'failed', cookie=ident.flow_cookie())
        if len(args.get('code', [])) != 1 or not 1 <= len(args['code'][0]) <= 4096:
            app.identity.flows.discard(token)
            return _redirect(h, 'failed', cookie=ident.flow_cookie())
        service = app.cfg.data['identity']
        client = service['providers'][provider]
        target = redirect_uri(service['origin'], provider)
    # No configuration or login lock during a provider request.
    try:
        identity = providers.exchange(provider, client['clientId'], client['secret'], target,
                                      args['code'][0], flow['verifier'], flow['nonce'])
    except providers.ProviderError:
        with app.auth_lock:
            app.identity.flows.discard(token)
        return _redirect(h, 'failed', cookie=ident.flow_cookie())
    with app.auth_lock, app.cfg.lock:
        if app.identity.flows.get(token) is not flow or not _active(h, app, flow):
            return _redirect(h, 'expired')
        app.identity.flows.discard(token)
        binding = _binding(app, provider, client['clientId'], identity)
        member = _owner(app.cfg.data['users'], provider, binding['key'])
        pending = _owner(app.cfg.data.get('registrations', {}).get('pending', []), provider, binding['key'])
        if flow['intent'] == 'link':
            if not secrets.compare_digest(ident.fingerprint(app.cfg, h.cookie()), flow['session']):
                return _redirect(h, 'expired', cookie=ident.flow_cookie())
            try:
                rec = ident.current(h, app)
            except ident.Rejection:
                return _redirect(h, 'expired', cookie=ident.flow_cookie())
            if rec['name'] != flow['user'] or _record(rec, provider) or member or pending:
                return _redirect(h, 'conflict', cookie=ident.flow_cookie())
            review = dict(stage='review', user=rec['name'], session=flow['session'], provider=provider,
                          revision=flow['revision'], binding=binding)
            return _redirect(h, 'review', cookie=_ticket(app, review))
        if h.authed():
            return _redirect(h, 'conflict', cookie=ident.flow_cookie())
        if pending:
            return _redirect(h, 'pending', cookie=ident.flow_cookie())
        next_flow = dict(provider=provider, revision=flow['revision'], binding=binding)
        if flow['intent'] == 'invite':
            if member:
                return _redirect(h, 'conflict', cookie=ident.flow_cookie())
            if not api_invites.find_link(app, flow['invite']):
                return _redirect(h, 'expired', cookie=ident.flow_cookie())
            next_flow.update(stage='enroll', invite=flow['invite'])
            return _redirect(h, 'enroll', cookie=_ticket(app, next_flow))
        if not member or not member.get('auth'):
            return _redirect(h, 'unknown', cookie=ident.flow_cookie())
        if member.get('mfa'):
            next_flow.update(stage='factor', user=member['name'], epoch=member.get('epoch', 1), tries=5)
            return _redirect(h, 'factor', cookie=_ticket(app, next_flow))
        return _redirect(h, 'success', session=_finish(h, member, app, provider))


def _pending(h, app, stage, body=None):
    token = ident.flow_token(h)
    flow = app.identity.flows.get(token)
    require(_active(h, app, flow) and flow['stage'] == stage, STALE, 403)
    if stage == 'review':
        rec = ident.current(h, app)
        require(rec['name'] == flow['user'] and
                secrets.compare_digest(ident.fingerprint(app.cfg, h.cookie()), flow['session']), STALE, 403)
    else:
        require(stage in ('enroll', 'factor') and not h.authed(), STALE, 403)
    if body is not None:
        # A second tab may have replaced the cookie after the first tab rendered its form.
        require(body.get('attempt') == ident.fingerprint(app.cfg, 'review', token), STALE, 403)
    return flow


@private_route('GET', r'pending/(review|enroll|factor)', public=True)
def pending(h, app, m):
    with app.auth_lock, app.cfg.lock:
        flow = _pending(h, app, m.group(1))
        data = dict(attempt=ident.fingerprint(app.cfg, 'review', ident.flow_token(h)), provider=flow['provider'])
        if flow['stage'] != 'factor':
            data['label'] = flow['binding']['label']
        if flow['stage'] == 'review':
            data['name'] = flow['user']
    return ok(h, data)


@private_route('POST', r'cancel/(review|enroll|factor)', public=True)
def cancel(h, app, m):
    with app.auth_lock, app.cfg.lock:
        _pending(h, app, m.group(1), h.body())
        app.identity.flows.discard(ident.flow_token(h))
    return ok(h, headers={'Set-Cookie': ident.flow_cookie()})


@private_route('POST', 'review', role='viewer')
def review(h, app, m):
    with app.auth_lock, app.cfg.lock:
        data = h.body()
        flow = _pending(h, app, 'review', data)
        require(data.get('approve') is True, 'Подтверди выбранный профиль.')
        rec = ident.current(h, app)
        provider, binding = flow['provider'], flow['binding']
        pending = app.cfg.data.get('registrations', {}).get('pending', [])
        require(not _record(rec, provider) and not _owner(app.cfg.data['users'], provider, binding['key'])
                and not _owner(pending, provider, binding['key']),
                'Этот профиль уже привязан к аккаунту или заявке.', 409)
        with ident.change(app.cfg, rec):
            rec.setdefault('identities', {})[provider] = binding
            ident.bump(rec)
        app.identity.flows.discard(ident.flow_token(h))
        ident.log(app, 'Подключён вход через ' + provider, rec)
        mail.notify(app, h, rec, 'К вашему аккаунту подключён вход через ' + provider + '. Прежние сеансы завершены.')
        session = h.session_headers(rec)
    return ok(h, headers={'Set-Cookie': [ident.flow_cookie(), session['Set-Cookie']]})


@private_route('POST', 'finish', public=True)
def finish(h, app, m):
    with app.auth_lock, app.cfg.lock:
        data = h.body()
        flow = _pending(h, app, 'factor', data)
        rec = app.user_rec(flow['user'])
        provider = flow['provider']
        require(rec and rec.get('auth') and rec.get('mfa') and rec.get('epoch', 1) == flow['epoch']
                and _record(rec, provider).get('key') == flow['binding']['key'], STALE, 403)
        require(app.identity.allow(('factor', flow['user']), 8)
                and app.identity.allow(('factor-ip', h.ip()), 30), ident.RETRY, 429)
        flow['tries'] -= 1
        if flow['tries'] == 0:
            app.identity.flows.discard(ident.flow_token(h))
        require(ident.verify_factor(app.cfg, rec, data.get('code')), 'Проверь код второго фактора.', 403)
        app.identity.flows.discard(ident.flow_token(h))
        session = _finish(h, rec, app, provider)
    return ok(h, headers={'Set-Cookie': [ident.flow_cookie(), session['Set-Cookie']]})


@private_route('POST', 'enroll', public=True)
def enroll(h, app, m):
    with app.auth_lock, app.cfg.lock:
        data = h.body()
        flow = _pending(h, app, 'enroll', data)
        require(app.identity.allow(('enroll', h.ip()), 12), ident.RETRY, 429)
        provider = flow['provider']
        for records in [app.cfg.data['users'], app.cfg.data.get('registrations', {}).get('pending', [])]:
            require(not _owner(records, provider, flow['binding']['key']),
                    'Этот способ уже связан с аккаунтом или заявкой.', 409)
        api_invites.register_locked(app, flow['invite'], data, {provider: flow['binding']})
        app.identity.flows.discard(ident.flow_token(h))
    return ok(h, headers={'Set-Cookie': ident.flow_cookie()})
