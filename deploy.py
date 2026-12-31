"""Build and test Viora on Synology using the Mac's private nas-run / nas-put helpers.

python deploy.py --check-only       # isolated image, prints the checked job path
python deploy.py --activate JOB     # switch to exactly those tested bytes
python deploy.py                    # both steps, with automatic rollback
"""
import argparse
import hashlib
import io
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parent
STATIC = ['Dockerfile', '.dockerignore', 'web/index.html', 'web/styles.css', 'web/app.js',
          'web/manifest.json', 'web/icon.svg', 'web/icon-192.png', 'web/icon-512.png',
          'web/apple-touch-icon.png', 'web/sw.js', 'web/demo-sites.webp',
          'web/vendor/id-google.png', 'web/vendor/id-yandex.svg', 'web/vendor/id-telegram.svg']
JOB = re.compile(r'/tmp/viora\.[a-zA-Z0-9]{10}')


def remote(command):
    result = subprocess.run(['nas-run', '--sudo'], input=command, text=True, stdout=subprocess.PIPE, check=True)
    return result.stdout.strip()


def package():
    # Only tracked runtime files, never local data, logs, credentials or developer tools.
    names = subprocess.check_output(['git', 'ls-files', '-z', 'rackrec', 'tools', 'web/vendor'],
                                    cwd=ROOT).decode().split('\0')
    files = STATIC + [name for name in names if name.endswith(('.py', '.sh', '.js'))]
    version = re.search(r"^VERSION = '(\d+\.\d+\.\d+)'", (ROOT / 'rackrec/server.py').read_text(), re.M)[1]
    if (not (ROOT / 'web/app.js').read_text().startswith(f"window.RR_BUILD='{version}';\n")
            or f"const VERSION = '{version}'" not in (ROOT / 'web/sw.js').read_text()
            or any(f'{asset}?v={version}' not in (ROOT / 'web/index.html').read_text()
                   for asset in ('styles.css', 'app.js'))):
        raise SystemExit('Run python build.py before deploying')
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode='w') as archive:
        for name in sorted(files):
            path = ROOT / name
            if path.resolve() != path or not path.is_file():
                raise SystemExit('Invalid package entry: ' + name)
            raw = path.read_bytes()
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            info.mtime = int(path.stat().st_mtime)
            info.mode = 0o644
            archive.addfile(info, io.BytesIO(raw))
    return version, data.getvalue()


def checked_dir(job):
    if not JOB.fullmatch(job):
        raise SystemExit('Invalid deployment job')
    return f"""set -eu
umask 077
export PATH="$PATH:/usr/local/bin"
cd {job}
test "$(stat -c '%u:%a' .)" = 0:700
"""


def check_image(version, data, digest):
    job = remote('umask 077; mktemp -d /tmp/viora.XXXXXXXXXX')
    prefix = checked_dir(job)
    print(f'Viora {version}: {job}', flush=True)
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / 'source.tar'
        path.write_bytes(data)
        subprocess.run(['nas-put', '--sudo', str(path), job + '/source.tar'], check=True)
    print('Building and testing without production mounts or network', flush=True)
    result = remote(prefix + f"""
echo '{digest}  source.tar' | sha256sum -c -
docker inspect -f '{{{{.Id}}}}' rackrec > original
docker build -q -t rackrec:check-{digest[:12]} - < source.tar > build.log 2>&1
docker image inspect -f '{{{{.Id}}}}' rackrec:check-{digest[:12]} > image
docker run --rm --network none -e RR_BIND=127.0.0.1 "$(cat image)" nice -n 10 sh tools/run_tests.sh > tests.log 2>&1 &
runner=$!
while kill -0 "$runner" 2>/dev/null; do
    sleep 15
    grep '^== ' tests.log | tail -1
done
if wait "$runner" && grep -qx 'ALL TESTS OK' tests.log; then
    echo '{digest}' > passed
    grep -c '^ok ' tests.log
    grep '^SKIP ' tests.log || true
    echo 'ALL TESTS OK'
else
    grep -E '^== |^FAIL |^Traceback|^docker: Error' tests.log | tail -10
    echo 'TESTS FAILED'
fi
""")
    print(result, flush=True)
    if not result.endswith('ALL TESTS OK'):
        raise SystemExit('Candidate rejected, the original container was not changed')
    return job


def activate(job, version, digest):
    prefix = checked_dir(job)
    script = (ROOT / 'deploy-nas.sh').read_text()
    remote(prefix + f"""
test "$(cat passed)" = '{digest}'
test ! -e status
echo '{digest}  source.tar' | sha256sum -c -
cat > activate.sh <<'VIORA_SCRIPT'
{script}
VIORA_SCRIPT
bash -n activate.sh
nohup bash activate.sh {version} > activate.log 2>&1 </dev/null &
""")
    # The switch and rollback run on the NAS even if the SSH session disappears.
    status = remote(prefix + """
for i in $(seq 1 60); do
    result=$(cat status 2>/dev/null || echo starting)
    case "$result" in
        starting|switching) sleep 3 ;;
        *) echo "$result"; exit 0 ;;
    esac
done
echo timed_out
""")
    if status != 'healthy':
        raise SystemExit('Deployment: ' + status + ' (' + job + ')')
    print('Viora ' + version + ' healthy')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check-only', action='store_true')
    mode.add_argument('--activate', metavar='JOB')
    args = parser.parse_args()
    version, data = package()
    digest = hashlib.sha256(data).hexdigest()
    job = args.activate or check_image(version, data, digest)
    if not args.check_only:
        activate(job, version, digest)


if __name__ == '__main__':
    main()
