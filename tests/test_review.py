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


def check_compact_tracks(page):
    score = page.locator('.layer-lane[data-layer=score]')
    spark = page.locator('.layer-lane[data-layer=sparks]')
    bar = score.locator('.layer-clip')
    assert score.bounding_box()['height'] <= 6
    bar.hover()
    page.wait_for_selector('#track-tip:visible')
    assert '着陆得分' in page.inner_text('#track-tip')
    page.wait_for_function("""() => document.querySelector('#track-tip canvas')
        .getContext('2d').getImageData(0,0,160,88).data.some(x=>x)""")
    bar.click()
    assert 4.7 < page.evaluate('video.currentTime') < 4.9
    assert page.inner_text('#track-count') == '2'
    assert page.is_hidden('#track-tip')
    assert page.get_attribute('[data-mode=frame]', 'aria-pressed') == 'true'
    assert score.bounding_box()['height'] >= 26 and spark.bounding_box()['height'] <= 6
    assert page.is_hidden('#layer-commit')
    page.click('#expand-tracks')
    assert spark.bounding_box()['height'] >= 26
    page.click('#expand-tracks')
    assert spark.bounding_box()['height'] <= 6
    page.click('#layer-close')
    assert score.bounding_box()['height'] <= 6
    page.click('[data-mode=all]')
    page.click('#ruler',position={'x':10,'y':8})
    assert page.get_attribute('[data-mode=frame]', 'aria-pressed') == 'true'
    assert page.inner_text('#track-count') == '0'
    assert page.locator('.layer-item:visible').count() == 0
    page.click('[data-mode=all]')
    page.click('#reset')
    print('PASS compact track preview, direct seek, focused expansion and frame list')


def check_layers(root, page):
    def drag(selector, dx, dy):
        node = page.locator(selector)
        node.scroll_into_view_if_needed()
        box = node.bounding_box()
        x, y = box['x'] + box['width']/2, box['y'] + box['height']/2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x+dx, y+dy, steps=6)
        page.mouse.up()

    def prop(key):
        return float(page.locator(f'[data-prop="{key}"]').input_value())

    page.click('.layer-row[data-layer="score"]')
    score = '.sticker[data-layer="score"]'
    clip = '.layer-lane[data-layer="score"] .layer-clip'
    page.wait_for_selector(score+':visible')
    assert page.locator(score+' img').evaluate('im=>im.naturalWidth') == 156
    assert prop('x') == 469
    assert page.locator('button.icon').evaluate_all("""buttons => buttons.every(
        b => b.title && b.getAttribute('aria-label') && b.querySelector('svg path')?.getAttribute('d')
    )""")
    page.click('#mute')
    page.wait_for_selector('#mute[data-icon="muted"][aria-pressed="true"]')
    page.click('#mute')
    page.wait_for_selector('#mute[data-icon="volume"][aria-pressed="false"]')
    row = page.locator('.layer-item:has([data-layer="score"])')
    eye, lock = row.locator('.quick-eye'), row.locator('.quick-lock')
    eye.click()
    assert not page.locator(score).is_visible()
    assert eye.get_attribute('data-icon') == page.get_attribute('#layer-visible','data-icon') == 'eye-off'
    page.click('#layer-undo')
    assert eye.get_attribute('data-icon') == 'eye' and page.locator(score).is_visible()
    lock.click()
    assert eye.is_disabled() and page.get_attribute('#layer-lock','data-icon') == 'lock'
    page.click('#layer-lock')
    assert lock.get_attribute('data-icon') == 'unlock' and eye.is_enabled()
    time_before = page.evaluate('video.currentTime')
    page.click('.layer-item:has([data-layer="sparks"]) .quick-eye')
    assert page.evaluate('video.currentTime') == time_before
    assert page.get_attribute('.layer-row[data-layer="score"]','aria-pressed') == 'true'
    page.click('#layer-discard')
    print('PASS accessible icons, synced layer toggles and unchanged playhead')
    drag(score,-36,18)
    assert prop('x') < 440 and prop('y') > 125
    page.keyboard.press('Control+z')
    assert prop('x') == 469
    page.click('#layer-redo')
    drag(score+' .se',20,14)
    assert prop('scale') > 110
    drag(score+' .turn',18,2)
    assert prop('rotation') > 5
    page.click('#layer-lock')
    assert page.locator('[data-prop="x"]').is_disabled()
    page.click('#layer-lock')
    page.click('#layer-visible')
    assert not page.locator(score).is_visible()
    page.click('#layer-visible')
    page.click('#raise')
    assert page.locator(score).evaluate('el=>el.style.zIndex') == '2'
    page.click('#magnet')
    start,end=prop('start'),prop('end')
    drag(clip,-36,0)
    assert prop('start') < start and prop('end')-prop('start') == end-start
    drag(clip+' .trim-end',-15,0)
    assert prop('end')-prop('start') < end-start
    page.click('#layer-undo')
    page.click('#layer-discard')
    assert prop('x') == 469
    page.keyboard.press('Alt+ArrowRight')
    assert prop('x') == 470
    version = page.evaluate("video.src")
    page.click('#layer-save')
    page.wait_for_selector('#layer-commit',state='hidden')
    assert json.loads((root/'scene.json').read_text())['overrides'] == {'score':{'x':1}}
    assert page.evaluate('video.src') == version
    page.reload()
    page.wait_for_function('video.readyState >= 2')
    page.click('.layer-row[data-layer="score"]')
    assert prop('x') == 470
    page.wait_for_timeout(300)
    assert json.loads((root/'.review/state.json').read_text())['object'] == 'score'
    page.click('#layer-reset')
    page.click('#layer-save')
    page.wait_for_selector('#layer-commit',state='hidden')
    assert json.loads((root/'scene.json').read_text())['overrides'] == {}
    page.click('#layer-close')
    page.click('#reset')
    # Native imports stay local, have independent timing, and render into exports.
    page.select_option('#png-anchor', 'output')
    page.set_input_files('#png-file',root/'assets/score.png')
    page.wait_for_selector('#remove-png:visible')
    catalog = root/'scene.json'
    entry, = json.loads(catalog.read_text())['images']
    assert entry['anchor']=='output' and entry['defaults']['start']==0
    page.wait_for_selector('.sticker[data-layer^="png_"]:visible')
    assert prop('end') == 72
    subprocess.run([str(Path('.venv/bin/python').absolute()),'-m','cutrepo.render','out.png','--frame','0'],
                   check=True,cwd=root)
    from PIL import Image
    with Image.open(root/'out.png') as frame, Image.open(root/'assets/score.png') as png:
        expected=png.convert('RGBA')
        x,y=next((x,y) for x in range(png.width) for y in range(png.height)
                 if expected.getpixel((x,y))[3] == 255)
        assert frame.getpixel((480-78+x,270-30+y)) == expected.getpixel((x,y))[:3]
    page.once('dialog', lambda d:d.accept())
    page.click('#remove-png')
    page.wait_for_selector('.layer-row[data-layer^="png_"]',state='detached')
    assert json.loads(catalog.read_text())['images']==[]
    page.click('.layer-row[data-layer="sparks"]')
    spark = page.locator('.sticker[data-layer="sparks"]')
    first = spark.evaluate('el=>el.style.transform')
    page.click('#next')
    second = spark.evaluate('el=>el.style.transform')
    assert first != second
    page.keyboard.press('Alt+ArrowRight')
    assert prop('x') == 581 and spark.evaluate('el=>el.style.transform') == second
    page.click('#layer-discard')
    # The browser creates an instance, then an independent Python process edits it.
    page.click('#duplicate-layer')
    page.wait_for_selector('.layer-row[data-layer^="layer_"]')
    clone = page.locator('.layer-row[data-layer^="layer_"]').get_attribute('data-layer')
    slider = page.locator('[data-motion="strength"]')
    assert slider.input_value() == '12'
    page.keyboard.press('Alt+ArrowRight')
    assert prop('x') == 581
    item = page.locator(f'.sticker[data-layer="{clone}"]')
    width = item.evaluate('el=>el.style.width')
    slider.fill('32')
    page.wait_for_function("""([id,w])=>document.querySelector('.sticker[data-layer="'+id+'"]').style.width!==w""",
                           arg=[clone,width])
    page.click('#layer-save')
    page.wait_for_selector('#layer-commit',state='hidden')
    subprocess.run([str(Path('.venv/bin/python').absolute()),'-c',f"""
from cutrepo import Project
p=Project.open()
a,b=p.objects['sparks'],p.objects['{clone}']
assert (a.transform.x,a.motion.strength)==(580,12)
assert (b.transform.x,b.motion.strength)==(581,32)
b.motion.strength=45
b.transform.x=655
p.save()
"""],check=True,cwd=root)
    page.wait_for_function("""()=>document.querySelector('[data-motion="strength"]').value==='45'""")
    assert prop('x') == 655 and page.evaluate('video.src') == version
    page.reload()
    page.wait_for_function('video.readyState>=2')
    page.click(f'.layer-row[data-layer="{clone}"]')
    assert slider.input_value() == '45' and prop('x') == 655
    page.once('dialog', lambda d:d.accept())
    page.click('#remove-png')
    page.wait_for_selector('.layer-row[data-layer^="layer_"]',state='detached')
    page.click('.layer-row[data-layer="sparks"]')
    assert slider.input_value() == '12' and prop('x') == 580
    print('PASS copy, live component preview, Agent edit, reload and delete')
    page.click('#layer-close')
    page.click('#reset')
    print('PASS Python motion with manual adjustments')
    print('PASS image import, composited frame export and removal')
    print('PASS image layers, transform, lock, order, trimming, undo and persistence')


def check(root, browser, url):
    page = browser.new_page()
    page.set_default_timeout(45000)
    page.goto(url)
    page.wait_for_function('video.readyState >= 2')
    browser_errors = []
    page.on("pageerror", lambda error: browser_errors.append(str(error)))
    check_compact_tracks(page)
    check_layers(root, page)
    page.click('[data-mode="all"]')
    page.click('.make-group summary')
    for box in page.locator('.make-group input[type="checkbox"]').all():
        box.check()
    page.click('.make-group button')
    page.wait_for_selector('.track-group .layer-row')
    page.click('.track-group summary')
    assert not page.locator('.track-group .layer-row').first.is_visible()
    page.click('.track-group summary')
    page.click('.track-group button[aria-label="隐藏并静音"]')
    page.wait_for_selector('.track-group button[aria-label="显示并恢复声音"]')
    page.click('.track-group button:text("解组")')
    page.wait_for_selector('.track-group', state='detached')
    print('PASS group, collapse, hide and ungroup')
    assert page.locator('.field').count() == 7
    assert page.locator('.field:visible').count() == 0
    assert page.locator('.object:visible').count() == 3
    page.click('[data-mode="frame"]')
    assert page.locator('#empty').is_visible()
    page.get_by_text('04　定格', exact=True).click()
    assert page.locator('.object:visible').count() == 2
    page.click('[data-object="freeze"]')
    assert page.locator('.field:visible').count() == 1
    page.fill('[data-key="freeze.gray"]', '22')
    page.click('[data-object="replay"]')
    assert page.locator('[data-key="replay.sound"]').is_visible()
    assert not page.locator('[data-key="freeze.gray"]').is_visible()
    page.click('#pin')
    page.get_by_text('02　撞击', exact=True).click()
    assert page.locator('.object:visible').count() == 1
    assert page.locator('[data-key="replay.sound"]').is_visible()
    page.click('#pin')
    assert not page.locator('#inspector').is_visible()
    page.click('[data-mode="range"]')
    assert page.locator('.object:visible').count() == 1
    page.click('[data-mode="all"]')
    page.click('[data-object="hit"]')
    assert page.locator('.field:visible').count() == 5
    page.fill('[data-key="hit.power"]', '20')
    page.click('#defaults')
    page.click('[data-object="freeze"]')
    assert page.locator('[data-key="freeze.gray"]').input_value() == '22'
    page.click('#discard')
    page.click('#close-object')
    assert not page.locator('#inspector').is_visible()
    page.click('[data-object="hit"]')
    page.click('#locate')
    page.wait_for_timeout(300)
    assert json.loads((root/'.review/state.json').read_text())['object'] == 'hit'
    print('PASS object filters, pinning, local reset and drafts')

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
    assert not json.loads((root/'scene.json').read_text())['parameters']
    page.click('#discard')
    assert power.input_value() == '60'
    assert not page.locator('#still').is_visible()
    power.fill('85')
    page.click('#apply')
    page.wait_for_function("video.readyState>=2 && !document.querySelector('#groups').inert && document.querySelector('#still').hidden")
    assert json.loads((root/'scene.json').read_text())['parameters'] == {'hit.power':85}
    page.reload()
    page.wait_for_function('video.readyState >= 2')
    assert not page.locator('#inspector').is_visible()
    page.click('[data-object="hit"]')
    assert power.input_value() == '85'
    page.click('#defaults')
    assert power.input_value() == '60'
    page.click('#discard')
    assert power.input_value() == '85'
    print('PASS controls and persistence')
    page.locator('#ruler').scroll_into_view_if_needed()
    box = page.locator('#ruler').bounding_box()
    page.mouse.move(box['x'] + box['width'] * .4, box['y'] + 12)
    page.mouse.down()
    page.mouse.move(box['x'] + box['width'] * .55, box['y'] + 12, steps=12)
    page.mouse.up()
    page.wait_for_timeout(350)
    page.fill('#text', '撞击时的闪光弱一点')
    page.click('#save')
    page.wait_for_selector('article')
    assert json.loads((root/'.review/notes.json').read_text())[0]['object'] == 'hit'
    state = root / '.review/state.json'
    old = json.loads(state.read_text())
    assert 3.5 < old['start'] < 3.7 and 4.85 < old['end'] < 5.05, (old, box)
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
    # Save a cut without editing Python. The first chapter is [0,96).
    page.get_by_text('02　撞击', exact=True).click()
    page.click('#split')
    page.wait_for_selector('#segments button:nth-child(2)')
    second_id = page.locator('#segments button').nth(1).get_attribute('data-clip')
    assert second_id != 'clip_0'
    page.locator('#segments button').first.click()
    page.click('#loop-cut')
    page.wait_for_function("!video.paused && video.currentTime >= 2.99 && video.currentTime < 5.1")
    page.click('#loop')
    page.evaluate('video.pause()')
    page.click('#roll')
    page.wait_for_function("document.querySelector('#out-frame').value === '97'")
    page.click('#undo-cut')
    page.click('#slip')
    page.wait_for_function("document.querySelector('#in-frame').value === '1'")
    page.click('#undo-cut')
    page.locator("#segments button").nth(1).click()
    page.get_by_text('03　放大回放', exact=True).click()
    page.click('#split')
    page.wait_for_selector('#segments button:nth-child(3)')
    page.click('#undo-cut')
    page.click('#left')
    page.click('#duplicate')
    page.click('#undo-cut')
    page.click('#remove-clip')
    page.click('#undo-cut')
    page.locator('#segments button').first.click()
    page.fill('#out-frame','132')
    page.click('#trim-fields button[type=submit]')
    page.wait_for_function("video.readyState>=2 && Math.abs(video.duration-5.5)<0.05")
    assert [[c['in'],c['out']] for c in json.loads((root/'scene.json').read_text())['timeline']['clips']] == [[96,132],[0,96]]
    assert page.locator('#segments button').first.get_attribute('data-clip') == second_id
    page.click('[data-mode="frame"]')
    page.click('#reset')
    assert page.locator('[data-object="hit"]').is_visible()
    assert not page.locator('[data-object="freeze"]').is_visible()
    page.click('[data-object="hit"]')
    page.click('#locate')
    page.wait_for_timeout(400)
    assert json.loads(state.read_text())['clip'] == second_id
    assert abs(json.loads(state.read_text())['build_time']-4-1/24) < .002
    # Python control stills require the new render worker, unlike mapped playback.
    page.wait_for_function("video.src.endsWith('.mp4') && video.readyState >= 2")
    page.fill('[data-key="hit.power"]','22')
    page.wait_for_selector('#still:visible')
    page.click('#discard')
    page.get_by_text('01　撞击', exact=True).click()
    page.click('#remove-range')
    page.wait_for_function("video.readyState>=2 && Math.abs(video.duration-4)<0.05")
    page.click('#original')
    page.wait_for_function("video.src.endsWith('.mp4') && video.readyState>=2 && Math.abs(video.duration-9)<0.05")
    assert json.loads((root/'scene.json').read_text())['timeline'] is None
    page.click('[data-mode="all"]')
    page.click('[data-object="hit"]')
    page.fill('[data-key="hit.power"]','40')
    page.wait_for_selector('#still:visible')
    print('PASS cut, reorder, trim, feedback mapping, delete range and restore')

    page.select_option('#preview-mode', 'manual')
    page.wait_for_function("async () => (await (await fetch('./status')).json()).preview.mode === 'manual'")
    old_src = page.evaluate('video.src')
    page.click('#apply')
    page.wait_for_function("document.querySelector('#status').textContent.includes('旧版')")
    page.wait_for_selector('#still', state='hidden')
    assert page.evaluate('video.src') == old_src
    assert json.loads((root/'scene.json').read_text())['parameters']['hit.power'] == 40
    page.click('#play')
    page.wait_for_function('!video.paused')
    page.click('#play')
    page.click('#preview-refresh')
    page.wait_for_function('old => video.src !== old && video.readyState >= 2', arg=old_src)
    assert power.input_value() == '40'
    print('PASS deferred controls, previous playback and manual refresh')
    page.select_option('#preview-mode', 'auto')
    page.click('#reset')
    page.select_option('#png-anchor', 'clip')
    page.set_input_files('#png-file', root/'assets/score.png')
    page.wait_for_selector('.sticker[data-layer^="png_"]:visible')
    scene = root/'scene.json'
    assert json.loads(scene.read_text())['images'][0]['clipId'] == 'clip_0'
    page.click('#duplicate-attached')
    page.wait_for_selector('#segments button:nth-child(2)')
    page.click('#undo-cut')
    page.wait_for_selector('#segments button:nth-child(2)', state='detached')
    assert not json.loads(scene.read_text())['copies']
    page.click('#duplicate')
    page.click('#duplicate-attached')
    page.wait_for_selector('#segments button:nth-child(3)')
    page.click('#undo-cut')
    page.click('#undo-cut')
    page.click('#duplicate-attached')
    page.wait_for_function('video.readyState >= 2 && Math.abs(video.duration - 18) < .05')
    scene_data = json.loads(scene.read_text())
    copy, = scene_data['copies'].values()
    assert copy['clipId'] == scene_data['timeline']['clips'][1]['id']
    page.locator('#segments button').nth(1).click()
    page.wait_for_selector('.sticker[data-layer^="layer_"]:visible')
    assert page.locator('.sticker[data-layer^="png_"]').is_hidden()
    assert not browser_errors, browser_errors
    print('PASS clip-only sticker, saved undo and independent copy')



if __name__ == '__main__':
    from playwright.sync_api import sync_playwright
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        root = Path(folder)
        demo = Path(__file__).resolve().parents[1]/'examples/moon'
        shutil.copy(demo/'main.py', root)
        shutil.copytree(demo/'assets', root/'assets')
        cli = str(Path('.venv/bin/cutrepo').absolute())
        port = '18787'
        proc = subprocess.Popen([cli, 'serve', '--port', port],
                                cwd=root, env=dict(os.environ, XDG_DATA_HOME=str(root/'xdg')))
        try:
            browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM'))
            for _ in range(50):
                assert proc.poll() is None
                try:
                    urlopen('http://127.0.0.1:18787/api/projects', timeout=1).close()
                    break
                except OSError:
                    time.sleep(.1)
            url = subprocess.check_output([cli,'open','--port',port,str(root)],text=True).strip()
            check(root, browser, url)
            browser.close()
            print('PASS')
        finally:
            proc.terminate()
            proc.wait()
