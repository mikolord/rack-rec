"""50 concurrently connected synthetic locations. This is not a video bandwidth benchmark."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import secrets
import ssl
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tools')]

from rackrec import auth
from rackrec.hub import digest
from rackrec.hub_connector import Client, packet
from hub_fixture import installation, check

COUNT = 50
CHANNELS = 16


def main():
    owner = secrets.token_urlsafe(16)
    sites = [(f'{i+1:016x}', secrets.token_urlsafe(32)) for i in range(COUNT)]
    seed = dict(users=[dict(name='admin', role='admin', auth=auth.hash_password(owner))],
                hub=dict(enabled=True, sites={
                    sid: dict(name='Объект ' + str(i+1), digest=digest(token))
                    for i, (sid, token) in enumerate(sites)}))
    cameras = [dict(id=f'{i+1:08x}', name='Камера ' + str(i+1), online=True, recording=i < 12,
                    hasSub=True, hasAudio=False) for i in range(CHANNELS)]
    with installation(config=seed, password=owner) as central:
        ctx = ssl.create_default_context(cafile=central.gateway.ca)
        ready = threading.Barrier(COUNT + 1, timeout=30)

        def agent(index):
            sid, token = sites[index]
            conn = Client(central.gateway.origin, sid + '.' + token, timeout=24, context=ctx)
            try:
                reply = conn.post('poll', packet(dict(run=sid, slots=1, cameras=cameras, archive=False, hello=True)))
                assert reply['name'] == 'Объект ' + str(index+1)
                ready.wait()
                jobs = conn.post('poll', packet(dict(run=sid, slots=1)))['jobs']
                assert len(jobs) == 1
                job = jobs[0]
                assert job['op'] == 'events' and job['cid'] == cameras[0]['id'] and not job['args']
                body = packet(dict(events=[dict(t=1700000000 + index, kind='human')]))
                conn.post('result/' + job['id'], body, dict(run=sid, status=200, offset=0, total=len(body), meta={}))
            finally:
                conn.close()

        def read(index):
            sid = sites[index][0]
            data = check(central, 'hub/sites/' + sid + '/events/' + cameras[0]['id'])
            assert data['events'][0]['t'] == 1700000000 + index

        with ThreadPoolExecutor(max_workers=COUNT) as workers, ThreadPoolExecutor(max_workers=12) as clients:
            scheduled = [workers.submit(agent, i) for i in range(COUNT)]
            ready.wait()
            rows = check(central, 'state')['hub']['sites']
            assert len(rows) == COUNT and all(row['total'] == CHANNELS and row['online']
                                               and row['recording'] == 12 for row in rows)
            start = time.monotonic()
            list(clients.map(read, range(COUNT)))
            for result in scheduled:
                result.result(timeout=12)
            elapsed = time.monotonic() - start
        print(f'ok  {COUNT} TLS sites × {CHANNELS} channels, {COUNT} isolated event requests in {elapsed:.2f} s')


if __name__ == '__main__':
    main()
