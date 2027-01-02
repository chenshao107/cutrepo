"""Browser and CLI smoke test with two live projects and a private registry."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.request import urlopen
from urllib.error import HTTPError




CLI = str(Path('.venv/bin/cutrepo').absolute())
BASE = 'http://localhost:18789/'


def fetch(route):
    with urlopen(route, timeout=3) as response:
        return json.load(response)


def hold_sheet(page, pattern):
    # Video readiness and Playwright's network callbacks are independent.
    held = []
    page.route(pattern, lambda route: held.append(route))
    page.expose_function('sheetIntercepted', lambda: bool(held))
    return held


def check_cold_animation(browser, url):
    page = browser.new_page()
    held = hold_sheet(page, '**/*.2.0.webp')
    page.goto(url)
    page.wait_for_function('video.readyState >= 2')
    # Jump past pre-roll, then play before the first sheet has arrived.
    page.evaluate('video.currentTime = 1.125')
    page.wait_for_function('!video.seeking && video.readyState >= 2')
    page.wait_for_function('() => window.sheetIntercepted()', timeout=5000)
    page.evaluate('document.querySelector("#play").click()')
    assert page.evaluate('video.paused')
    held[0].continue_()
    page.wait_for_function('!video.paused')
    page.wait_for_function("""() => {
        const c = document.querySelector('.sticker[data-layer=pulse] canvas');
        const n = Number(c.dataset.frame);
        return n >= 16 && n < 24 && c.getContext('2d').getImageData(0,0,1,1).data[0] === n;
    }""", timeout=5000)
    page.evaluate('video.pause(); video.currentTime = 1.125')
    page.wait_for_selector('.sticker[data-layer=pulse] canvas[data-frame="3"]')
    assert len(held) == 1
    page.close()
    print('PASS cold overlay start, playback across sheets and paused reverse seek')


def check_layer_before_cut(page):
    page.click('.layer-row[data-layer="badge"]')
    scale = page.locator('[data-prop="scale"]')
    scale.fill('115')
    # Drag straight from a typed number, without Enter or Tab.
    clip = page.locator('#segments button[data-clip="b"]')
    requests = []
    def track(request):
        if request.url.endswith(('/layers', '/cut')):
            requests.append(request.url.split('/')[-1])
    page.on('request', track)

    def drag():
        box = clip.locator('[data-edge="end"]').bounding_box()
        x, y = box['x'] + 6, box['y'] + 10
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + clip.bounding_box()['width'] / 4, y, steps=4)
        assert '+3 帧' in page.inner_text('#boundary')
        assert not requests
        page.mouse.up()

    page.route('**/layers', lambda route: route.fulfill(status=409), times=1)
    drag()
    page.wait_for_function("document.querySelector('#cut-status').textContent.includes('剪辑未执行')")
    assert requests == ['layers']
    assert page.is_visible('#layer-save')
    assert scale.input_value() == '115'
    assert page.input_value('#out-frame') == '24'
    requests.clear()
    drag()
    page.wait_for_selector('#undo-cut:enabled')
    assert requests == ['layers', 'cut']
    page.remove_listener('request', track)
    page.reload()
    page.wait_for_selector('#undo-cut:enabled')
    status = fetch(page.url + 'status')
    assert status['layerValues']['badge']['scale'] == 1.15
    assert status['cut']['timeline']['segments'][1] == [12, 27]
    assert len(status['history']['entries']) == 3
    page.keyboard.press('Control+z')
    page.wait_for_selector('#redo-cut:enabled')
    assert fetch(page.url + 'status')['layerValues']['badge']['scale'] == 1.15
    page.keyboard.press('Control+z')
    page.wait_for_selector('#undo-cut:disabled')
    assert fetch(page.url + 'status')['layerValues']['badge']['scale'] == 1
    page.keyboard.press('Control+Shift+z')
    page.wait_for_selector('#undo-cut:enabled')
    page.keyboard.press('Control+y')
    page.wait_for_selector('#redo-cut:disabled')
    page.click('#history-open')
    page.locator('#history-steps button').first.click()
    page.wait_for_selector('#history-steps button:first-child[aria-current]')
    assert fetch(page.url + 'status')['layerValues']['badge']['scale'] == 1
    page.locator('#history-steps button').last.click()
    page.wait_for_selector('#history-steps button:last-child[aria-current]')
    assert fetch(page.url + 'status')['cut']['timeline']['segments'][1] == [12, 27]
    page.click('#history-checkpoints')
    page.wait_for_selector('#checkpoints[open]')
    page.click('#project-close')
    # Revisit an undone draft after stepping across its saved base.
    page.click('#undo-cut')
    page.wait_for_selector('#layer-props:enabled', state='attached')
    page.click('.layer-row[data-layer="badge"]')
    scale.fill('130')
    scale.press('Tab')
    page.click('#undo-cut')
    assert scale.input_value() == '115'
    page.click('#undo-cut')
    page.wait_for_selector('#undo-cut:disabled')
    page.click('#redo-cut')
    page.wait_for_selector('#undo-cut:enabled')
    page.click('#redo-cut')
    page.wait_for_selector('#layer-commit:visible')
    assert scale.input_value() == '130'
    page.click('#layer-discard')
    print('PASS failed draft, saved layer and trim, shortcuts, history jumps and checkpoints')


def check(browser, root):
    def run(command, *args):
        return subprocess.check_output([CLI, command, '--port', '18789', *args], text=True).strip()

    page = browser.new_page()
    errors = []
    page.on('pageerror', lambda exc: errors.append(str(exc)))
    page.goto(BASE)
    page.click('#new')
    page.fill('#path', str(root))
    page.click('#go')
    page.wait_for_selector('#invalid:not(:empty)')
    assert not (root/'main.py').exists()
    a = root/'第一个 工程'
    page.fill('#path', str(a))
    page.click('#go')
    page.wait_for_function('window.video?.readyState>=2')
    first = page.url
    assert run('open', str(a)) == first
    page.fill('#text', 'Only A')
    page.click('#save')
    page.wait_for_selector('article')
    print('PASS home, create and CLI reuse')
    b = root/'另一个'
    subprocess.run([CLI, 'init', str(b)], check=True)
    assert 'cutrepo checkpoint create' in (a/'AGENTS.md').read_text()
    assert (a/'AGENTS.md').read_bytes() == (b/'AGENTS.md').read_bytes()
    print('PASS web and CLI create the same standalone agent guide')
    # Use the first project's rendered video as a silent overlay in the second.
    with urlopen(first + fetch(first+'status')['version'] + '.mp4') as video:
        (b/'overlay.mp4').write_bytes(video.read())
    (b/'main.py').write_text((b/'main.py').read_text().replace('duration=3','duration=2') +
        "\nfrom cutrepo import ui\n"
        "ui.video('take', 'Take', 'overlay.mp4', start=0, end=1.5, in_point=.25)\n"
        "from PIL import Image\n"
        "with ui.object('theme', 'Theme'):\n"
        "    level = ui.slider('level', 'Red', default=70, min=0, max=255)\n"
        "def tile(): return Image.new('RGB', (200, 200), (round(level.value), 0, 0))\n"
        "ui.layer('card', 'Card', {0: Image.new('RGB',(200,200),'blue'), 1: tile}, z=4)\n"
        "ui.layer('pulse', 'Pulse', {i/24: Image.new('RGB',(8,8),(i,0,0)) for i in range(24)},"
        " start=1, end=2, position=(30,30))\n")
    other = browser.new_page()
    other.goto(BASE)
    other.click('#open')
    other.fill('#path', str(b))
    other.click('#go')
    other.wait_for_function('window.video?.readyState>=2')
    second = other.url
    assert first != second and first.startswith(BASE) and second.startswith(BASE)
    one = fetch(first+'status')
    two = fetch(second+'status')
    assert one['meta']['duration'] == 3 and two['meta']['duration'] == 2
    assert one['notes'][0]['text']=='Only A' and two['notes']==[]
    assert not (b/'.review/notes.json').exists()
    assert len(json.loads(run('list')))==2
    check_cold_animation(browser, second)
    other.click('.layer-row[data-layer="take"]')
    other.evaluate('video.currentTime = 1')
    canvas = '.sticker[data-layer="take"] canvas[data-frame="30"]'
    other.wait_for_selector(canvas)
    other.fill('[data-prop="start"]', '5')
    other.press('[data-prop="start"]', 'Tab')
    assert other.input_value('#media-in') == '11'
    other.wait_for_selector(canvas)
    other.click('#layer-save')
    other.wait_for_selector('#layer-commit', state='hidden')
    assert fetch(second+'status')['layerValues']['take']['in_point'] == 11
    print('PASS second video seek, head trim and persisted source offset')
    card = '.sticker[data-layer="card"]'
    other.evaluate('video.currentTime = 1.1')
    other.wait_for_selector(card+' canvas[data-frame="24"]')
    other.click(card)
    assert other.inner_text('#layer-title') == 'Card'
    other.click('#layer-visible')
    assert not other.is_visible(card) and other.is_visible('.sticker[data-layer="take"]')
    other.click('#layer-discard')
    other.click('[data-object="theme"]')
    other.fill('[data-key="level"]','220')
    other.wait_for_function('!still.hidden && still.naturalWidth > 0')
    assert not other.is_visible(card)
    assert other.evaluate("""() => {
        const ctx = document.createElement('canvas').getContext('2d');
        ctx.drawImage(still,0,0,100,100);
        return ctx.getImageData(50,50,1,1).data[0] > 195
    }""")
    other.click('#discard')
    other.wait_for_selector(card)
    print('PASS separate composited cue, visibility and live redraw')
    # Reverse the two seconds. Delay the incoming blue tile across the cut:
    # it must be requested in advance and the red tile must remain opaque.
    other.evaluate('video.currentTime = 0')
    other.wait_for_selector(card+' canvas[data-frame="0"]')
    held = hold_sheet(other, '**/*.1.0.webp')
    subprocess.run([str(Path(CLI).with_name('python')), '-c', """
from cutrepo import Project
p = Project.open()
second = p.edit('split', start=24)
p.edit('move', id=second.id, index=0)
p.save()
"""], cwd=b, check=True)
    other.wait_for_selector(card+' canvas[data-frame="24"]')
    other.wait_for_function('video.readyState >= 2 && video.currentTime < 1')
    other.wait_for_function('() => window.sheetIntercepted()', timeout=5000)
    other.evaluate('video.currentTime = 1.1')
    other.wait_for_function('!video.seeking && video.currentTime > 1')
    assert other.locator(card+' canvas').evaluate("""el => {
        const [r,g,b,a] = el.getContext('2d').getImageData(50,50,1,1).data
        return r === 70 && b === 0 && a === 255
    }""")
    held[0].continue_()
    other.wait_for_selector(card+' canvas[data-frame="0"]')
    print('PASS backwards cut prefetch and no blank frame during delayed load')
    (b/'main.py').write_text('raise ValueError("intentional")')
    other.wait_for_selector('#error:visible')
    assert fetch(first+'status')['version']==one['version']
    assert not fetch(first+'status')['error']
    print('PASS simultaneous previews, notes, separate rebuild and failure')
    other.click('a.back')
    other.wait_for_selector('article img')
    other.on('dialog',lambda dialog: dialog.accept())
    key=second.split('/')[-2]
    row=other.locator(f'article[data-id="{key}"]')
    row.locator('footer button').click()
    other.wait_for_selector('text=从列表移除')
    try:
        fetch(second+'status')
        raise AssertionError('closed session still reachable')
    except HTTPError as exc:
        assert exc.code == 410
    assert fetch(first+'status')['version']==one['version']
    row.locator('footer button').click()
    row.wait_for(state='detached')
    assert (b/'main.py').is_file()
    assert not errors, errors
    print('PASS project close and forget without affecting another preview')

    autosave = root/'autosave'
    autosave.mkdir()
    (autosave/'main.py').write_text(f"""
from cutrepo import MediaSource, Sequence, shot, ui
from PIL import Image
ui.layer('badge', 'Badge', Image.new('RGB', (60,60), 'blue'))
def build():
    s = MediaSource({str(b/'overlay.mp4')!r})
    return Sequence([shot('a', s, 0, .5), shot('b', s, 1, 1.5), shot('c', s, 2, 2.5)]).compose(fps=24)
""")
    other.goto(run('open', str(autosave)))
    other.wait_for_function('window.video?.readyState>=2')
    other.select_option('#preview-mode', 'manual')
    other.wait_for_function("async () => (await (await fetch('./status')).json()).preview.mode === 'manual'")
    check_layer_before_cut(other)

    trim = root/'trim'
    trim.mkdir()
    (trim/'main.py').write_text(f"""
from cutrepo import MediaSource, Sequence, shot
def build():
    s = MediaSource({str(b/'overlay.mp4')!r})
    return Sequence([shot('a', s, .5, 1), shot('b', s, 2, 2.5)]).compose(fps=24)
""")
    other.goto(run('open', str(trim)))
    other.wait_for_function('window.video?.readyState>=2')
    other.select_option('#preview-mode', 'manual')
    other.wait_for_function("async () => (await (await fetch('./status')).json()).preview.mode === 'manual'")
    initial = fetch(other.url+'status')['version']
    other.wait_for_function("document.querySelector('#segments img')?.naturalWidth > 0")
    ruler = other.locator('#ruler').bounding_box()
    strip = other.locator('#segments').bounding_box()
    assert ruler['height'] <= 25 and strip['x'] == ruler['x'] and strip['width'] == ruler['width']
    assert strip['y'] + strip['height'] <= other.evaluate('innerHeight')
    other.click('#zoom-in')
    assert other.locator('#ruler').bounding_box()['width'] == 2 * ruler['width']
    assert other.locator('#segments').bounding_box()['width'] == 2 * strip['width']
    other.click('#zoom-fit')
    assert other.locator('#segments').bounding_box() == strip
    assert not other.locator('#save-cut').count()
    other.click('button[title="片头补一帧"]')
    other.wait_for_function("document.querySelector('#in-frame').value === '-1'")
    other.wait_for_selector('#undo-cut:enabled')
    other.click('#undo-cut')
    other.wait_for_selector('#undo-cut:disabled')
    other.wait_for_selector('#trim-fields:enabled')
    segment = other.locator('#segments button').first
    segment.scroll_into_view_if_needed()
    for edge, sign in [('end', 1), ('start', -1)]:
        box = segment.locator(f'[data-edge="{edge}"]').bounding_box()
        x, y = box['x'] + box['width']/2, box['y'] + box['height']/2
        other.mouse.move(x, y)
        other.mouse.down()
        duration = int(other.input_value('#out-frame')) - int(other.input_value('#in-frame'))
        other.mouse.move(x + sign * segment.bounding_box()['width'] * 3/duration, y, steps=4)
        assert '+3 帧' in other.inner_text('#boundary'), (edge, other.inner_text('#boundary'))
        other.wait_for_function("""() => {
            const img = document.querySelector('#boundary img');
            return !img.hidden && img.naturalWidth && img.closest('div').innerText.includes('+3 帧');
        }""")
        other.mouse.up()
        other.wait_for_selector('#undo-cut:enabled')
        if sign == 1:
            assert other.input_value('#out-frame') == '15'
        else:
            assert other.input_value('#in-frame') == '-3'
    other.wait_for_selector('#mapped-video[data-frame="0"]')
    other.wait_for_function("video.readyState>=2 && Math.abs(video.duration-1.25)<0.05")
    saved = json.loads((trim/'scene.json').read_text())['timeline']
    assert saved['owners'] == ['a', 'b']
    assert [(c['in'], c['out']) for c in saved['clips']] == [(-3, 15), (12, 24)]
    other.click('#reset')
    other.click('#play')
    other.wait_for_selector('#mapped-video[data-run="1"]')
    assert other.evaluate('video.currentTime') >= .75
    other.evaluate('video.pause()')
    assert fetch(other.url+'status')['version'] == initial
    other.reload()
    other.wait_for_selector('#mapped-video[data-run="0"]')
    other.click('#preview-refresh')
    other.wait_for_function("video.readyState>=2 && video.src.endsWith('.mp4') && Math.abs(video.duration-1.25)<0.05")
    other.click('#undo-cut')
    other.wait_for_function("document.querySelector('#in-frame').value === '0'")
    # Hold a drag across a completed rebuild of exactly the same revision.
    other.wait_for_selector('#undo-cut:enabled')
    other.wait_for_selector('#mapped-video[data-run="0"]')
    segment.scroll_into_view_if_needed()
    box = segment.locator('[data-edge="end"]').bounding_box()
    x, y = box['x'] + 5, box['y'] + 10
    other.mouse.move(x, y)
    other.mouse.down()
    other.mouse.move(x + segment.bounding_box()['width']/15, y)
    current = fetch(other.url+'status')['version']
    other.request.post(other.url+'preview', data={'action':'refresh'})
    other.wait_for_function("async old => (await (await fetch('./status')).json()).version !== old", arg=current)
    other.wait_for_timeout(500)
    other.mouse.up()
    other.wait_for_function("async () => (await (await fetch('./status')).json()).cut?.timeline.segments[0][1] === 16")
    print('PASS autosave, mapped playback, manual refresh, undo and dragging across a rebuild')


if __name__ == '__main__':
    from playwright.sync_api import sync_playwright
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        root = Path(tmp)
        # Both media fixtures use explicit 24 fps frame numbers and seek offsets.
        os.environ['XDG_CONFIG_HOME'] = tmp
        (root/'cutrepo').mkdir()
        (root/'cutrepo/defaults.json').write_text(json.dumps(dict(width=1280, height=720, fps=24)))
        proc = subprocess.Popen([CLI,'serve','--port','18789'], cwd=root,
                                env=dict(os.environ, XDG_DATA_HOME=tmp))
        try:
            browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM'))
            for _ in range(70):
                assert proc.poll() is None
                try:
                    fetch(BASE+'api/projects')
                    break
                except OSError:
                    time.sleep(.1)
            check(browser, root)
            browser.close()
            subprocess.run([CLI, 'stop', '--port', '18789'], check=True)
            assert proc.wait(timeout=15) == 0
            print('PASS CLI shutdown')
        finally:
            proc.terminate()
            proc.wait(timeout=15)
