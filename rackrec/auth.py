"""Password (PBKDF2) and signed stateless session tokens. Changing the password bumps `epoch`, which invalidates all tokens."""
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


def make_token(store):
    exp = int(time.time()) + SESSION_DAYS * 86400
    body = f"{exp}.{store.data['epoch']}"
    sig = hmac.new(store.data['secret'].encode(), body.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f'{body}.{sig}'.encode()).decode()


def valid_token(store, token):
    try:
        exp, epoch, sig = base64.urlsafe_b64decode(token.encode()).decode().split('.')
        body = f'{exp}.{epoch}'
        good = hmac.new(store.data['secret'].encode(), body.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(good, sig) and int(exp) > time.time() and int(epoch) == store.data['epoch']
    except Exception:
        return False
