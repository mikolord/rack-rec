"""Private mail for account recovery. Never send codes through the notification queue."""
import email.message
import re
import smtplib
import ssl
import threading

from .identity import fingerprint, configured

_delivery = threading.BoundedSemaphore(4)


def address(raw):
    if not isinstance(raw, str):
        return ''
    value = raw.strip().lower()
    if (len(value) > 254 or not re.fullmatch(
            r"[a-z0-9!#$%&'*+/=?^_`{|}~.-]{1,64}@[a-z0-9.-]{1,190}\.[a-z]{2,63}", value)):
        return ''
    local, domain = value.split('@')
    if local[0] == '.' or local[-1] == '.' or '..' in value:
        return ''
    if any(not label or len(label) > 63 or label[0] == '-' or label[-1] == '-' for label in domain.split('.')):
        return ''
    return value


def transport(cfg):
    """Reuse only SMTP transport. The list of alert recipients must never get login messages."""
    saved = cfg.data['settings'].get('email') or {}
    if not isinstance(saved, dict):
        return {}
    sender = address(saved.get('sender') or saved.get('user'))
    host = saved.get('host')
    port = saved.get('port')
    if (not sender or not isinstance(host, str) or not re.fullmatch(r'[A-Za-z0-9._-]{1,120}', host)
            or not isinstance(port, int) or not 1 <= port <= 65535
            or not (saved.get('secure') is True or saved.get('starttls') is True)):
        return {}
    return dict(host=host, port=port, sender=sender, user=saved.get('user') or '',
                password=saved.get('password') or '', secure=saved.get('secure') is True)


def mail_key(cfg):
    spec = transport(cfg)
    # A new SMTP host (including one loaded from a backup) must be confirmed again.
    return fingerprint(cfg, 'smtp', spec) if spec else ''


def enabled(cfg, h):
    data = cfg.data.get('identity', {})
    return bool(configured(cfg, h) and data.get('mail') and data.get('mailKey')
                and data['mailKey'] == mail_key(cfg))


def deliver(spec, recipient, subject, text):
    msg = email.message.EmailMessage()
    msg['From'] = spec['sender']
    msg['To'] = recipient
    msg['Subject'] = 'Viora · ' + subject
    msg.set_content(text)
    context = ssl.create_default_context()
    if spec['secure']:
        client = smtplib.SMTP_SSL(spec['host'], spec['port'], timeout=12, context=context)
    else:
        client = smtplib.SMTP(spec['host'], spec['port'], timeout=12)
    with client:
        if not spec['secure']:
            client.starttls(context=context)  # fail closed before authentication or sending any code
        if spec['user']:
            client.login(spec['user'], spec['password'])
        client.send_message(msg, from_addr=spec['sender'], to_addrs=[recipient])


def queue(app, recipient, subject, text):
    spec = transport(app.cfg)
    if not spec or not address(recipient) or not _delivery.acquire(blocking=False):
        return False

    def send():
        try:
            deliver(spec, recipient, subject, text)
        except Exception:
            # Never log SMTP replies: they can repeat the entire mail or address.
            journal = getattr(app, 'journal', None)
            if journal:
                journal.add('system', 'Не удалось доставить письмо Viora. Проверьте SMTP и TLS.',
                            level='warn', spam=60)
        finally:
            _delivery.release()

    try:
        threading.Thread(target=send, name='account-mail', daemon=True).start()
    except RuntimeError:
        _delivery.release()
        return False
    return True


def notify(app, h, rec, action, previous=None):
    if enabled(app.cfg, h):
        for addr in {rec.get('verifiedEmail'), previous}:
            if addr:
                queue(app, addr, 'Безопасность аккаунта',
                      f"{action}\nСервер: {app.cfg.data['identity']['origin']}\n"
                      'Если это были не вы, обратитесь к администратору сервера и смените пароль.')
