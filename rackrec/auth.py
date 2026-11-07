"""Password (PBKDF2) and signed stateless session tokens bound to a user.
The token carries the user name and that user's epoch: changing the user's password (epoch+1) or deleting the user
logs out all their sessions; the global epoch logs out everyone."""
import base64, hashlib, hmac, secrets, time

ITER = 200_000
SESSION_DAYS = 30


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt.encode(), ITER).hex()
    return {'salt': salt, 'hash': h, 'iter': ITER}


def check_password(password, rec):
    if not rec:
        return False
    h = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), rec['salt'].encode(), rec.get('iter', ITER)).hex()
    return hmac.compare_digest(h, rec['hash'])


def _b64(s):
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip('=')


def _unb64(s):
    return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4)).decode()


def _sig(store, body):
    return hmac.new(store.data['secret'].encode(), body.encode(), hashlib.sha256).hexdigest()


def make_token(store, user):
    exp = int(time.time()) + SESSION_DAYS * 86400
    body = f"{exp}.{store.data['epoch']}.{_b64(user['name'])}.{int(user.get('epoch', 1))}"
    return base64.urlsafe_b64encode(f'{body}.{_sig(store, body)}'.encode()).decode()


def token_user(store, token):
    """-> (name, user_epoch) of a valid token, or None"""
    try:
        exp, epoch, name, uepoch, sig = base64.urlsafe_b64decode(token.encode()).decode().split('.')
        body = f'{exp}.{epoch}.{name}.{uepoch}'
        if hmac.compare_digest(_sig(store, body), sig) and int(exp) > time.time() and int(epoch) == store.data['epoch']:
            return _unb64(name), int(uepoch)
    except Exception:
        pass
    return None
