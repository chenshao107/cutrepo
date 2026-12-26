"""Optional browser integration test. Runs in a disposable copy of the demo."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.request import urlopen


def check(root, browser):
    url = 'http://127.0.0.1:18787/'
    page = browser.new_page()
    page.set_default_timeout(20000)
    page.goto(url)
    page.wait_for_function('video.readyState >= 2')
    box = page.locator('#ruler').bounding_box()
    page.mouse.move(box['x'] + box['width'] * .4, box['y'] + 12)
    page.mouse.down()
    page.mouse.move(box['x'] + box['width'] * .55, box['y'] + 12, steps=12)
    page.mouse.up()
    page.fill('#text', '撞击时的闪光弱一点')
    page.click('#save')
    page.wait_for_selector('article')
    state = root / '.review/state.json'
    old = json.loads(state.read_text())
    assert 3.5 < old['start'] < 3.7 and 4.85 < old['end'] < 5.05
    src = root / 'main.py'
    before = src.read_text()
    src.write_text('raise RuntimeError("test failure")')
    page.wait_for_selector('#error:visible')
    assert page.evaluate('video.readyState >= 2')
    src.write_text(before + '\nTITLE = "第二版"\n')
    page.wait_for_function('document.querySelector("#title").textContent === "第二版" && video.readyState>=2')
    page.wait_for_timeout(600)
    new = json.loads(state.read_text())
    assert old['version'] != new['version']
    assert all(abs(old[k]-new[k]) < .01 for k in ['time','start','end'])
    page.keyboard.press('ArrowLeft')
    page.wait_for_timeout(350)
    assert abs(page.evaluate('video.currentTime') - new['time'] + 1/24) < .01
    page.on('dialog', lambda dialog: dialog.accept())
    page.get_by_text('删除', exact=True).first.click()
    page.wait_for_selector('article', state='detached')


if __name__ == '__main__':
    from playwright.sync_api import sync_playwright
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        root = Path(folder)
        for item in ('main.py','render.py','server.py'):
            shutil.copy(item, root)
        for folder in ('assets','web'):
            shutil.copytree(folder, root / folder)
        proc = subprocess.Popen([str(Path('.venv/bin/python').absolute()), 'server.py'],
                                cwd=root, env=dict(os.environ, PORT='18787'))
        try:
            browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM'))
            for _ in range(50):
                assert proc.poll() is None
                try:
                    urlopen('http://127.0.0.1:18787/status', timeout=1).close()
                    break
                except OSError:
                    time.sleep(.1)
            check(root, browser)
            browser.close()
            print('PASS')
        finally:
            proc.terminate()
            proc.wait()
