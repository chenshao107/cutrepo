"""Independent audio. Run as a script for the optional browser round trip."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from urllib.request import urlopen
import wave

from moviepy import AudioClip, ColorClip
from moviepy.config import FFMPEG_BINARY
import numpy as np

from cutrepo import Project, Timeline, audio

DEMO = Path(__file__).resolve().parents[1]/'examples/sound'
RATE = audio.RATE


def copy_demo(folder):
    root = Path(folder)
    shutil.copytree(DEMO/'assets', root/'assets')
    shutil.copy(DEMO/'main.py', root)
    return root


class AudioTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = copy_demo(tmp.name)
        self.p = Project.open(self.root)

    def test_meter_checks_unclipped_mix_and_silence(self):
        from cutrepo.loudness import measure
        clip = ColorClip((4,4), color=(0,0,0), duration=1).with_fps(24)
        self.assertFalse(measure(clip=clip)['audio'])
        tone = AudioClip(lambda t: 1.2*np.sin(440*t), duration=1, fps=44100)
        result = measure(clip=clip.with_audio(tone))
        self.assertTrue(result['overload'])
        self.assertIsNotNone(result['lufs'])
        self.assertGreater(result['truePeak'], 0)
        mute = AudioClip(lambda t: 0*t, duration=1, fps=44100)
        self.assertIsNone(measure(clip=clip.with_audio(mute))['lufs'])

    def test_audio_is_not_an_image_and_round_trips(self):
        p = self.p
        self.assertFalse(p.layers)
        hit = p.objects['hit']
        self.assertEqual(hit.kind, 'audio')
        self.assertEqual(set(hit.components), {'audio', 'timing'})
        self.assertEqual(p.sources('hit')['定义']['path'], 'main.py')
        hit.timing.start = 36
        self.assertEqual(hit.timing.in_point, 6)
        twin = hit.duplicate()
        p.move(twin.id, 12)
        twin.audio.volume = .2
        twin.audio.muted = True
        twin.audio.fade_in = .04
        p.save()
        q = Project.open(self.root)
        clone = q.objects[twin.id]
        self.assertEqual(clone.timing.as_dict(), dict(start=12, end=36, in_point=6))
        self.assertEqual(clone.audio.as_dict(), twin.audio.as_dict())
        self.assertFalse(q.objects['hit'].audio.muted)
        self.assertIn('属性', q.sources(twin.id))
        q.objects['hit'].delete()
        self.assertIn(twin.id, q.objects)
        q.restore('hit')
        q.reset(twin.id)
        self.assertEqual(q.objects[twin.id].timing.start, 30)
        self.assertEqual(q.objects[twin.id].audio.volume, .85)

    def test_validation(self):
        for patch in (dict(volume=float('nan')), dict(volume=-.1), dict(muted=1), dict(x=0),
                      dict(in_point=1), dict(end=61), dict(start=29), dict(fade_out=-1)):
            with self.assertRaises(ValueError, msg=patch):
                self.p.update('hit', **patch)
        self.assertEqual(self.p.objects['hit'].timing.start, 30)

    def test_cuts_fades_layering_and_mono_base(self):
        p = self.p
        p.set_timeline(Timeline(30, 150, [[90,105], [105,120], [90,120], [0,30]]))
        p.update('hit', volume=.2, fade_out=0)
        p.update('echo', volume=.4, fade_in=.5, fade_out=.25)
        samples = np.ones((audio.BLOCK, 2), dtype='float32')
        mix = audio.Mixer(p, lambda path, block: samples)
        t = np.array([0, .25, .5, .875, 1, 1.25, 1.5, 1.875, 2])
        result = mix.samples((t*RATE).astype(int))
        expected = [0,.2,.4,.2,.2,.4,.6,.4,0]
        np.testing.assert_allclose(result[:,0], expected, atol=.0001)
        # The same source interval appears twice. The output-anchored hit plays once.
        base = AudioClip(lambda t: np.asarray(t)*0+.1, duration=3, fps=RATE)
        clip = ColorClip((10,10), color=(0,0,0), duration=3).with_audio(base)
        track = mix.apply(clip).audio
        self.assertEqual(track.nchannels, 2)
        np.testing.assert_allclose(track.get_frame(t)[:,1], np.array(expected)+.1, atol=.0001)
        np.testing.assert_allclose(track.get_frame(.5), [.5,.5], atol=.0001)

    def test_decode_boundary_and_exports(self):
        path = self.root/'stereo.wav'
        signal = np.zeros((5*RATE, 2), dtype='<i2')
        signal[audio.BLOCK-8:audio.BLOCK+8] = [8192, -4096]
        with wave.open(str(path),'wb') as file:
            file.setparams((2,2,RATE,0,'NONE',''))
            file.writeframes(signal.tobytes())
        read = audio.decoder()
        for samples in (read(path,0)[-8:], read(path,1)[:8]):
            np.testing.assert_allclose(samples, np.tile([.25,-.125],(8,1)))
        self.p.objects['echo'].audio.muted = True
        self.p.move('hit', 45)
        self.p.save()
        def export(*args):
            subprocess.run([sys.executable, '-m', 'cutrepo.render', 'test.mp4', *args],
                           cwd=self.root, check=True)
            pcm = subprocess.check_output([FFMPEG_BINARY,'-v','error','-i',str(self.root/'test.mp4'),
                                          '-ar',str(RATE),'-f','f32le','pipe:1'])
            return np.frombuffer(pcm, dtype='<f4').reshape(-1,2)
        encoded = export()
        reference = audio.Mixer(self.p, read).samples(np.arange(5*RATE))
        self.assertGreater(np.max(encoded), .1)
        self.assertLess(abs(np.argmax(encoded[:,0])-np.argmax(reference[:,0])), 32)
        self.assertLess(np.max(abs(encoded[3*RATE:])), .001)
        short = export('--start','1','--end','2.5')
        self.assertLess(abs(np.argmax(short[:,0]) + RATE - np.argmax(reference[:,0])), 32)


def browser_check(page, url, root):
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.set_default_timeout(14000)
    page.add_init_script("""window.played = [];
      const start = AudioBufferSourceNode.prototype.start;
      AudioBufferSourceNode.prototype.start = function(...args) {
        const data = this.buffer.getChannelData(0);
        window.played.push([data.findIndex(x=>Math.abs(x)>.01), args[1], this.buffer.length]);
        return start.apply(this,args);
      };""")
    page.goto(url)
    page.wait_for_function('video.readyState>=2')
    src = page.evaluate('video.src')
    page.click('.layer-row[data-layer=hit]')
    assert page.locator('#audio-panel').is_visible()
    assert page.locator('#visual-panel').is_hidden()
    assert not page.locator('.sticker').count()
    assert page.locator('.sound-lane canvas').count() == 2
    page.wait_for_selector('#locations [data-target=定义]')
    if path := os.getenv('CUTREPO_AUDIO_SCREENSHOT'):
        page.screenshot(path=path)
    bar = page.locator('.layer-lane[data-layer=hit] .layer-clip')
    x = bar.bounding_box()
    page.mouse.move(x['x']+x['width']/2, x['y']+12)
    page.mouse.down()
    page.mouse.move(x['x']+x['width'],x['y']+12,steps=5)
    page.mouse.up()
    assert page.input_value('[data-prop=start]') == '45'
    page.click('#audio-play')
    page.wait_for_function('played.length && !video.paused')
    first, offset, length = page.evaluate('played[0]')
    assert 1.5 <= first / RATE < 1.6 and 1.48 < offset < 1.7 and length == audio.BLOCK, (first,offset,length)
    page.click('#play')
    page.click('#layer-visible')
    assert page.get_attribute('#layer-visible','data-icon') == 'muted'
    page.click('#layer-undo')
    page.fill('[data-prop=start]', '48')
    page.keyboard.press('Enter')
    assert page.input_value('#media-in') == '3'
    page.fill('#fade_in','0.08')
    page.keyboard.press('Tab')
    page.locator('#audio-volume').evaluate("e=>{e.value=42;e.dispatchEvent(new Event('input'))}")
    page.click('#layer-save')
    page.wait_for_selector('#layer-commit',state='hidden')
    assert page.evaluate('video.src') == src
    assert json.loads((root/'scene.json').read_text())['overrides']['hit']['volume'] == .42
    page.click('#duplicate-layer')
    page.wait_for_selector('.sound-lane:nth-child(3)')
    page.reload()
    page.wait_for_function('video.readyState>=2')
    page.click('.layer-row[data-layer=hit]')
    assert page.input_value('#audio-volume') == '42'
    assert page.input_value('#fade_in') == '0.08'
    assert page.input_value('#media-in') == '3'
    with (root/'main.py').open('a') as script:
        print('\nui.layer("art", "贴图", Image.new("RGBA",(24,24),"red"))', file=script)
        print('ui.audio("tail", "尾声", IMPACT, start=4)', file=script)
    page.wait_for_selector('.sticker[data-layer=art]', state='attached')
    page.wait_for_function('!video.seeking && video.readyState>=2')
    page.click('.layer-row[data-layer=art]')
    assert page.locator('#visual-panel').is_visible()
    assert page.locator('#audio-panel').is_hidden()
    page.click('.layer-row[data-layer=hit]')
    assert page.locator('#audio-panel').is_visible()
    page.evaluate('video.currentTime=3.75')
    page.wait_for_function('!video.seeking')
    page.click('#play')
    page.wait_for_function('played.some(([i,,n])=>i>=0 && n===44100)')
    page.evaluate('video.pause()')
    page.click('.make-group summary')
    page.locator('.make-group input[type=checkbox]').nth(0).check()
    page.locator('.make-group input[type=checkbox]').nth(1).check()
    page.click('.make-group button')
    level = page.locator('.group-actions input').first
    level.fill('65')
    level.press('Tab')
    page.wait_for_function("document.querySelector('.group-actions input')?.value === '65' && !document.querySelector('#hierarchy').inert")
    page.get_by_role('button', name='仅静音', exact=True).first.click()
    page.get_by_role('button', name='恢复组音', exact=True).first.wait_for()
    bus, = json.loads((root/'scene.json').read_text())['mix'].values()
    assert bus == {'volume': .65, 'muted': True}
    assert not errors, errors
    print('PASS sound lanes, drag, Web Audio draft, mute/undo, trim, fades, copy and reload')


if __name__ == '__main__':
    from playwright.sync_api import sync_playwright
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        root = copy_demo(folder)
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
            browser.close()
        finally:
            proc.terminate()
            proc.wait()
