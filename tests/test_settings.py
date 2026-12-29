"""Project settings. Run as a script for the optional browser round trip."""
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

from moviepy.config import FFMPEG_BINARY
from cutrepo import Canvas, Project, Settings
from cutrepo.library import create
from cutrepo.settings import save_defaults

SCRIPT = """
import numpy as np
from moviepy import ColorClip, AudioClip
def build():
    tone = AudioClip(lambda t: .1*np.sin(440*t), duration=.5, fps=44100)
    return ColorClip((320, 180), color=(255, 80, 0), duration=.5).with_fps(24).with_audio(tone)
"""


class SettingsTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root/'main.py').write_text(SCRIPT)

    def test_personal_defaults_are_snapshots(self):
        with patch.dict(os.environ, XDG_CONFIG_HOME=str(self.root)):
            create(self.root/'first')
            prefs = Settings(Canvas.portrait(fps=25), 360, 'review', 17)
            save_defaults(prefs)
            create(self.root/'second')
            save_defaults(Settings())
            self.assertEqual(Project.open(self.root/'first').settings, Settings())
            self.assertEqual(Project.open(self.root/'second').settings, prefs)
            self.assertEqual(Project.open(self.root).canvas, Canvas(320, 180, 24))

    def test_shared_overrides_and_timebase(self):
        p = Project.open(self.root)
        p.configure(width=400, height=400, fps=30, background='#00ff00')
        p.save()
        p = Project.open(self.root)
        self.assertEqual(p.canvas.center, (200, 200))
        self.assertEqual(p.timeline.frames, 15)
        p.edit('split', id='clip_0', start=5)
        with self.assertRaises(ValueError):
            p.configure(fps=60)
        p.configure(preset='review')
        p.save()
        self.assertTrue(Project.open(self.root).fps_locked)

    def test_candidate_intervals_do_not_recut(self):
        with (self.root/'main.py').open('a') as script:
            script.write("""
from cutrepo import Candidate, shot
CANDIDATES = {'sales': Candidate('销售', [shot('setup','a.mp4',3,6), shot('line','b.mp4',5,9)])}
""")
        p = Project.open(self.root)
        row = p.candidates['sales']['shots'][1]
        p.set_candidate('sales', selected=True, shots=[dict(row, start=4, path='other')])
        p.save()
        q = Project.open(self.root)
        self.assertTrue(q.candidates['sales']['selected'])
        self.assertEqual(len(q.candidates['sales']['original']), 2)
        part, = q.candidate_sequence('sales').shots
        self.assertEqual((part.source.path, part.start), (self.root/'b.mp4', 4))
        self.assertEqual(p.timeline.data(), q.timeline.data())
        for rows in ([], [row, row], [dict(row,start=12)], [dict(row,id='oops')]):
            with self.assertRaises(ValueError):
                q.set_candidate('sales', shots=rows)
        script = self.root/'main.py'
        script.write_text(script.read_text().replace('b.mp4','c.mp4'))
        self.assertTrue(Project.open(self.root).candidates['sales']['stale'])

    def test_presets(self):
        p = Project.open(self.root)
        p.configure(width=640, height=640, preview_height=360, background='#00ff00')
        p.save()
        def render(name, *args):
            subprocess.run([sys.executable, '-m', 'cutrepo', 'render', name, *args],
                           cwd=self.root, check=True, stdout=subprocess.PIPE)
            return subprocess.run([FFMPEG_BINARY, '-i', str(self.root/name)],
                                  stderr=subprocess.PIPE, text=True).stderr
        info = render('out.mp4','--crf','16')
        for tag in ('h264', 'bt709', 'yuv420p', '640x640', '24 fps', 'aac', '48000 Hz'):
            self.assertIn(tag, info)
        self.assertIn(b'crf=16', (self.root/'out.mp4').read_bytes())
        self.assertIn('540x540', render('review.mp4','--preset','review'))
        info = render('master.mkv','--preset','lossless')
        for tag in ('ffv1', '640x640', 'pcm_f32le', '44100 Hz'):
            self.assertIn(tag, info)
        frame = subprocess.check_output([FFMPEG_BINARY,'-v','error','-i',str(self.root/'master.mkv'),
                                         '-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','-'])
        self.assertEqual(frame[:3], bytes((0,255,0)))
        self.assertEqual(frame[640*320*3:640*320*3+3], bytes((255,80,0)))
        self.assertEqual(Project.open(self.root).settings.crf, 18)


def browser_check(page, url, root):
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.set_default_timeout(15000)
    page.goto(url)
    page.wait_for_function('video.readyState>=2')
    page.click('#ideas-open')
    page.click('#idea-all')
    page.wait_for_function("document.querySelector('#idea-player').readyState >= 2")
    page.locator('#idea-rows input').first.fill('0.2')
    page.check('#idea-keep')
    page.click('#idea-save')
    page.wait_for_function("document.querySelector('#idea-message').textContent.includes('已保存')")
    assert Project.open(root).candidates['pick']['selected']
    page.click('#idea-reset')
    assert page.locator('#idea-rows input').first.input_value() == '0'
    page.click('#idea-save')
    page.wait_for_function("document.querySelector('#idea-message').textContent.includes('已保存')")
    page.click('#idea-close')
    page.wait_for_selector('#segments canvas')
    assert page.locator('#segments canvas').evaluate(
        "c => c.getContext('2d').getImageData(0,0,c.width,c.height).data.some(v => v)")
    assert not page.locator('#project-form').is_visible()
    page.click('#project-open')
    page.keyboard.press('Escape')
    assert not page.locator('#project-form').is_visible()
    page.click('#project-open')
    assert page.input_value('[name=width]') == '320'
    page.select_option('#format', '1080x1080')
    assert page.input_value('[name=width]') == '1080'
    page.fill('[name=width]', '640')
    page.fill('[name=height]', '640')
    page.select_option('[name=preview_height]', '360')
    page.click('#project-save')
    page.wait_for_function("document.querySelector('#spec').textContent.includes('360p')")
    assert Project.open(root).canvas.size == (640,640)
    page.click('#meter')
    page.wait_for_function("document.querySelector('#meter-result').textContent.includes('dBTP')")
    page.click('#project-defaults')
    page.wait_for_function("document.querySelector('#project-info').textContent.includes('仅影响')")
    assert json.loads((root/'config/cutrepo/defaults.json').read_text())['width'] == 640
    src = page.evaluate('video.src')
    page.select_option('[name=preset]', 'lossless')
    page.click('#project-save')
    page.click('#project-export')
    page.wait_for_selector('#delivery-file:visible')
    assert (root/'output/master.mkv').is_file()
    assert page.request.get(url+'export').body() == (root/'output/master.mkv').read_bytes()
    page.click('#project-export')
    page.wait_for_function("document.querySelector('#delivery-file').textContent.includes('(2)')")
    assert page.evaluate('video.src') == src
    page.click('#editions summary')
    page.check('#edition-options input[value="方形"]')
    page.click('#edition-export')
    page.wait_for_selector('#edition-results a', timeout=45000)
    assert page.request.get(url+'export/0/file').body() == (root/'output/方形.mp4').read_bytes()
    assert page.request.get(url+'export/0/cover').body() == (root/'output/方形.png').read_bytes()
    assert not (root/'output/横屏.mp4').exists()
    page.click('#checkpoints summary')
    page.click('#checkpoint-git')
    page.wait_for_function("document.querySelector('#checkpoint-git-status').textContent.includes('已发送')")
    assert (root/'code.args').read_text().splitlines() == [
        str(root), '--goto', str(root/'.review/open.cutrepo-scm')+':1:1']
    page.fill('#checkpoint-label', 'test')
    page.click('#checkpoint-create')
    page.wait_for_function("document.querySelector('#checkpoint-list').value !== ''")
    extra = root/'extra.svg'
    extra.write_text('<svg/>')
    page.click('#checkpoint-refresh')
    page.wait_for_function("document.querySelector('#checkpoint-info').textContent.includes('extra.svg')")
    page.click('#checkpoint-compare')
    page.wait_for_selector('#comparison-left:visible')
    page.wait_for_selector('#comparison-right:visible')
    page.select_option('#comparison-mode', 'wipe')
    page.wait_for_selector('#comparison-divider:visible')
    page.select_option('#comparison-mode', 'flip')
    page.click('#comparison-flip')
    assert page.locator('#comparison-stage.show-b').count() == 1
    page.select_option('#comparison-length', '2')
    page.click('#comparison-render')
    page.wait_for_selector('#comparison-play:visible')
    page.click('#comparison-play')
    page.wait_for_function("document.querySelector('#movie-a').currentTime > 0")
    page.click('#comparison-listen')
    assert page.evaluate("document.querySelector('#movie-a').muted")
    page.select_option('#comparison-length', '0')
    page.fill('#comparison-time', '1')
    page.click('#comparison-render')
    page.wait_for_function("document.querySelector('#comparison-A').textContent.includes('已结束')")
    page.click('#comparison-close')
    page.once('dialog', lambda dialog: dialog.accept())
    page.click('#checkpoint-restore')
    page.wait_for_function("document.querySelector('#checkpoint-info').textContent.includes('已恢复')")
    assert not extra.exists()
    assert (root/'output/master.mkv').is_file()
    assert not errors, errors
    print('PASS settings, preview, defaults, export and download')

if __name__ == '__main__':
    from playwright.sync_api import sync_playwright
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        root = Path(folder)
        subprocess.run([FFMPEG_BINARY, '-v','error','-f','lavfi','-i','color=red:s=160x90:d=1',
                        '-c:v','libx264',str(root/'source.mp4')],check=True)
        (root/'main.py').write_text(SCRIPT + """
from cutrepo import Candidate, shot, Delivery
DELIVERIES = {'方形': Delivery(size=(256,256), cover=.1), '横屏': Delivery()}
CANDIDATES = {'pick': Candidate('初选', [shot('line','source.mp4',0,.8)])}
""")
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = str(sock.getsockname()[1])
        cli = [sys.executable, '-m', 'cutrepo']
        env = dict(os.environ, XDG_CONFIG_HOME=str(root/'config'), XDG_DATA_HOME=str(root/'xdg'))
        # Exercise the real HTTP and CLI path without ever opening a user window.
        receiver = root/'code'
        receiver.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$1/code.args"\n')
        receiver.chmod(0o700)
        env['PATH'] = str(root) + os.pathsep + env['PATH']
        env.pop('VSCODE_IPC_HOOK_CLI', None)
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
            browser.close()
        finally:
            proc.terminate()
            proc.wait()
