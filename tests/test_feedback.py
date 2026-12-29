"""Review notes can be handed off while the reviewer keeps watching."""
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

from cutrepo import feedback


class FeedbackTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root/'main.py').write_text("raise AssertionError('CLI must not execute project code')")
        self.cache = self.root/'.review'

    def test_offline_and_legacy(self):
        cli = [sys.executable, '-m', 'cutrepo', 'notes']
        def run(*args):
            return json.loads(subprocess.check_output([*cli, *args, '--project', self.root]))
        self.assertEqual(run('list'), [])
        self.assertFalse(self.cache.exists())
        self.cache.mkdir()
        legacy = dict(id='123', text='旧意见', time=2, start=0, end=6, version='1')
        (self.cache/'notes.json').write_text(json.dumps([legacy]))
        self.assertEqual(run('list'), [legacy])
        feedback.save(self.cache, '新增', anchor={'time': 3})
        self.assertEqual(run('resolve','123')['remaining'], 1)
        self.assertEqual(run('list')[0]['text'], '新增')
        archived = json.loads((self.cache/'notes-archive.json').read_text())
        self.assertTrue(archived[0].pop('resolvedAt'))
        self.assertEqual(archived, [legacy])

    def test_rewrite_invalidates_old_batch(self):
        for t in (1, 2):
            feedback.save(self.cache, str(t), anchor=dict(time=t, cue='abc'))
        a,b = feedback.pending(self.cache)
        feedback.save(self.cache, '改写', edit_id=a['id'])
        with self.assertRaises(feedback.Changed):
            feedback.resolve(self.cache, [a['id'], b['id']])
        with self.assertRaises(feedback.Changed):
            feedback.delete(self.cache, a['id'])
        current,other = feedback.pending(self.cache)
        self.assertEqual(other,b)
        self.assertEqual(current,dict(a,id=current['id'],text='改写'))
        self.assertNotEqual(current['id'],a['id'])
        self.assertFalse((self.cache/'notes-archive.json').exists())

    def test_retry_after_archive_write(self):
        feedback.save(self.cache, 'test', anchor={})
        key = feedback.pending(self.cache)[0]['id']
        write = feedback.atomic_json
        def interrupt(path, data):
            if path.name == 'notes.json':
                raise OSError('interrupted')
            write(path, data)
        with patch.object(feedback, 'atomic_json', interrupt), self.assertRaises(OSError):
            feedback.resolve(self.cache, [key])
        feedback.resolve(self.cache, [key])
        self.assertEqual(feedback.pending(self.cache), [])
        self.assertEqual(len(json.loads((self.cache/'notes-archive.json').read_text())), 1)


DEMO = """
from moviepy import ColorClip
from cutrepo import ui

def build():
    return ColorClip((320,180), color=(12,45,67), duration=6).with_fps(12)

ui.html('title','字幕',{
    0: ('first', 'ABC'),
    1: ('next', 'DEF'),
    4: None,
    5: ('last', 'GHI'),
}, size=(220,80), z=3)
from PIL import Image
ui.layer('other', '另一镜', Image.new('RGBA',(32,32),'blue'), start=4, end=5, z=2)
ui.layer('base', '底色', Image.new('RGBA',(32,32),'red'), z=1)
"""


def browser_check(page, url, root):
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.set_default_timeout(12000)
    page.goto(url)
    page.wait_for_function('video.readyState >= 2')
    # Empty cues leave holes in the overview. A frame move skips an intervening
    # layer from a different shot, and is still a single undoable global change.
    assert page.locator('.layer-lane[data-layer=title] .layer-clip').count()==2
    page.evaluate('video.currentTime=4.5')
    page.click('#frame-tracks')
    assert page.locator('.layer-row[data-layer=title]').is_hidden()
    assert page.locator('.sticker[data-layer=title]').is_hidden()
    assert page.inner_text('#track-count')=='2'
    page.evaluate('video.currentTime=1.5')
    page.wait_for_selector('.layer-row[data-layer=title]')
    base = page.locator('.layer-item:has([data-layer=base])')
    page.wait_for_selector('.layer-row[data-layer=other]',state='hidden')
    base.locator('[data-icon=raise]').click()
    assert page.locator('.sticker[data-layer=base]').evaluate('e=>e.style.zIndex')=='3'
    assert base.locator('[data-icon=raise]').is_disabled()
    page.click('#layer-undo')
    assert page.locator('.sticker[data-layer=base]').evaluate('e=>e.style.zIndex')=='1'
    assert page.is_hidden('#layer-commit')
    page.click('[data-layer="title"].layer-row')
    assert page.locator('.layer-lane[data-layer=title] .layer-clip').count()==1
    page.evaluate('video.currentTime = 1.5')
    page.wait_for_function('!video.seeking')
    page.keyboard.press('m')
    assert page.locator('#text').evaluate('el=>el===document.activeElement')
    assert 'next' in page.inner_text('#note-anchor')
    page.fill('#text', '第二句强调一下')
    page.evaluate('video.currentTime = 0.1')
    page.keyboard.press('Control+Enter')
    page.wait_for_selector('#notes article')
    cache = root/'.review'
    first, = feedback.pending(cache)
    assert first['object']=='title' and first['cue']=='next' and first['scope']=='point', first
    assert first['time']==1.5 and first['start']==1.5 and first['end']==19/12
    page.keyboard.press('Escape')
    page.click('#note-markers button')
    page.wait_for_function('!video.seeking && video.currentTime===1.5')
    assert page.locator('[data-layer="title"].layer-row').get_attribute('aria-pressed')=='true'
    assert 'DEF' in page.inner_text('#cue-source')
    page.locator('article').get_by_text('编辑').click()
    page.fill('#text','改一下这句话')
    page.click('#save')
    page.wait_for_selector('article p:text("改一下这句话")')
    revised, = feedback.pending(cache)
    assert revised['id']!=first['id'] and revised['cue']=='next'
    page.click('#markIn')
    page.evaluate('video.currentTime=3')
    page.click('#markOut')
    page.click('#add-note')
    page.click('#note-object')
    page.fill('#text','节奏加快')
    page.keyboard.press('Control+Enter')
    page.wait_for_function('document.querySelector("#count").textContent==="2"')
    second = feedback.pending(cache)[1]
    assert second['scope']=='range' and second['start']==1.5 and second['end']==3, second
    assert 'object' not in second and 'cue' not in second
    page.evaluate('navigator.clipboard.writeText = async text => window.copied=text')
    page.click('#batch')
    prompt = page.evaluate('window.copied')
    assert str(root) in prompt and 'cutrepo notes list' in prompt
    subprocess.check_call([sys.executable,'-m','cutrepo','notes','resolve', revised['id'],'--project',root])
    page.wait_for_function('document.querySelector("#count").textContent==="1"')
    assert feedback.pending(cache)==[second]
    page.click('#play')
    page.wait_for_function('!video.paused')
    page.keyboard.press('m')
    assert page.evaluate('video.paused')
    page.fill('#text','继续播放')
    page.keyboard.press('Control+Enter')
    page.wait_for_function('!video.paused')
    page.keyboard.press('m')
    page.keyboard.press('Escape')
    page.wait_for_function('!video.paused')
    assert len(feedback.pending(cache))==2
    page.click('#play')
    page.wait_for_function('video.paused')
    page.evaluate('video.currentTime = 0.25')
    page.keyboard.press('m')
    page.click('#next')
    page.keyboard.press('m')
    page.fill('#text', '重新定位')
    page.keyboard.press('Control+Enter')
    page.wait_for_function('document.querySelector("#count").textContent==="3"')
    assert abs(feedback.pending(cache)[-1]['time'] - 4/12) < .001
    page.keyboard.press('m')
    page.fill('#text', '同一个位置')
    page.keyboard.press('Control+Enter')
    page.wait_for_function('document.querySelector("#count").textContent==="4"')
    pin = page.locator('#note-markers button', has_text='2').first
    pin.click()
    assert page.inner_text('article.active p') == '重新定位'
    pin.click()
    assert page.inner_text('article.active p') == '同一个位置'
    assert not errors,errors
    print('PASS point, cue, frozen anchor, markers, edit, range, handoff, live resolve and resume')


def check_preview_controls(page, url, root, port):
    page.goto(url)
    page.wait_for_function("video.readyState >= 2 && !document.querySelector('#preview-mode').disabled")
    initial = page.request.get(url+'status').json()
    page.select_option('#preview-mode', 'manual')
    page.wait_for_function("async () => (await (await fetch('./status')).json()).preview.mode === 'manual'")
    subprocess.check_call([sys.executable, '-m', 'cutrepo', 'preview', 'pause', root,
                           '--port', port, '--seconds', '60'])
    page.wait_for_selector('#preview-resume:visible')
    (root/'main.py').write_text(DEMO + "\nTITLE = 'Updated'\n")
    (root/'timeline.json').write_text('{"fps":12,"frames":72,"segments":[[24,60]]}')
    page.wait_for_function("document.querySelector('#status').textContent.includes('旧版')")
    assert page.is_disabled('#project-export')
    assert page.is_disabled('#split')
    assert page.request.post(url+'export',data=dict(version=initial['version'],
                             revision=initial['layerRevision'])).status == 409
    page.click('#play')
    page.wait_for_function('!video.paused')
    page.click('#play')
    page.click('.layer-row[data-layer=base]')
    page.keyboard.press('m')
    page.fill('#text', '旧版反馈')
    page.keyboard.press('Control+Enter')
    page.wait_for_function("document.querySelector('#count').textContent === '5'")
    note = feedback.pending(root/'.review')[-1]
    assert note['object'] == 'base' and note['version'] == initial['version']
    assert abs(note['build_time']-note['time']) < .01
    page.click('#preview-refresh')
    page.wait_for_function("document.querySelector('#title').textContent === 'Updated' && video.duration === 3")
    assert page.is_visible('#preview-resume')
    page.click('#preview-resume')
    page.wait_for_selector('#preview-resume', state='hidden')
    assert page.input_value('#preview-mode') == 'manual'
    (root/'main.py').write_text(DEMO + "\nTITLE = 'Auto'\n")
    page.wait_for_function("document.querySelector('#status').textContent.includes('旧版')")
    page.select_option('#preview-mode', 'auto')
    page.wait_for_function("document.querySelector('#title').textContent === 'Auto'")
    assert page.is_enabled('#project-export')
    print('PASS manual and auto modes, CLI pause, frozen feedback, stale write guard and one-shot refresh')


if __name__ == '__main__':
    from playwright.sync_api import sync_playwright
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        root = Path(folder)
        (root/'main.py').write_text(DEMO)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = str(sock.getsockname()[1])
        cli = [sys.executable, '-m', 'cutrepo']
        env = dict(os.environ, XDG_DATA_HOME=str(root/'xdg'))
        proc = subprocess.Popen([*cli, 'serve','--port',port], cwd=root, env=env)
        try:
            for _ in range(70):
                try:
                    urlopen('http://127.0.0.1:'+port+'/api/projects',timeout=1).close()
                    break
                except OSError:
                    time.sleep(.1)
            url = subprocess.check_output([*cli,'open','--port',port,folder],text=True,env=env).strip()
            browser = pw.chromium.launch(executable_path=os.getenv('CUTREPO_CHROMIUM'))
            browser_check(browser.new_page(viewport=dict(width=1536,height=980)),url,root)
            check_preview_controls(browser.new_page(),url,root,port)
            browser.close()
        finally:
            proc.terminate()
            proc.wait()
