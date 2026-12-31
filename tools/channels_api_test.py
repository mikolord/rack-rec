"""NVR import with synthetic addresses and a disposable server."""
import json
import secrets
from urllib.parse import quote
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rackrec import api_channels, backup, ff, store
from srvtest import TestServer

SAMPLE_PASSWORD = secrets.token_urlsafe(18)


def preview(server, **overrides):
    body = {'host': '192.0.2.41', 'mode': 'dahua', 'count': 4, 'user': 'tester', 'password': SAMPLE_PASSWORD}
    body.update(overrides)
    code, data = server.call('POST', '/api/nvr/channels/preview', body)
    return code, data


def main():
    with TestServer() as server:
        code, result = preview(server)
        assert code == 200 and len(result['channels']) == 4
        assert SAMPLE_PASSWORD not in json.dumps(result) and 'rtsp://' not in json.dumps(result)
        code, added = server.call('POST', '/api/nvr/channels/import', {'preview': result['preview'], 'channels': [1, 3]})
        assert code == 200 and added['count'] == 2
        config = json.loads((Path(server.data_dir) / 'config.json').read_text())
        cameras = config['cameras']
        assert len(cameras) == 2 and all(c['record'] == 'off' for c in cameras)
        assert cameras[1]['nvr']['channel'] == 3 and cameras[1]['nvr']['family'] == 'dahua'
        assert cameras[0]['password'] == SAMPLE_PASSWORD
        code, result = preview(server)
        assert server.call('POST', '/api/nvr/channels/import', {'preview': result['preview'], 'channels': [1, 2]})[0] == 409
        assert len(json.loads((Path(server.data_dir) / 'config.json').read_text())['cameras']) == 2
        assert preview(server, mode='manual', path='/same')[0] == 400
        assert preview(server, mode='manual', path='/ch/{ch}?password=secret')[0] == 400
        code, result = preview(server, mode='hikvision')
        assert server.call('POST', '/api/nvr/channels/import', {'preview': result['preview'], 'channels': [99]})[0] == 400
        assert server.call('POST', '/api/nvr/channels/preview', {}, anon=True)[0] in (401, 403)
        for bad in (0, -1, True, 65536, 'another'):
            assert preview(server, rtspPort=bad)[0]==400
        code, result = preview(server, mode='tiandy', rtspPort=8554)
        assert code==200
        assert server.call('POST','/api/nvr/channels/import',{'preview':result['preview'],'channels':[4]})[0]==200
        config = store.Store(server.data_dir)
        cam = config.cameras[-1]
        assert cam['url'].endswith(':8554/4/1') and cam['sub'].endswith(':8554/4/2')
        print('ok Tiandy main and sub, non-default port')
        secret = secrets.token_urlsafe(18) + '&:@'
        user = secrets.token_hex(6)
        code, result = preview(server, mode='xmeye', user=user, password=secret)
        assert code==200
        assert server.call('POST','/api/nvr/channels/import',{'preview':result['preview'],'channels':[2]})[0]==200
        st = server.call('GET','/api/state')[1]
        config = store.Store(server.data_dir)
        cam = config.cameras[-1]
        assert cam['url'].endswith('/user=&password=&channel=2&stream=0.sdp?real_stream')
        assert cam['sub'].endswith('/user=&password=&channel=2&stream=1.sdp?real_stream')
        assert secret not in json.dumps(st) and secret.encode() not in backup.export(config)
        assert quote(secret,safe='') not in json.dumps(st) and quote(secret,safe='').encode() not in backup.export(config)
        actual = ff.full_url(cam)
        masked = ff.friendly('RTSP ' + actual, cam)
        assert user not in masked and quote(secret,safe='') not in masked
        assert ff.normalize(actual)==(cam['url'],user,secret)
        assert quote(secret,safe='') in actual
        assert ff.normalize(ff.full_url(dict(cam,url=cam['sub'])))[0]==cam['sub']
        print('ok XMEye strips path credentials, redacts errors, backup and state')
    rows = [{'ch': 1, 'main': 'rtsp://192.0.2.41/a', 'source': 's'},
            {'ch': 2, 'main': 'rtsp://192.0.2.41/a', 'source': 't'}]
    with patch.object(api_channels.channels, 'channels', return_value=rows):
        try:
            api_channels._rows({'host': '192.0.2.41', 'mode': 'onvif'})
            raise AssertionError('duplicate accepted')
        except ValueError:
            pass
    print('ВСЁ OK: channel import API')


if __name__ == '__main__':
    main()
