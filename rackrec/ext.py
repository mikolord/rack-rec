"""Extension points: API routes and start-up hooks that live in their own files (rackrec/api_*.py), so a feature can be
added end-to-end without editing server.py. A broken extension is reported and skipped — it never stops the NVR.

    from . import ext

    @ext.route('GET', r'cameras/([0-9a-f]{8})/video')          # path after /api/, full match; admins only (role='viewer' / public=True to open it)
    def video_get(h, app, m):                                   # h = the request Handler (h.body(), h.send(), h.err(), h.send_file())
        return h.send(200, {...})

    @ext.on_start
    def start(app): ...                                         # once, after the App is built (start your threads here)
"""
import importlib, pkgutil, re, traceback

ROUTES = []          # (method, compiled regex, function, public, role)
STARTS = []
STOPS = []
LOADED, FAILED = [], {}


def route(method, pattern, public=False, role='admin'):
    """role='admin' (default): administrators only; role='viewer': any logged-in user (check camera access yourself: h.may(cam_id))"""
    if role not in ('admin', 'viewer'):
        raise ValueError('role: admin | viewer')

    def deco(fn):
        ROUTES.append((method.upper(), re.compile(pattern), fn, bool(public), role))
        return fn
    return deco


def on_start(fn):
    STARTS.append(fn)
    return fn


def on_stop(fn):
    """called once on a clean shutdown (SIGTERM / Ctrl+C), before the NVR stops"""
    STOPS.append(fn)
    return fn


def stop():
    for fn in STOPS:
        try:
            fn()
        except Exception:
            traceback.print_exc()


def load(app):
    from . import __path__ as pkg_path
    for m in sorted(pkgutil.iter_modules(pkg_path), key=lambda x: x.name):
        if not m.name.startswith('api_'):
            continue
        try:
            importlib.import_module(f'{__package__}.{m.name}')
            LOADED.append(m.name)
        except Exception as e:
            FAILED[m.name] = f'{type(e).__name__}: {e}'[:300]
            traceback.print_exc()
    for fn in STARTS:
        try:
            fn(app)
        except Exception as e:
            FAILED[getattr(fn, '__module__', '?') + '.' + fn.__name__] = f'{type(e).__name__}: {e}'[:300]
            traceback.print_exc()


def find(method, path, public):
    for meth, rx, fn, pub, role in ROUTES:
        if meth == method and pub == public:
            m = rx.fullmatch(path)
            if m:
                return fn, m, role
    return None, None, None
