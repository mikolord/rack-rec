"""Ephemeral test credentials for loopback only. No changes to the system trust store."""
import subprocess


def issue_certificate(root):
    config_path = root / 'test.cnf'
    config_path.write_text('[req]\ndistinguished_name=dn\nprompt=no\nx509_extensions=ext\n'
                           '[dn]\nCN=localhost\n[ext]\nsubjectAltName=DNS:localhost,IP:127.0.0.1\n')
    subprocess.run(['openssl', 'req', '-new', '-newkey', 'rsa:2048', '-nodes', '-x509', '-days', '1',
                    '-config', config_path, '-keyout', root / 'test-key.pem', '-out', root / 'certificate.pem'],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
