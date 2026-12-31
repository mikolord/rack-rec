"""Delete only an explicitly confirmed local file from a temporary Viora instance."""
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from archive_remove_test import TestServer, video_file


def run(engine, mobile):
    with TestServer() as server:
        def call(method, route, body):
            status, data = server.call(method, '/api/' + route, body)
            assert status == 200, (route, status)
            return data

        cid = call('POST', 'cameras', {'name': 'Вход', 'url': 'demo://test'})['camera']['id']
        t = int(time.time()) - 2600
        data = video_file(server.rec_dir, cid, t, t + 90)
        file = Path(server.rec_dir) / data['file']
        if server.ffmpeg:
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=s=320x180:r=3:d=90',
                            '-an', '-c:v', 'libx264', '-preset', 'ultrafast', '-movflags', '+faststart',
                            '-y', str(file)], check=True)
            os.utime(file, (t + 90, t + 90))
        lock = call('POST', 'locks', {'cam': cid, 'from': t+5, 'to': t+20})['lock']['id']
        browser = engine.launch(headless=True)
        errors, mutations = [], []

        def play():
            context = browser.new_context(viewport={'width': 390 if mobile else 1440, 'height': 850},
                                          is_mobile=mobile, has_touch=mobile, service_workers='block')
            jar = next(h.cookiejar for h in server.op.handlers if hasattr(h, 'cookiejar'))
            cookie = next(iter(jar))
            context.add_cookies([{'name': cookie.name, 'value': cookie.value, 'url': server.base}])
            page = context.new_page()
            page.set_default_timeout(7000)
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('request', lambda r: mutations.append(r.url) if r.method == 'DELETE' else None)
            page.goto(server.base + '/#archive')
            page.locator('.ap-play').click()
            page.locator('.ap-more').click()
            page.get_by_role('menuitem', name='Сохранить кадр').wait_for()
            return page, page.get_by_role('menuitem', name='Удалить файл записи', exact=False)

        page, remove = play()
        expect(remove).to_be_disabled()
        expect(remove).to_contain_text('закреплённый')
        page.context.close()
        call('DELETE', 'locks/' + lock, {})
        password = secrets.token_urlsafe(16)
        call('POST', 'users', dict(name='viewer', password=password, role='viewer', perms={'*': ['view', 'archive']}))
        call('POST', 'logout', {})
        call('POST', 'login', dict(name='viewer', password=password))
        page, remove = play()
        expect(remove).to_have_count(0)
        page.context.close()
        call('POST', 'logout', {})
        call('POST', 'login', dict(name='admin', password=server.password))
        page, remove = play()
        remove.click()
        dialog = page.get_by_role('dialog', name='Удалить файл записи?')
        expect(dialog).to_contain_text('Вход')
        dialog.get_by_role('button', name='Отмена').click()
        expect(dialog).to_have_count(0)
        assert not mutations and file.is_file()
        page.locator('.ap-more').click()
        remove.click()
        with page.expect_response(lambda r: r.request.method == 'DELETE' and r.url.endswith('/segment')) as response:
            dialog.get_by_role('button', name='Удалить навсегда').click()
        assert response.value.status == 200 and not file.exists()
        expect(dialog).to_have_count(0)
        expect(page.locator('.ap-play')).to_be_disabled()
        assert len(mutations) == 1 and not errors, errors
        browser.close()
        print('ok local archive file deletion', engine.name, 'mobile' if mobile else 'desktop')


if __name__ == '__main__':
    with sync_playwright() as pw:
        run(pw.webkit, True)
        run(pw.chromium, False)
