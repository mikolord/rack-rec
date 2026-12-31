"""Temporary Viora servers. Only loopback TLS, synthetic cameras and ephemeral keys."""
from contextlib import contextmanager
from datetime import datetime
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import ssl
import subprocess
import tempfile
import threading
import time

from identity_tls import issue_certificate
from srvtest import TestServer


class Gateway(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        pass

    def forward(self):
        headers = {k: v for k, v in self.headers.items()
                   if k.lower() not in ('x-real-ip', 'x-forwarded-proto', 'connection', 'transfer-encoding')}
        headers.update({'X-Real-IP': self.client_address[0], 'X-Forwarded-Proto': 'https'})
        upstream = http.client.HTTPConnection('127.0.0.1', self.server.upstream, timeout=32)
        try:
            body = self.rfile.read(int(self.headers['Content-Length'])) if self.headers.get('Content-Length') else None
            upstream.request(self.command, self.path, body, headers)
            reply = upstream.getresponse()
            self.send_response(reply.status)
            for k, v in reply.getheaders():
                if k.lower() not in ('server', 'date', 'connection'):
                    self.send_header(k, v)
            self.end_headers()
            if self.command != 'HEAD':
                while True:
                    data = reply.read(65536)
                    if not data:
                        break
                    self.wfile.write(data)
        except (BrokenPipeError, OSError, http.client.HTTPException):
            self.close_connection = True
        finally:
            upstream.close()

    do_GET = do_POST = do_DELETE = do_PUT = do_HEAD = forward


class TestGateway(ThreadingHTTPServer):
    request_queue_size = 128

    def get_request(self):
        sock, addr = super().get_request()
        return self.context.wrap_socket(sock, server_side=True, do_handshake_on_connect=False), addr

    def finish_request(self, sock, addr):
        try:
            sock.do_handshake()
        except (ssl.SSLError, ConnectionError):
            return
        super().finish_request(sock, addr)


@contextmanager
def installation(enabled=True, config=None, password="correct horse"):
    with tempfile.TemporaryDirectory(prefix='viora-hub-tls-') as tmp:
        folder = Path(tmp)
        issue_certificate(folder)
        cert = str(folder / 'certificate.pem')
        with TestGateway(('127.0.0.1', 0), Gateway) as proxy:
            proxy.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            proxy.context.load_cert_chain(cert, folder / 'test-key.pem')
            proxy.origin = 'https://127.0.0.1:' + str(proxy.server_port)
            proxy.ca = cert
            env = dict(RR_TRUSTED_PROXIES='127.0.0.1', RR_PUBLIC_ORIGIN=proxy.origin,
                       RR_HUB_ENABLED='1' if enabled else '0')
            with TestServer(env=env, config=config, password=password) as hub:
                if config is not None:
                    check(hub, 'login', dict(name='admin', password=password))
                hub.gateway = proxy
                proxy.upstream = hub.port
                thread = threading.Thread(target=proxy.serve_forever, daemon=True)
                thread.start()
                try:
                    yield hub
                finally:
                    proxy.shutdown()
                    thread.join(3)


def check(server, path, body=None, *, status=200, raw=False, method=None, auth=True, headers=None):
    if not path.startswith('/'):
        path = '/api/' + path
    hdr = {'Origin': server.base, **(headers or {})}
    actual, data = server.call(method or ('GET' if body is None else 'POST'), path, body, raw=raw,
                               anon=not auth, headers=hdr)
    if actual != status:
        msg = data.get('error', '') if isinstance(data, dict) else ''
        raise AssertionError(f'{path.split("?")[0]} expected {status}, got {actual}: {msg[:120]}')
    return data


def edit(server, action, *, status=200, **values):
    revision = check(server, 'hub/config')['revision']
    return check(server, 'hub/config', dict(action=action, revision=revision, password=server.password,
                                            **values), status=status)


def add_camera(site, name):
    return check(site, 'cameras', {'name': name, 'url': 'demo://test', 'force': True})['camera']['id']


def eventually(function, timeout=10):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        result = function()
        if result:
            return result
        time.sleep(.15)
    raise AssertionError('Condition did not become true')


def join(hub, site, title, *, cameras=None, archive=True):
    invite = edit(hub, 'invite', name=title)
    edit(site, 'connect', origin=invite['origin'], pairCode=invite['pairCode'], archive=archive, cameras=cameras)
    sid = invite['id']
    eventually(lambda: any(s['id'] == sid and s['online'] for s in check(hub, 'state')['hub']['sites']))
    return sid


def recording(server, cid, *, seconds=5):
    stamp = datetime.now().replace(microsecond=0)
    path = Path(server.rec_dir) / cid / stamp.date().isoformat() / stamp.strftime('%H-%M-%S.mp4')
    path.parent.mkdir(exist_ok=True, parents=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=16',
                    '-t', str(seconds), '-c:v', 'libx264', '-threads', '2', '-preset', 'ultrafast',
                    '-movflags', '+faststart', str(path)], timeout=25, check=True)
    end = stamp.timestamp() + seconds
    os.utime(path, (end, end))
    return path
