"""Run as a script for the optional offline CodeMirror browser round trip."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
from urllib.request import urlopen

from cutrepo import Project, ui


class SourceTest(unittest.TestCase):
    def test_languages_are_metadata_and_source_is_multiline_data(self):
        with patch.object(ui, '_controls', {}), patch.object(ui, '_values', {}):
            for lang in ('json', 'css', 'ffmpeg', 'python'):
                spec = ui.source(lang, '源码', 'a\nb', language=lang).spec
                self.assertEqual(spec['language'], lang)
                self.assertEqual(ui.validate(spec, 'x\ny'), 'x\ny')
                for invalid in (42, 'a\0b', 'x'*65537):
                    with self.assertRaises(ValueError):
                        ui.validate(spec, invalid)
            with self.assertRaises(ValueError):
                ui.source('bad', '源码', '', language='')

    def test_object_parameter_roundtrip(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'main.py').write_text(DEMO.split('# layers')[0])
            p = Project.open(root)
            p.objects['canvas'].parameters.rgb = RGB
            p.save()
            self.assertEqual(Project.open(root).objects['canvas'].parameters.rgb, RGB)


RGB = '[\n  32, 72, 96\n]'
MARKUP = '<span style="color:cyan;\nfont-size:40px">OK</span>'
DEMO = """
import json
import numpy as np
from moviepy import VideoClip
from PIL import Image
from cutrepo import ui

with ui.object('canvas', 'Canvas'):
    rgb = ui.source('canvas.rgb', 'Background', '[18, 24, 32]', language='json')

def build():
    def frame(t):
        return np.full((180,320,3), json.loads(rgb.value), dtype='uint8')
    return VideoClip(frame, duration=2).with_fps(12)

# layers
from pathlib import Path
def swatch(doc):
    color = doc.text.strip() or Path('cards/default.color').read_text()
    return Image.new('RGBA', doc.size, color)

ui.source_layer('data', 'Swatch', Path('cards/value.rgb'), size=(16,16),
                language='rgb', render=swatch, position=(260,150),
                depends_on=['cards/default.color'])
ui.svg('arrow', 'Arrow', Path('cards/arrow.svg'), size=(40,40), position=(265,35))
ui.html('panel', 'Panel', '<div style="background:teal;height:100%"></div>',
        layout=True, size=(32,24), position=(25,150))
ui.html('title','Title',{
    0: ('first', '<span style="color:red;font-size:40px">ABC</span>'),
    1: ('next', 'DEF'),
}, size=(220,80))

def draw(data):
    return Image.new('RGBA', (20,20), tuple(json.loads(data)))

ui.layer('dot','Dot',{0: ui.Text('fill', '[255,0,0]', draw, language='json')}, position=(20,20))
"""


def browser_check(page, root, url):
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.set_default_timeout(16000)
    page.goto(url)
    # The very first build fails before it has any layer metadata.
    page.wait_for_function("document.querySelector('#error').textContent.includes('value.rgb')")
    (root/'cards/value.rgb').write_text('red')
    page.wait_for_function('document.querySelector("video").readyState >= 2')
    page.click('[data-layer="title"].layer-row')
    content = page.locator('#cue-source .cm-content')
    assert content.locator('span').count() > 1
    page.click('#cue-source .source-bar button:last-child')
    page.wait_for_selector('#cue-source.expanded')
    content.click()
    page.keyboard.press('Control+f')
    page.wait_for_selector('#cue-source .cm-search')
    page.keyboard.press('Escape')
    content.click()
    page.keyboard.press('End')
    page.keyboard.press('Enter')
    page.keyboard.press('Space')
    assert page.evaluate('video.paused')
    page.keyboard.press('Control+z')
    assert 'ABC' in content.inner_text()

    def replace(node, value):
        node.click()
        page.keyboard.press('Control+a')
        page.keyboard.insert_text(value)

    page.click('.layer-row[data-layer="data"]')
    page.wait_for_selector('#locations [data-target=渲染器]')
    assert 'cards/value.rgb:1' in page.inner_text('#locations')
    assert 'RGB' in page.inner_text('#cue-label')
    assert content.inner_text().strip() == 'red'
    (root/'cards/value.rgb').write_text('')
    page.wait_for_function("document.querySelector('#cue-source .cm-content').innerText.trim() === ''")
    (root/'cards/default.color').write_text('invalid')
    page.wait_for_function("document.querySelector('#error').textContent.includes('invalid')")
    (root/'cards/default.color').write_text('green')
    page.wait_for_function("!document.querySelector('#error').textContent && !video.seeking && video.readyState>=2 && document.querySelector('#status').textContent.includes('预览已更新')")
    page.wait_for_selector('#locations [data-target=渲染器]')
    print('PASS custom file, missing source recovery, declared dependency and renderer location')
    page.click('.layer-row[data-layer="arrow"]')
    page.wait_for_selector('#locations [data-target=内容]')
    assert 'cards/arrow.svg:1' in page.inner_text('#locations')
    assert 'SVG' in page.inner_text('#cue-label')
    replace(content, '<svg><rect></svg>')
    page.wait_for_function("document.querySelector('#layer-message').textContent.includes('SVG')")
    assert page.is_disabled('#layer-save')
    replace(content, '<svg><rect width="40" height="40" fill="red"/></svg>')
    page.wait_for_selector('#layer-save:enabled')
    page.click('#layer-save')
    page.wait_for_selector('#locations [data-target=覆盖]')
    assert 'blue' in (root/'cards/arrow.svg').read_text()
    page.click('#reset-text')
    page.click('#layer-save')
    page.wait_for_selector('#layer-commit', state='hidden')
    svg = root/'cards/arrow.svg'
    svg.write_text(svg.read_text().replace('blue', 'lime'))
    page.wait_for_function("document.querySelector('#cue-source .cm-content').innerText.includes('lime')")
    page.click('.layer-row[data-layer="panel"]')
    assert 'teal' in content.inner_text()
    replace(content, '<div style="background:violet;height:100%"></div>')
    page.wait_for_selector('#layer-save:enabled')
    page.click('#layer-save')
    page.wait_for_selector('#layer-commit', state='hidden')
    print('PASS SVG error, correction, file reload and HTML layout edit')
    page.click('.layer-row[data-layer="title"]')
    replace(content, MARKUP)
    page.wait_for_selector('#layer-save:enabled')
    page.click('#next-text')
    assert content.inner_text().strip() == 'DEF'
    page.click('#prev-text')
    assert 'cyan' in content.inner_text()
    page.click('#layer-save')
    page.wait_for_selector('#layer-commit', state='hidden')
    assert json.loads((root/'scene.json').read_text())['overrides']['title']['texts']['first'] == MARKUP
    page.click('.layer-row[data-layer="dot"]')
    replace(content, '[')
    page.wait_for_function("document.querySelector('#layer-message').textContent.includes('预览失败')")
    assert page.is_disabled('#layer-save')
    page.click('#layer-discard')
    assert content.inner_text().strip() == '[255,0,0]'
    page.click('[data-object="canvas"]')
    param = page.locator('#groups .cm-content')
    replace(param, '{')
    page.wait_for_function("document.querySelector('#message').textContent.includes('JSONDecodeError')")
    assert page.is_disabled('#apply')
    replace(param, RGB)
    page.wait_for_selector('#still:visible')
    page.click('#apply')
    page.wait_for_selector('#commit', state='hidden')
    page.reload()
    page.wait_for_function('document.querySelector("video").readyState >= 2')
    page.click('[data-object="canvas"]')
    assert '32, 72, 96' in param.inner_text()
    page.click('.layer-row[data-layer="title"]')
    assert 'cyan' in content.inner_text()
    page.click('#reset-text')
    assert 'red' in content.inner_text()
    page.click('#layer-discard')
    assert 'cyan' in content.inner_text()
    assert not errors, errors
    print('PASS source editing, search, recovery, preview, save and reload')
    page.wait_for_selector('#locations [data-target=覆盖]')
    assert 'scene.json:' in page.inner_text('#locations')
    page.click('#next-text')
    page.wait_for_selector('#locations [data-target=内容]')
    assert 'main.py:' in page.inner_text('#locations')
    page.wait_for_function('!video.seeking')
    page.wait_for_timeout(350)
    old = page.evaluate('video.currentTime')
    # Hold the encoder long enough to observe the early, composited still.
    slow = DEMO.replace("'DEF'", "'after save'").replace('def frame(t):',
        'def frame(t):\n        if 0.05 < t < 0.2: __import__("time").sleep(1)')
    (root/'main.py').write_text(slow)
    page.wait_for_selector('#focus-frame:visible')
    assert page.evaluate('video.paused && document.getElementById("focus-frame").naturalWidth === 320')
    page.wait_for_function('''!video.seeking && video.readyState >= 2 &&
        document.querySelector('#cue-source .cm-content').innerText.includes('after save')''')
    assert page.is_hidden('#focus-frame')
    assert abs(page.evaluate('video.currentTime') - old) < .01
    assert page.get_attribute('.layer-row[data-layer=title]', 'aria-pressed') == 'true'
    assert not errors, errors
    print('PASS source links, early current frame, restore playhead and selection')


if __name__ == '__main__':
    from playwright.sync_api import sync_playwright
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        root = Path(folder)
        (root/'cards').mkdir()
        (root/'cards/default.color').write_text('blue')
        (root/'cards/arrow.svg').write_text('<svg><circle cx="20" cy="20" r="16" fill="blue"/></svg>')
        (root/'main.py').write_text(DEMO)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = str(sock.getsockname()[1])
        cli = [sys.executable, '-m', 'cutrepo']
        proc = subprocess.Popen([*cli, 'serve', '--port', port], cwd=root,
                                env=dict(os.environ, XDG_DATA_HOME=str(root/'xdg')))
        try:
            for _ in range(70):
                try:
                    urlopen('http://127.0.0.1:'+port+'/api/projects', timeout=1).close()
                    break
                except OSError:
                    time.sleep(.1)
            url = subprocess.check_output([*cli, 'open', '--port', port, folder], text=True).strip()
            browser = pw.chromium.launch(executable_path=os.getenv('CUTREPO_CHROMIUM'))
            browser_check(browser.new_page(viewport=dict(width=1520,height=980)), root, url)
            browser.close()
        finally:
            proc.terminate()
            proc.wait()
