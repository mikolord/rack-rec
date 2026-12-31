"""Receive a test message over TLS on loopback. Never contact an external recipient."""
from email import policy
from email.parser import BytesParser
import os
from pathlib import Path
import socketserver
import ssl
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import identity_mail
from tools.identity_tls import issue_certificate


class Inbox(socketserver.BaseRequestHandler):
    def handle(self):
        srv = self.server
        conn = self.request
        conn.settimeout(4)
        src = None
        try:
            if srv.implicit_tls:
                conn = srv.tls.wrap_socket(conn, server_side=True)
            conn.sendall(b'220 localhost fixture\r\n')
            src = conn.makefile('rb')
            for _ in range(12):
                line = src.readline(4096)
                if not line:
                    return
                command = line.split(b' ', 1)[0].strip().upper()
                if command in (b'EHLO', b'HELO'):
                    if isinstance(conn, ssl.SSLSocket):
                        conn.sendall(b'250 localhost\r\n')
                    else:
                        conn.sendall(b'250-localhost\r\n250 STARTTLS\r\n')
                elif command == b'STARTTLS':
                    src.close()
                    conn.sendall(b'220 Ready\r\n')
                    conn = srv.tls.wrap_socket(conn, server_side=True)
                    src = conn.makefile('rb')
                elif command == b'QUIT':
                    conn.sendall(b'221 Bye\r\n')
                    return
                elif not isinstance(conn, ssl.SSLSocket):
                    srv.errors.append('Unencrypted message or authentication')
                    return
                elif command in (b'MAIL', b'RCPT'):
                    srv.envelope.append(line.strip().lower())
                    conn.sendall(b'250 OK\r\n')
                elif command == b'DATA':
                    conn.sendall(b'354 Send\r\n')
                    message = bytearray()
                    while len(message) < 32768:
                        row = src.readline(4096)
                        if not row or row == b'.\r\n':
                            break
                        message.extend(row)
                    srv.messages.append(BytesParser(policy=policy.default).parsebytes(bytes(message)))
                    conn.sendall(b'250 Accepted\r\n')
                else:
                    srv.errors.append('Unexpected command')
                    return
        except ssl.SSLError as exc:
            if srv.trusted:
                srv.errors.append(exc.reason)
        finally:
            if src:
                src.close()
            conn.close()


class PrivateMail(unittest.TestCase):
    def exercise(self, implicit, trusted):
        with tempfile.TemporaryDirectory() as folder, socketserver.TCPServer(('127.0.0.1', 0), Inbox) as srv:
            root = Path(folder)
            issue_certificate(root)
            cert = root / 'certificate.pem'
            srv.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            srv.tls.load_cert_chain(cert, root / 'test-key.pem')
            srv.implicit_tls, srv.trusted = implicit, trusted
            srv.errors, srv.envelope, srv.messages = [], [], []
            srv.timeout = 6
            thread = threading.Thread(target=srv.handle_request, daemon=True)
            thread.start()
            params = dict(host='127.0.0.1', port=srv.server_address[1], secure=implicit,
                          sender='camera@example.org', user='', password='')
            args = (params, 'viewer@example.org', 'Восстановление доступа', 'Пример личного письма.')
            if trusted:
                with patch.dict(os.environ, SSL_CERT_FILE=str(cert)):
                    identity_mail.deliver(*args)
            else:
                with self.assertRaises(ssl.SSLCertVerificationError):
                    identity_mail.deliver(*args)
            thread.join(7)
            self.assertFalse(thread.is_alive())
            self.assertFalse(srv.errors)
            self.assertEqual(len(srv.messages), int(trusted))
            if trusted:
                self.assertEqual(srv.envelope, [b'mail from:<camera@example.org>', b'rcpt to:<viewer@example.org>'])
                self.assertEqual(srv.messages[0]['To'], args[1])
                self.assertEqual(srv.messages[0]['Subject'], 'Viora · ' + args[2])
                self.assertEqual(srv.messages[0].get_content().strip(), args[3])
            else:
                self.assertEqual(srv.envelope, [])

    def test_tls_and_starttls(self):
        for implicit in [False, True]:
            for trusted in [True, False]:
                with self.subTest(implicit=implicit, trusted=trusted):
                    self.exercise(implicit, trusted)


if __name__ == '__main__':
    unittest.main()
