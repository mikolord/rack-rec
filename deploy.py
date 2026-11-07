"""Deploy Rack Rec to the NAS: pack code -> /tmp/rr.tgz -> docker build -> smoke test INSIDE the new image -> recreate the container.
The NAS password is read from racklive_deploy.py (not copied here). data/ and recordings/ are never touched.
Run: python deploy.py   (python build.py and python tools/smoke.py first)"""
import io, os, re, sys, tarfile, paramiko

SRC = os.path.dirname(os.path.abspath(__file__))
DST = '/volume1/docker/rackrec'
PORT = 9996
PW = re.search(r"^PW = '([^']+)'", open(r'C:\Users\Admin\network-tools\racklive_deploy.py', encoding='utf-8').read(), re.M).group(1)
FILES = ['rackrec', 'tools/run_tests.sh', 'tools/smoke.py', 'tools/discover_test.py', 'tools/creds_test.py', 'tools/recorder_test.py', 'tools/archive_test.py', 'tools/events_test.py', 'tools/motion_test.py', 'tools/notify_test.py', 'tools/users_test.py', 'tools/ptz_test.py', 'Dockerfile', 'web/index.html', 'web/styles.css', 'web/app.js', 'web/manifest.json', 'web/icon.svg',
         'web/icon-192.png', 'web/icon-512.png', 'web/apple-touch-icon.png', 'web/vendor']
RUN = (f'docker run -d --name rackrec --restart unless-stopped --network host -e RR_PORT={PORT} -e TZ=Europe/Moscow '
       f'-v {DST}/data:/data -v {DST}/recordings:/recordings rackrec:1')

buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode='w:gz') as tar:
    for f in FILES:
        tar.add(os.path.join(SRC, f), arcname=f, filter=lambda ti: None if '__pycache__' in ti.name else ti)
data = buf.getvalue()

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect('192.168.1.3', username='miko', password=PW, timeout=10, look_for_keys=False, allow_agent=False)
i, o, e = c.exec_command('cat > /tmp/rr.tgz')
i.write(data); i.channel.shutdown_write(); o.read()
script = f'''export PATH=$PATH:/usr/local/bin
set -e
mkdir -p {DST}/data {DST}/recordings
cd {DST}
tar xzf /tmp/rr.tgz
docker tag rackrec:1 rackrec:1-prev 2>/dev/null || true      # rollback point
docker build -q -t rackrec:1 .
echo "--- smoke inside the image"
docker run --rm rackrec:1 sh tools/run_tests.sh
echo "--- recreate"
docker stop -t 20 rackrec >/dev/null 2>&1 || true
docker rm -f rackrec >/dev/null 2>&1 || true
{RUN}
sleep 5
docker ps --filter name=rackrec --format '{{{{.Names}}}} {{{{.Status}}}}'
docker logs --tail 5 rackrec
'''
i, o, e = c.exec_command("sudo -S -p '' sh -s", timeout=2400)
i.write(PW + '\n' + script); i.channel.shutdown_write()
print(o.read().decode(errors='replace'))
err = e.read().decode(errors='replace')
if err.strip():
    print('STDERR:', err[-2500:])
print(f'sent {len(data) // 1024} KB')
code = o.channel.recv_exit_status()
sys.exit(code)
