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
    page.set_default_timeout(45000)
    page.goto(url)
    page.wait_for_function('video.readyState >= 2')
    page.on("pageerror", lambda error: print("Browser error", error))
    assert page.locator('.field').count() == 7
    page.locator('.jump').first.click()
    page.wait_for_function("video.currentTime > 4")
    power = page.locator('[data-key="hit.power"]')
    power.fill('85')
    page.wait_for_selector('#still:visible')
    page.wait_for_function("document.getElementById('still').naturalWidth===960")
    updates = power.evaluate("""async slider => {
        let count = 0;
        const observer = new MutationObserver(() => count++);
        observer.observe(document.getElementById('still'), {attributeFilter:['src']});
        for (let i=1; i<=85; i++) {
            slider.value = i;
            slider.dispatchEvent(new Event('input'));
            await new Promise(resolve => setTimeout(resolve, 12));
        }
        observer.disconnect();
        return count;
    }""")
    print("During continuous drag:", updates, "frames")
    assert updates >= 2
    first = page.locator('#still').get_attribute('src')
    page.locator('[data-key="hit.color"]').fill('#37b9ff')
    page.locator('[data-key="hit.shake"]').click()
    page.locator('[data-key="hit.decay"]').select_option('线性')
    page.locator('[data-key="hit.duration"]').fill('0.5')
    page.wait_for_function("src => document.getElementById('still').src !== src", arg=first)
    page.wait_for_timeout(300)
    if os.getenv("REVIEW_SCREENSHOT"):
        page.screenshot(path=os.environ["REVIEW_SCREENSHOT"])
    assert not (root / 'parameters.json').exists()
    page.click('#discard')
    assert power.input_value() == '60'
    assert not page.locator('#still').is_visible()
    power.fill('85')
    page.click('#apply')
    page.wait_for_function("video.readyState>=2 && !document.querySelector('#groups').inert && document.querySelector('#still').hidden")
    assert json.loads((root / 'parameters.json').read_text()) == {'hit.power':85}
    page.reload()
    page.wait_for_function('video.readyState >= 2')
    assert power.input_value() == '85'
    page.click('#defaults')
    assert power.input_value() == '60'
    page.click('#discard')
    assert power.input_value() == '85'
    print('PASS controls and persistence')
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
    assert power.input_value() == '85'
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
        for item in ('main.py','render.py','server.py','worker.py','ui.py'):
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
